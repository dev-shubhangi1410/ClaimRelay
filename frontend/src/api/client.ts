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

export async function fetchCaseSnapshot(caseId?: string): Promise<CaseSnapshot> {
  const url = caseId ? `/api/case/?case_id=${encodeURIComponent(caseId)}` : "/api/case/";
  const res = await fetch(url, { headers: { Accept: "application/json" } });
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
    headers: { "Content-Type": "application/json", Accept: "application/json" },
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
    headers: { "Content-Type": "application/json", Accept: "application/json" },
    body: JSON.stringify({ confirm_extracted_fields: true }),
  });
  const data = await res.json();
  if (!res.ok) return { ok: false, message: data.error?.message ?? `Confirmation failed (${res.status}).` };
  return { ok: true, snapshot: await fetchCaseSnapshot(caseId), message: "Document confirmed; claim actions recalculated." };
}

export function getClaimExportUrl(claimId: string): string {
  return `/api/claims/${encodeURIComponent(claimId)}/export/`;
}
