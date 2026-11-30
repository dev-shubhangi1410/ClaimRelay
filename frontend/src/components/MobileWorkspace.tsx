import { type ChangeEvent } from "react";
import {
  Activity, AlertTriangle, ArrowLeft, ArrowRight, Bell, Check, CheckCircle2,
  ChevronRight, Clock3, Download, ExternalLink, FileText, FolderOpen,
  Home, Landmark, Languages, ListChecks, Mic, MoreHorizontal, RefreshCw,
  ShieldCheck, Sparkles, UploadCloud, WalletCards,
} from "lucide-react";
import { displayLabel } from "../display";
import type { ActionItem, CaseSnapshot, PreferredLanguage, UiAction } from "../types/contract";
import { VoiceDock } from "./VoiceDock";
import { ClaimRelayLogo } from "./ClaimRelayLogo";
import "../mobile.css";

export type MobileScreen = "welcome" | "onboarding" | "conversation" | "home" | "claims" | "claim" | "documents" | "actions" | "activity" | "more" | "uploadDone";

interface MobileWorkspaceProps {
  screen: MobileScreen;
  onNavigate: (screen: MobileScreen) => void;
  snapshot: CaseSnapshot | null;
  loading: boolean;
  loadError: string | null;
  selectedClaimId: string | null;
  onSelectClaim: (id: string) => void;
  language: PreferredLanguage;
  onCycleLanguage: () => void;
  onStartNewCase: () => void;
  onExploreDemo: () => Promise<void>;
  onResetDemo: () => Promise<void>;
  onOpenSavedCase: (id: string) => void;
  savedCases: Array<{ caseId: string; label: string }>;
  demoBusy: boolean;
  onCorrectDemoServiceRecord: () => Promise<void>;
  onRefresh: () => void;
  onSnapshotUpdate: (snapshot: CaseSnapshot) => void;
  onUiAction: (action: UiAction) => void;
  onNotice: (message: string) => void;
  dockGeneration: number;
  docType: string;
  onDocTypeChange: (value: string) => void;
  externalProcessingConsent: boolean;
  onConsentChange: (value: boolean) => void;
  uploading: boolean;
  onDocumentUpload: (event: ChangeEvent<HTMLInputElement>) => Promise<boolean>;
  onDocumentConfirmation: (id: string) => Promise<void>;
  onDraftExport: (id: string) => Promise<void>;
}

const navItems = [
  { screen: "home", label: "Home", icon: Home },
  { screen: "claims", label: "Claims", icon: WalletCards },
  { screen: "actions", label: "Actions", icon: CheckCircle2 },
  { screen: "documents", label: "Documents", icon: FolderOpen },
  { screen: "more", label: "More", icon: MoreHorizontal },
] as const;

function Brand({ variant = "inline" }: { variant?: "inline" | "stacked" }) {
  return <ClaimRelayLogo variant={variant} />;
}

function StatusPill({ status }: { status: string }) {
  const warning = status === "BLOCKED" || status === "REJECTED" || status === "DISCREPANCY_DETECTED";
  return <span className={`m-status ${warning ? "warn" : ""}`}><span />{displayLabel(status)}</span>;
}

export function MobileWorkspace(props: MobileWorkspaceProps) {
  const {
    screen, onNavigate, snapshot, loading, loadError, selectedClaimId, onSelectClaim,
    language, onCycleLanguage, onStartNewCase, onExploreDemo, onResetDemo,
    onOpenSavedCase, savedCases, demoBusy, onCorrectDemoServiceRecord,
    onRefresh, onSnapshotUpdate, onUiAction, onNotice, dockGeneration,
    docType, onDocTypeChange, externalProcessingConsent, onConsentChange,
    uploading, onDocumentUpload, onDocumentConfirmation, onDraftExport,
  } = props;
  const claims = snapshot?.claims ?? [];
  const actions = snapshot?.actions ?? [];
  const documents = snapshot?.documents ?? [];
  const issues = snapshot?.document_issues ?? [];
  const timeline = snapshot?.timeline ?? [];
  const openIssues = issues.filter((issue) => issue.resolution_status === "OPEN");
  const resolvedIssues = issues.filter((issue) => issue.resolution_status === "RESOLVED");
  const pendingActions = actions.filter((action) => action.status !== "DONE");
  const nextAction = actions.find((action) => action.status === "AVAILABLE") ?? pendingActions[0];
  const selectedClaim = claims.find((claim) => claim.id === selectedClaimId) ?? claims[0];
  const hasCase = Boolean(snapshot);
  const showNav = hasCase && ["home", "claims", "actions", "documents", "more", "activity", "conversation"].includes(screen);

  function openClaim(id: string) {
    onSelectClaim(id);
    onNavigate("claim");
  }

  function openAction(action: ActionItem) {
    if (action.type === "verify_required_document" || action.type === "resolve_document_issue") {
      onNavigate("documents");
    } else if (action.type === "prepare_application" && action.status === "BLOCKED") {
      onNavigate("conversation");
    } else if (action.affected_claim_ids[0]) {
      openClaim(action.affected_claim_ids[0]);
    } else {
      onNavigate("actions");
    }
  }

  const backTarget: MobileScreen = screen === "claim" ? "claims" : screen === "uploadDone" ? "documents" : screen === "activity" ? "more" : hasCase ? "home" : "welcome";

  return <div className={`mobile-workspace m-screen-${screen}`}>
    {screen === "welcome" && !hasCase && <div className="m-welcome">
      <div className="m-welcome-brand"><Brand variant="stacked" /></div>
      <h1>Move your claim forward with confidence</h1>
      <p>Speak, upload documents, and see what to do next in one clear workspace.</p>
      <div className="m-hero-art" aria-hidden="true">
        <div className="m-art-sheet"><span /><span /><span /><span className="m-art-check"><Check size={25} strokeWidth={3} /></span></div>
      </div>
      <div className="m-welcome-bottom">
        <div className="m-page-dots" aria-hidden="true"><i /><i /><i /></div>
        <button className="m-primary" onClick={() => { onStartNewCase(); onNavigate("onboarding"); }}>Start a New Claim <ArrowRight size={20} /></button>
        <button className="m-secondary-link" onClick={onExploreDemo} disabled={demoBusy}>Explore Demo Case</button>
        {savedCases.length > 0 && <button className="m-secondary-link" onClick={() => onOpenSavedCase(savedCases[0].caseId)}>Continue {savedCases[0].label}</button>}
      </div>
    </div>}

    {screen === "onboarding" && <>
      <header className="m-header"><button className="m-icon-button" onClick={() => onNavigate("welcome")} aria-label="Back"><ArrowLeft size={21} /></button><span /><button className="m-header-link" onClick={onExploreDemo} disabled={demoBusy}>Explore demo</button></header>
      <div className="m-onboarding-copy"><span className="m-kicker">START YOUR CLAIM</span><h1>Let’s get your claim moving</h1><p>Tell me what you need help with. I’ll understand, guide you, and help you create a plan.</p></div>
    </>}

    {screen === "conversation" && <header className="m-header m-chat-header"><button className="m-icon-button" onClick={() => onNavigate(hasCase ? "home" : "onboarding")} aria-label="Back"><ArrowLeft size={21} /></button><Brand /><button className="m-icon-button" onClick={() => onNavigate("more")} aria-label="More options"><MoreHorizontal size={22} /></button></header>}

    <div className={`m-voice-stage ${screen === "onboarding" || screen === "conversation" ? "is-visible" : ""}`}>
      {screen === "conversation" && hasCase && <div className="m-chat-next-step" aria-label="Your next step">
        <span className="m-kicker">YOUR NEXT STEP</span>
        <strong>{nextAction?.title ?? "Your case is up to date"}</strong>
        <p>{nextAction?.description ?? "Review your claims or ask another question."}</p>
        <button type="button" onClick={() => nextAction?.type === "verify_required_document" || nextAction?.type === "resolve_document_issue" ? onNavigate("documents") : onNavigate("actions")}>{nextAction?.type === "verify_required_document" || nextAction?.type === "resolve_document_issue" ? "Upload documents" : "View action plan"}<ArrowRight size={16} /></button>
      </div>}
      <VoiceDock key={dockGeneration} mode="mobile" onboarding={screen === "onboarding"} snapshot={snapshot} language={language} onSnapshotUpdate={onSnapshotUpdate} onUiAction={onUiAction} onNotice={onNotice} />
      {screen === "onboarding" && <div className="m-onboarding-benefits"><span><ShieldCheck size={21} />Understand<br />your case</span><span><ListChecks size={21} />Find next<br />actions</span><span><Sparkles size={21} />Move claims<br />forward</span></div>}
    </div>

    {screen === "home" && <>
      <header className="m-home-header"><div><h1>Welcome, {snapshot?.profile.display_name.split(" ")[0] ?? "there"} <span>✳</span></h1><p>Your claims workspace</p></div><button className="m-icon-button" onClick={() => onNavigate(openIssues.length > 0 ? "documents" : "activity")} aria-label="View case alerts"><Bell size={20} />{openIssues.length > 0 && <i />}</button></header>
      {snapshot ? <div className="m-content">
        {snapshot.case.is_demo && <div className="m-demo-note"><strong>DEMO CASE · SYNTHETIC DATA</strong><span>Institutional actions here are simulated.</span></div>}
        <button className="m-speak-card" onClick={() => onNavigate("conversation")}><span className="m-status"><span />Ready</span><span className="m-speak-line"><span className="m-speak-icon"><Mic size={17} /> Speak</span><span>Ask, review, or update your claim…</span><ChevronRight size={16} /></span></button>
        <div className="m-stats-grid">
          <button onClick={() => onNavigate("claims")}><span className="m-mini-icon mint"><WalletCards size={19} /></span><strong>{claims.length}</strong><span>Discovered claims</span></button>
          <button onClick={() => onNavigate("documents")}><span className="m-mini-icon peach"><AlertTriangle size={19} /></span><strong>{openIssues.length}</strong><span>Open issues</span></button>
          <button onClick={() => onNavigate("actions")}><span className="m-mini-icon butter"><Clock3 size={19} /></span><strong>{pendingActions.length}</strong><span>Pending actions</span></button>
          <button onClick={onRefresh}><span className="m-mini-icon lavender"><Sparkles size={19} /></span><strong>v{snapshot.case.version}</strong><span>Case version</span></button>
        </div>
        <h2 className="m-section-heading">Your next step</h2>
        {nextAction ? <button className="m-next-card" onClick={() => openAction(nextAction)}><span className="m-mini-icon mint"><ListChecks size={19} /></span><span><strong>{nextAction.title ?? displayLabel(nextAction.type)}</strong><small>{nextAction.description}</small></span><ChevronRight size={18} /></button> : <div className="m-empty-card">You’re up to date. Explore your claims or ask ClaimRelay a question.</div>}
        <h2 className="m-section-heading">Quick actions</h2>
        <button className="m-quick-row" onClick={() => onNavigate("documents")}><span className="m-mini-icon mint"><UploadCloud size={20} /></span><span><strong>Upload documents</strong><small>Add or update claim documents</small></span><ChevronRight size={18} /></button>
        <button className="m-quick-row" onClick={() => onNavigate("claims")}><span className="m-mini-icon mint"><Landmark size={20} /></span><span><strong>View your claims</strong><small>See status and official sources</small></span><ChevronRight size={18} /></button>
      </div> : <div className="m-content"><div className="m-empty-card">{loadError ?? (loading ? "Loading your case…" : "Start a new claim to begin.")}</div>{loadError && <button className="m-secondary" onClick={onRefresh}>Try again</button>}<button className="m-secondary-link" onClick={() => { onStartNewCase(); onNavigate("onboarding"); }}>Start a New Claim</button></div>}
    </>}

    {["claims", "claim", "documents", "actions", "activity", "more", "uploadDone"].includes(screen) && <header className="m-header"><button className="m-icon-button" onClick={() => onNavigate(backTarget)} aria-label="Back"><ArrowLeft size={21} /></button><strong>{({ claims: "My claims", claim: "Claim details", documents: "Upload documents", actions: "Action plan", activity: "Case activity", more: "More", uploadDone: "Upload complete" } as Record<string, string>)[screen]}</strong><button className="m-icon-button" onClick={onRefresh} aria-label="Refresh case"><RefreshCw size={19} className={loading ? "spin" : ""} /></button></header>}

    {screen === "claims" && <div className="m-content"><div className="m-screen-intro"><span className="m-kicker">YOUR CLAIMS</span><h1>Claims in your case</h1><p>Open a claim to see its status, sources, and history.</p></div>{claims.length === 0 ? <div className="m-empty-card">No claims yet. Tell ClaimRelay about your situation.</div> : claims.map((claim) => <button className="m-claim-row" key={claim.id} onClick={() => openClaim(claim.id)}><span className="m-mini-icon mint"><Landmark size={22} /></span><span className="m-claim-row-copy"><strong>{claim.title ?? claim.entitlement_code}</strong><StatusPill status={claim.lifecycle_status} /><small>{displayLabel(claim.eligibility_status)}</small></span><ChevronRight size={19} /></button>)}<button className="m-inline-link" onClick={() => onNavigate("conversation")}><Mic size={16} /> Ask about a claim</button></div>}

    {screen === "claim" && <div className="m-content">{selectedClaim ? <>
      <div className="m-claim-detail-card"><div className="m-detail-heading"><span className="m-mini-icon mint"><Landmark size={24} /></span><div><h1>{selectedClaim.title ?? selectedClaim.entitlement_code}</h1><StatusPill status={selectedClaim.lifecycle_status} /></div></div><p>{selectedClaim.institution ?? "EPFO"}</p><p>Eligibility: <strong>{displayLabel(selectedClaim.eligibility_status)}</strong></p>{selectedClaim.blockers.length > 0 && <p className="m-blocker"><AlertTriangle size={16} />{selectedClaim.blockers.length} active prerequisite{selectedClaim.blockers.length > 1 ? "s" : ""}</p>}</div>
      {selectedClaim.official_sources.length > 0 && <section className="m-card"><h2>Official sources</h2>{selectedClaim.official_sources.map((source) => <a className="m-source-link" key={source.url} href={source.url} target="_blank" rel="noreferrer">{source.label}<ExternalLink size={15} /></a>)}</section>}
      <details className="m-card m-history"><summary>Claim timeline <span>{timeline.filter((event) => !event.claim_id || event.claim_id === selectedClaim.id).length} events</span></summary>{timeline.filter((event) => !event.claim_id || event.claim_id === selectedClaim.id).map((event) => <div className="m-timeline-event" key={event.id}><span className="m-timeline-dot" /><div><span className="m-event-tag">{displayLabel(event.event_type)}</span><p>{event.summary}</p><small>{new Date(event.occurred_at).toLocaleString()}</small></div></div>)}</details>
      <button className="m-primary" onClick={() => onNavigate("actions")}>View action plan <ArrowRight size={19} /></button>
      <button className="m-secondary" onClick={() => onDraftExport(selectedClaim.id)}><Download size={17} /> Export draft</button>
    </> : <div className="m-empty-card">Select a claim from your claims list.</div>}</div>}

    {screen === "documents" && <div className="m-content"><div className="m-upload-intro"><span className="m-upload-icon"><UploadCloud size={29} /></span><h1>Add documents for your claim</h1><p>Upload the required documents for review and move your claim forward.</p></div>
      <label className="m-field-label" htmlFor="m-doc-type">Document type</label><select id="m-doc-type" className="m-select" value={docType} onChange={(event) => onDocTypeChange(event.target.value)}><option value="identity_proof">Identity proof</option><option value="service_record">Employment service record</option><option value="retirement_order">Retirement order</option><option value="correction_proof">Correction proof</option></select>
      <label className="m-consent"><input type="checkbox" checked={externalProcessingConsent} onChange={(event) => onConsentChange(event.target.checked)} /><span>Send this document to Gemini or GroqCloud for extraction and review.</span></label>
      <label className={`m-upload-drop ${uploading ? "is-busy" : ""}`}><UploadCloud size={27} /><strong>{uploading ? "Uploading…" : "Tap to choose a file"}</strong><span>PDF or image</span><input type="file" accept=".pdf,image/*" onChange={async (event) => { if (await onDocumentUpload(event)) onNavigate("uploadDone"); }} disabled={uploading} /></label>
      <h2 className="m-section-heading">Your documents ({documents.length})</h2>{documents.length === 0 && <div className="m-empty-card">No documents uploaded yet.</div>}{documents.map((doc) => <div className="m-document-row" key={doc.id}><span className="m-mini-icon lavender"><FileText size={20} /></span><div><strong>{displayLabel(doc.type)}</strong><StatusPill status={doc.verification_status} />{doc.extracted_field_summaries.length > 0 && <small>{doc.extracted_field_summaries.map((field) => `${displayLabel(field.field)}: ${field.value}`).join(" · ")}</small>}{doc.verification_status === "AWAITING_REVIEW" && <button className="m-inline-link" onClick={() => onDocumentConfirmation(doc.id)}>Confirm reviewed fields <ArrowRight size={15} /></button>}</div></div>)}
      <h2 className="m-section-heading">Document issues</h2>{openIssues.length === 0 ? <div className="m-empty-card">No open document issues.</div> : openIssues.map((issue) => <div className="m-issue-row" key={issue.id}><AlertTriangle size={18} /><div><strong>{displayLabel(issue.field)}</strong><p>{issue.summary}</p><small>Affects {issue.affected_claim_ids.length} claim{issue.affected_claim_ids.length === 1 ? "" : "s"}</small></div></div>)}
      {snapshot?.case.is_demo && openIssues.some((issue) => issue.field === "name_mismatch") && <button className="m-secondary" onClick={onCorrectDemoServiceRecord} disabled={demoBusy}>Apply simulated correction</button>}
      {resolvedIssues.length > 0 && <details className="m-card m-resolved"><summary>Resolved issues ({resolvedIssues.length})</summary>{resolvedIssues.map((issue) => <p key={issue.id}><Check size={15} />{displayLabel(issue.field)} · {issue.summary}</p>)}</details>}
    </div>}

    {screen === "actions" && <div className="m-content"><div className="m-screen-intro"><span className="m-kicker">YOUR NEXT STEPS</span><h1>Prioritized next actions</h1><p>A clear plan to move your claim forward.</p></div>{pendingActions.length === 0 && <div className="m-empty-card"><CheckCircle2 size={21} /> All current actions are complete.</div>}{pendingActions.map((action) => <button className="m-action-row" key={action.id} onClick={() => openAction(action)}><span className="m-action-check" /><span><strong>#{action.priority} · {action.title ?? displayLabel(action.type)}</strong><small>{action.status === "BLOCKED" ? "To unblock: " : "Do this: "}{action.description}</small><em className={action.status === "BLOCKED" ? "blocked" : ""}>{action.status === "BLOCKED" ? "Blocked" : "Ready"} · Affects {action.affected_claim_ids.length} claim{action.affected_claim_ids.length === 1 ? "" : "s"}</em></span><ChevronRight size={17} /></button>)}{actions.some((action) => action.status === "DONE") && <details className="m-card m-done-actions"><summary>Completed actions ({actions.filter((action) => action.status === "DONE").length})</summary>{actions.filter((action) => action.status === "DONE").map((action) => <p key={action.id}><Check size={16} />{action.title ?? displayLabel(action.type)}</p>)}</details>}</div>}

    {screen === "activity" && <div className="m-content"><div className="m-screen-intro"><span className="m-kicker">CASE HISTORY</span><h1>Activity</h1></div><div className="m-card m-history m-history-open">{timeline.map((event) => <div className="m-timeline-event" key={event.id}><span className="m-timeline-dot" /><div><span className="m-event-tag">{displayLabel(event.event_type)}</span><p>{event.summary}</p><small>{new Date(event.occurred_at).toLocaleString()}</small></div></div>)}</div></div>}

    {screen === "more" && <div className="m-content"><div className="m-screen-intro"><span className="m-kicker">YOUR WORKSPACE</span><h1>More options</h1></div><button className="m-quick-row" onClick={onCycleLanguage}><span className="m-mini-icon mint"><Languages size={20} /></span><span><strong>Language</strong><small>{({ en: "English", hi: "Hindi", hinglish: "Hinglish" } as Record<PreferredLanguage, string>)[language]} · Tap to change</small></span><ChevronRight size={18} /></button><button className="m-quick-row" onClick={() => onNavigate("activity")}><span className="m-mini-icon mint"><Activity size={20} /></span><span><strong>Case activity</strong><small>View your timeline</small></span><ChevronRight size={18} /></button><button className="m-quick-row" onClick={() => { onStartNewCase(); onNavigate("onboarding"); }}><span className="m-mini-icon mint"><Sparkles size={20} /></span><span><strong>Start a New Claim</strong><small>Create a separate case</small></span><ChevronRight size={18} /></button><button className="m-quick-row" onClick={onExploreDemo} disabled={demoBusy}><span className="m-mini-icon mint"><Landmark size={20} /></span><span><strong>Explore Demo Case</strong><small>Synthetic data and simulated actions</small></span><ChevronRight size={18} /></button>{savedCases.length > 0 && <><h2 className="m-section-heading">Saved in this browser</h2>{savedCases.map((entry) => <button className="m-quick-row" key={entry.caseId} onClick={() => onOpenSavedCase(entry.caseId)}><span className="m-mini-icon lavender"><FolderOpen size={19} /></span><span><strong>{entry.label}</strong></span><ChevronRight size={18} /></button>)}</>}{snapshot?.case.is_demo && <button className="m-secondary m-reset-demo" onClick={onResetDemo} disabled={demoBusy}>Reset demo case</button>}</div>}

    {screen === "uploadDone" && <div className="m-upload-done"><div className="m-success-orb"><Check size={44} strokeWidth={3} /></div><h1>Document received</h1><p>Your document has been uploaded. Review any extracted fields and check your action plan for the next step.</p><div className="m-card"><p><Check size={17} /> Document uploaded</p><p><ListChecks size={17} /> Next steps available in your action plan</p></div><button className="m-primary" onClick={() => onNavigate("documents")}>Review documents <ArrowRight size={19} /></button><button className="m-secondary-link" onClick={() => onNavigate("actions")}>View action plan</button></div>}

    {showNav && <nav className="m-bottom-nav" aria-label="Mobile navigation">{navItems.map(({ screen: target, label, icon: Icon }) => <button key={target} className={screen === target ? "active" : ""} onClick={() => onNavigate(target)} aria-current={screen === target ? "page" : undefined}><Icon size={20} strokeWidth={1.8} /><span>{label}</span></button>)}</nav>}
  </div>;
}
