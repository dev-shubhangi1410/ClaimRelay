import type {
  CaseSnapshot,
  ConversationTurnRequest,
  ConversationTurnResponse,
  SynthesizeResponse,
  TranscribeResponse,
} from "../types/contract";

export function createUuid(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    const v = c === "x" ? r : (r & 0x3) | 0x8;
    return v.toString(16);
  });
}

const ACCESS_KEY = "claimrelay.case_access.v1";
const CASES_KEY = "claimrelay.saved_cases.v1";

export interface SavedCaseAccess { caseId: string; token: string; label: string }

export function savedCases(): SavedCaseAccess[] {
  try {
    const entries = JSON.parse(localStorage.getItem(CASES_KEY) || "[]");
    return Array.isArray(entries) ? entries.filter((item) => item?.caseId && item?.token) : [];
  } catch {
    return [];
  }
}

export function savedCaseAccess(): { caseId: string; token: string } | null {
  try {
    const saved = JSON.parse(localStorage.getItem(ACCESS_KEY) || "null");
    return saved?.caseId && saved?.token ? saved : null;
  } catch {
    return null;
  }
}

export function saveCaseAccess(caseId: string, token: string, label = "Retirement case"): void {
  localStorage.setItem(ACCESS_KEY, JSON.stringify({ caseId, token }));
  const entries = savedCases().filter((item) => item.caseId !== caseId);
  entries.unshift({ caseId, token, label });
  localStorage.setItem(CASES_KEY, JSON.stringify(entries));
}

export function clearCaseAccess(): void {
  localStorage.removeItem(ACCESS_KEY);
}

export function restoreCaseAccess(caseId: string): boolean {
  const entry = savedCases().find((item) => item.caseId === caseId);
  if (!entry) return false;
  localStorage.setItem(ACCESS_KEY, JSON.stringify({ caseId: entry.caseId, token: entry.token }));
  return true;
}

export function forgetSavedCase(caseId: string): void {
  localStorage.setItem(CASES_KEY, JSON.stringify(savedCases().filter((item) => item.caseId !== caseId)));
  if (savedCaseAccess()?.caseId === caseId) clearCaseAccess();
}

function caseHeaders(): HeadersInit {
  const access = savedCaseAccess();
  return access ? { "X-Case-Token": access.token } : {};
}

async function demoPost(path: string, withCaseToken = false): Promise<{ snapshot: CaseSnapshot; case_access_token?: string }> {
  const res = await fetch(path, { method: "POST", headers: withCaseToken ? caseHeaders() : {} });
  const body = await res.json();
  if (!res.ok) throw new Error(body.error?.message || `Demo action failed (${res.status}).`);
  return body;
}

export const openDemoCase = () => demoPost("/api/demo/start/");
export const resetDemoCase = () => demoPost("/api/demo/reset/", true);
export const applySimulatedCorrection = () => demoPost("/api/demo/correct-service/", true);

export async function fetchCaseSnapshot(caseId?: string): Promise<CaseSnapshot> {
  const url = caseId ? `/api/case/?case_id=${encodeURIComponent(caseId)}` : "/api/case/";
  const res = await fetch(url, { headers: { Accept: "application/json", ...caseHeaders() } });
  if (!res.ok) {
    throw new Error(`Failed to load case snapshot (${res.status})`);
  }
  return (await res.json()) as CaseSnapshot;
}

export async function sendConversationTurn(
  payload: ConversationTurnRequest
): Promise<ConversationTurnResponse> {
  const res = await fetch("/api/conversation/turn/", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json", ...caseHeaders() },
    body: JSON.stringify(payload),
  });
  if (!res.headers.get("content-type")?.includes("application/json")) {
    throw new Error(`Conversation service returned HTTP ${res.status}. Check the Django backend.`);
  }
  return (await res.json()) as ConversationTurnResponse;
}

export async function transcribeAudio(
  audioBlob: Blob,
  languageHint?: string
): Promise<TranscribeResponse> {
  const form = new FormData();
  form.append("audio", audioBlob, "command.webm");
  if (languageHint) {
    form.append("language_hint", languageHint);
  }
  const res = await fetch("/api/voice/transcribe/", {
    method: "POST",
    body: form,
  });
  return (await res.json()) as TranscribeResponse;
}

export async function synthesizeSpeech(
  text: string,
  language: string
): Promise<SynthesizeResponse> {
  const res = await fetch("/api/voice/synthesize/", {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ text, language }),
  });
  return (await res.json()) as SynthesizeResponse;
}

export async function uploadDocument(
  file: File,
  documentType: string,
  caseId: string,
  externalProcessingConsent: boolean
): Promise<{ ok: boolean; snapshot?: CaseSnapshot; message: string }> {
  const form = new FormData();
  form.append("file", file);
  form.append("document_type", documentType);
  form.append("case_id", caseId);
  form.append("external_processing_consent", String(externalProcessingConsent));

  const res = await fetch("/api/documents/upload/", {
    method: "POST",
    headers: caseHeaders(),
    body: form,
  });

  const data = await res.json();
  if (!res.ok) {
    return { ok: false, snapshot: await fetchCaseSnapshot(caseId), message: data.error?.message ?? `Document upload failed (${res.status}).` };
  }
  return { ok: true, snapshot: await fetchCaseSnapshot(caseId), message: "Document extracted. Review its fields before confirming." };
}

export async function confirmDocument(documentId: string, caseId: string): Promise<{ ok: boolean; snapshot?: CaseSnapshot; message: string }> {
  const res = await fetch(`/api/documents/${encodeURIComponent(documentId)}/confirm/`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: "application/json", ...caseHeaders() },
    body: JSON.stringify({ confirm_extracted_fields: true }),
  });
  const data = await res.json();
  if (!res.ok) return { ok: false, message: data.error?.message ?? `Confirmation failed (${res.status}).` };
  return { ok: true, snapshot: await fetchCaseSnapshot(caseId), message: "Document confirmed; claim actions recalculated." };
}

export async function downloadClaimDraft(claimId: string): Promise<void> {
  const res = await fetch(`/api/claims/${encodeURIComponent(claimId)}/export/`, { headers: caseHeaders() });
  if (!res.ok) {
    const body = await res.json();
    throw new Error(body.error?.message || `Draft export failed (${res.status}).`);
  }
  const url = URL.createObjectURL(await res.blob());
  const link = document.createElement("a");
  link.href = url;
  link.download = `claimrelay-${claimId}-draft.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60_000);
}
