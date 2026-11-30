export type PreferredLanguage = "en" | "hi" | "hinglish";

export interface OfficialSource {
  label: string;
  url: string;
}

export interface ClaimItem {
  id: string;
  entitlement_code: string;
  title?: string;
  institution?: string;
  eligibility_status: string;
  lifecycle_status: string;
  blockers: string[];
  next_action_ids: string[];
  official_sources: OfficialSource[];
}

export interface ExtractedFieldSummary {
  field: string;
  value: string;
  confidence?: number | null;
}

export interface DocumentItem {
  id: string;
  type: string;
  verification_status: string;
  extracted_field_summaries: ExtractedFieldSummary[];
}

export interface DocumentIssue {
  id: string;
  field: string;
  severity: string;
  summary?: string;
  affected_claim_ids: string[];
  resolution_status: string;
}

export interface ActionItem {
  id: string;
  type: string;
  title?: string;
  description?: string;
  status: string;
  priority: number;
  prerequisite_action_ids: string[];
  affected_claim_ids: string[];
}

export interface TimelineEvent {
  id: string;
  claim_id: string | null;
  event_type: string;
  summary: string;
  occurred_at: string;
}

export interface ConversationState {
  id: string | null;
  active_claim_id: string | null;
  next_question: string | null;
  pending_confirmation_summary: string | null;
  preferred_language: PreferredLanguage;
}

export interface CaseSnapshot {
  schema_version: string;
  case: {
    id: string;
    is_demo: boolean;
    lifecycle_status: string;
    version: number;
    updated_at: string;
  };
  profile: {
    display_name: string;
    preferred_language: PreferredLanguage;
    confirmed_facts: Record<string, unknown>;
  };
  claims: ClaimItem[];
  documents: DocumentItem[];
  document_issues: DocumentIssue[];
  actions: ActionItem[];
  timeline: TimelineEvent[];
  conversation: ConversationState;
}

export interface ApiError {
  code: string;
  message: string;
}

export interface ConfirmationChallenge {
  pending_id: string;
  summary: string;
  expires_at: string;
}

export type UiAction =
  | { type: "open_claim"; claim_id: string }
  | { type: "open_view"; view: "overview" | "claims" | "actions" | "documents" | "timeline" | "workspace" };

export interface ConversationTurnRequest {
  conversation_id: string | null;
  case_id: string | null;
  client_turn_id: string;
  text: string;
  input_source: "speech" | "manual";
  expected_case_version: number | null;
  confirmation: { pending_id: string; accepted: boolean } | null;
}

export interface ConversationTurnResponse {
  case_access_token?: string;
  turn_id: string | null;
  status: "completed" | "clarification_required" | "confirmation_required" | "error";
  response_text: string;
  response_language: PreferredLanguage;
  snapshot: CaseSnapshot | null;
  ui_action: UiAction | null;
  confirmation: ConfirmationChallenge | null;
  error: ApiError | null;
}

export interface TranscribeResponse {
  transcript: string;
  provider: string;
  language_code: PreferredLanguage;
  error: ApiError | null;
}

export interface SynthesizeResponse {
  audio_base64: string | null;
  mime_type: string | null;
  provider: string;
  error: ApiError | null;
}

export type VoiceDockState = "idle" | "recording" | "transcribing" | "processing" | "speaking" | "error";
