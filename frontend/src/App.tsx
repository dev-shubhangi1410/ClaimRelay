import { useEffect, useState, type ChangeEvent } from "react";
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Bell,
  Check,
  CheckCircle2,
  ChevronDown,
  Clock3,
  Download,
  ExternalLink,
  FileText,
  Flag,
  FolderOpen,
  Home,
  Landmark,
  Languages,
  LifeBuoy,
  LockKeyhole,
  Menu,
  MoreHorizontal,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Upload,
  WalletCards,
  X,
} from "lucide-react";
import { clearCaseAccess, confirmDocument, downloadClaimDraft, fetchCaseSnapshot, restoreCaseAccess, saveCaseAccess, savedCaseAccess, savedCases, uploadDocument } from "./api/client";
import { VoiceDock } from "./components/VoiceDock";
import type { CaseSnapshot, PreferredLanguage, UiAction } from "./types/contract";

type View = "Overview" | "My claims" | "Action plan" | "Documents" | "Activity";

function App() {
  const [view, setView] = useState<View>("Overview");
  const [snapshot, setSnapshot] = useState<CaseSnapshot | null>(null);
  const [selectedClaimId, setSelectedClaimId] = useState<string | null>(null);
  const [language, setLanguage] = useState<PreferredLanguage>("en");
  const [loading, setLoading] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [docType, setDocType] = useState("service_record");
  const [externalProcessingConsent, setExternalProcessingConsent] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [dockGeneration, setDockGeneration] = useState(0);

  function acceptSnapshot(next: CaseSnapshot) {
    const access = savedCaseAccess();
    if (access?.caseId === next.case.id) saveCaseAccess(access.caseId, access.token, next.profile.display_name);
    setSnapshot((current) => current?.case.id === next.case.id && !next.conversation?.id
      ? { ...next, conversation: current.conversation }
      : next);
    setLoadError(null);
  }

  async function refreshSnapshot(caseId?: string) {
    const id = caseId ?? savedCaseAccess()?.caseId;
    if (!id) return;
    setLoading(true);
    setLoadError(null);
    try {
      const data = await fetchCaseSnapshot(id);
      acceptSnapshot(data);
      if (data.profile?.preferred_language) {
        setLanguage(data.profile.preferred_language);
      }
      if (!selectedClaimId && data.claims.length > 0) {
        setSelectedClaimId(data.claims[0].id);
      }
    } catch {
      setLoadError("Could not load case state from /api/case/. Ensure the Django backend is running.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    const saved = savedCaseAccess();
    if (saved) refreshSnapshot(saved.caseId);
  }, []);

  function startNewCase() {
    clearCaseAccess();
    setSnapshot(null);
    setSelectedClaimId(null);
    setLoadError(null);
    setDockGeneration((value) => value + 1);
    setView("Overview");
    setNotice("Ready to start a new retirement case.");
  }

  function openSavedCase(caseId: string) {
    if (!restoreCaseAccess(caseId)) return;
    setSnapshot(null);
    setSelectedClaimId(null);
    setDockGeneration((value) => value + 1);
    setView("Overview");
    refreshSnapshot(caseId);
  }

  function handleUiAction(action: UiAction) {
    if (action.type === "open_claim") {
      setSelectedClaimId(action.claim_id);
      setView("My claims");
    } else if (action.type === "open_view") {
      const map: Record<string, View> = {
        overview: "Overview",
        claims: "My claims",
        workspace: "My claims",
        actions: "Action plan",
        documents: "Documents",
        timeline: "Activity",
      };
      if (map[action.view]) {
        setView(map[action.view]);
      }
    }
  }

  async function handleDocumentUpload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    if (!file || !snapshot) return;
    if (!externalProcessingConsent) {
      setNotice("Confirm external AI document processing before uploading.");
      event.target.value = "";
      return;
    }
    setUploading(true);
    try {
      const res = await uploadDocument(file, docType, snapshot.case.id, externalProcessingConsent);
      if (res.snapshot) {
        acceptSnapshot(res.snapshot);
      }
      setNotice(res.message);
    } finally {
      setUploading(false);
      setExternalProcessingConsent(false);
      event.target.value = "";
    }
  }

  async function handleDocumentConfirmation(documentId: string) {
    if (!snapshot) return;
    const result = await confirmDocument(documentId, snapshot.case.id);
    if (result.snapshot) acceptSnapshot(result.snapshot);
    setNotice(result.message);
  }

  async function handleDraftExport(claimId: string) {
    try {
      await downloadClaimDraft(claimId);
      await refreshSnapshot(snapshot?.case.id);
      setNotice("Draft downloaded for review.");
    } catch (error) {
      setNotice(error instanceof Error ? error.message : "Draft export failed.");
    }
  }

  const claims = snapshot?.claims ?? [];
  const actions = snapshot?.actions ?? [];
  const documents = snapshot?.documents ?? [];
  const issues = snapshot?.document_issues ?? [];
  const timeline = snapshot?.timeline ?? [];
  const openIssues = issues.filter((i) => i.resolution_status === "OPEN");
  const pendingActions = actions.filter((a) => a.status !== "DONE");
  const selectedClaim = claims.find((c) => c.id === selectedClaimId) ?? claims[0] ?? null;
  const profileInitials = (snapshot?.profile.display_name ?? "Applicant")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join("");

  const languageLabels: Record<PreferredLanguage, string> = {
    en: "English",
    hi: "Hindi",
    hinglish: "Hinglish",
  };

  function cycleLanguage() {
    const order: PreferredLanguage[] = ["en", "hi", "hinglish"];
    const next = order[(order.indexOf(language) + 1) % order.length];
    setLanguage(next);
    setNotice(`Voice & response language set to ${languageLabels[next]}.`);
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`}>
        <a
          className="brand"
          href="#overview"
          onClick={(e) => {
            e.preventDefault();
            setView("Overview");
          }}
        >
          <span className="brand-mark">
            <Activity size={18} strokeWidth={2.5} />
          </span>
          <span>
            claimrelay<span className="brand-dot">.</span>
          </span>
          <button
            className="icon-button mobile-close"
            onClick={() => setMobileOpen(false)}
            aria-label="Close menu"
          >
            <X size={18} />
          </button>
        </a>
        <div className="workspace-label">YOUR WORKSPACE</div>
        <nav className="main-nav" aria-label="Main navigation">
          {(
            [
              ["Overview", Home],
              ["My claims", WalletCards],
              ["Action plan", CheckCircle2],
              ["Documents", FolderOpen],
              ["Activity", Activity],
            ] as const
          ).map(([label, Icon]) => (
            <button
              className={`nav-item ${view === label ? "active" : ""}`}
              key={label}
              onClick={() => {
                setView(label);
                setMobileOpen(false);
              }}
            >
              <Icon size={18} strokeWidth={1.8} />
              <span>{label}</span>
              {label === "Action plan" && pendingActions.length > 0 && (
                <span className="nav-count">{pendingActions.length}</span>
              )}
              {label === "Documents" && openIssues.length > 0 && (
                <span className="nav-count warn-count">{openIssues.length}</span>
              )}
            </button>
          ))}
        </nav>
        {snapshot && <button className="nav-item" onClick={startNewCase}>
          <Sparkles size={18} /><span>Start another case</span>
        </button>}
        {savedCases().length > 0 && <div className="workspace-label">SAVED IN THIS BROWSER</div>}
        {savedCases().map((entry) => <button
          className={`nav-item ${snapshot?.case.id === entry.caseId ? "active" : ""}`}
          key={entry.caseId}
          onClick={() => openSavedCase(entry.caseId)}
        >
          <FolderOpen size={18} /><span>{entry.label}</span>
        </button>)}
        <div className="sidebar-spacer" />
        <div className="help-card">
          <span className="help-icon">
            <LifeBuoy size={17} />
          </span>
          <div>
            <strong>Voice-first guidance</strong>
            <p>Speak in English, Hindi, or Hinglish using the dock below.</p>
          </div>
        </div>
        <div className="profile-row">
          <span className="avatar">{profileInitials}</span>
          <span className="profile-copy">
            <strong>{snapshot?.profile.display_name ?? "Applicant"}</strong>
            <small>Case v{snapshot?.case.version ?? 1}</small>
          </span>
          <MoreHorizontal size={19} />
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button
            className="icon-button menu-toggle"
            onClick={() => setMobileOpen(true)}
            aria-label="Open menu"
          >
            <Menu size={20} />
          </button>
          <div className="breadcrumbs">
            <span>Workspace</span>
            <span className="crumb-slash">/</span>
            <strong>{view}</strong>
          </div>
          <div className="topbar-actions">
            <button className="language-button" onClick={cycleLanguage}>
              <Languages size={16} /> {languageLabels[language]} <ChevronDown size={14} />
            </button>
            <button
              className="icon-button notification-button"
              aria-label="Refresh case state"
              onClick={() => refreshSnapshot(snapshot?.case.id)}
              title="Sync case state"
            >
              <RefreshCw size={17} className={loading ? "spin" : ""} />
            </button>
            <button className="icon-button notification-button" aria-label="Notifications">
              <Bell size={18} />
              {openIssues.length > 0 && <i />}
            </button>
            <span className="top-avatar">{profileInitials}</span>
          </div>
        </header>

        <div className="page-content">
          <div className="welcome-row">
            <div>
              <div className="eyebrow">
                VOICE-FIRST RETIREMENT WORKSPACE <span className="eyebrow-dot">·</span> EPF &amp; EPS
              </div>
              <h1>
                {view === "Overview" ? (
                  <>
                    Welcome, {snapshot?.profile.display_name.split(" ")[0] ?? "there"}{" "}
                    <span className="wave">✳</span>
                  </>
                ) : (
                  view
                )}
              </h1>
              <p className="welcome-subtitle">
                {snapshot ? "Synchronized with live backend case state." : "Tell me about your retirement to create your private case."}
              </p>
            </div>
            {snapshot && <button className="outline-button" onClick={() => refreshSnapshot(snapshot.case.id)}>
              <Clock3 size={16} /> Case v{snapshot.case.version}
            </button>}
          </div>

          {loadError && (
            <div className="dock-error" role="alert" style={{ marginBottom: 18 }}>
              <AlertTriangle size={16} />
              <span>{loadError}</span>
              <button onClick={() => refreshSnapshot()}>Retry</button>
            </div>
          )}

          {/* Persistent Voice Dock across all screens */}
          {!snapshot && <section className="panel" style={{ marginBottom: 18 }}>
            <span className="section-kicker">VOICE ONBOARDING</span>
            <h2>Start your retirement case</h2>
            <p>Speak or type your name, age, pensionable service years, whether you left service, and your retirement reason. You can add details in later turns.</p>
            <p>For example: “My name is Asha Rao. I retired by superannuation, I am 60, I have 28 years of service, and I left service.”</p>
          </section>}
          <VoiceDock
            key={dockGeneration}
            snapshot={snapshot}
            language={language}
            onSnapshotUpdate={acceptSnapshot}
            onUiAction={handleUiAction}
            onNotice={(msg) => setNotice(msg)}
          />

          {snapshot && view === "Overview" && (
            <>
              <section className="stats-grid" aria-label="Claims summary">
                <article className="stat-card">
                  <span className="stat-icon mint">
                    <WalletCards size={18} />
                  </span>
                  <span className="stat-label">Discovered claims</span>
                  <div className="stat-value">{claims.length}</div>
                  <div className="stat-foot">EPF Settlement &amp; EPS Pension</div>
                </article>
                <article className="stat-card">
                  <span className="stat-icon peach">
                    <AlertTriangle size={18} />
                  </span>
                  <span className="stat-label">Open document issues</span>
                  <div className="stat-value">{openIssues.length}</div>
                  <div className="stat-foot">
                    {openIssues.length > 0 ? "Blocking shared prerequisites" : "All documents consistent"}
                  </div>
                </article>
                <article className="stat-card">
                  <span className="stat-icon butter">
                    <Clock3 size={18} />
                  </span>
                  <span className="stat-label">Pending actions</span>
                  <div className="stat-value">{pendingActions.length}</div>
                  <div className="stat-foot">Prioritized by dependency order</div>
                </article>
                <article className="stat-card">
                  <span className="stat-icon lavender">
                    <Sparkles size={18} />
                  </span>
                  <span className="stat-label">Case version</span>
                  <div className="stat-value">v{snapshot?.case.version ?? 1}</div>
                  <div className="stat-foot">Authoritative backend snapshot</div>
                </article>
              </section>

              <div className="content-grid">
                <section className="panel claims-panel">
                  <div className="panel-heading">
                    <div>
                      <span className="section-kicker">DISCOVERED ENTITLEMENTS</span>
                      <h2>Your claims</h2>
                    </div>
                    <button className="text-button" onClick={() => setView("My claims")}>
                      Open workspace <ArrowRight size={15} />
                    </button>
                  </div>
                  <div className="claim-list">
                    {claims.map((claim) => (
                      <article className="claim-row" key={claim.id}>
                        <span className="icon-tile mint">
                          <Landmark size={19} strokeWidth={1.8} />
                        </span>
                        <div className="claim-main">
                          <div className="claim-title-line">
                            <h3>{claim.title ?? claim.entitlement_code}</h3>
                            <span
                              className={`status-pill ${
                                claim.lifecycle_status === "BLOCKED" || claim.lifecycle_status === "REJECTED"
                                  ? "status-warn"
                                  : claim.lifecycle_status === "READY" ||
                                    claim.lifecycle_status === "APPLICATION_PREPARED"
                                  ? "status-ready"
                                  : ""
                              }`}
                            >
                              <span />
                              {claim.lifecycle_status}
                            </span>
                          </div>
                          <p>
                            {claim.institution ?? "EPFO"} · Eligibility: {claim.eligibility_status}
                          </p>
                          <small>
                            {claim.blockers.length > 0
                              ? `Blocked by ${claim.blockers.length} shared prerequisite(s)`
                              : "No active blockers"}
                          </small>
                        </div>
                        <button
                          className="row-arrow"
                          aria-label={`Open ${claim.title ?? claim.entitlement_code}`}
                          onClick={() => {
                            setSelectedClaimId(claim.id);
                            setView("My claims");
                          }}
                        >
                          <ArrowRight size={17} />
                        </button>
                      </article>
                    ))}
                  </div>
                </section>

                <section className="panel actions-panel">
                  <div className="panel-heading">
                    <div>
                      <span className="section-kicker">DEPENDENCY PLAN</span>
                      <h2>Prioritized next actions</h2>
                    </div>
                  </div>
                  <div className="action-list">
                    {actions.map((action) => (
                      <article
                        className={`action-row ${action.status === "DONE" ? "is-done" : ""}`}
                        key={action.id}
                      >
                        <span className="action-check">
                          {action.status === "DONE" && <Check size={13} />}
                        </span>
                        <div className="action-copy">
                          <h3>{action.title ?? action.type}</h3>
                          <p>{action.description ?? `Status: ${action.status}`}</p>
                          {action.affected_claim_ids.length > 1 && action.status !== "DONE" && (
                            <span className="priority-tag">
                              <Flag size={11} /> UNBLOCKS {action.affected_claim_ids.length} CLAIMS
                            </span>
                          )}
                        </div>
                      </article>
                    ))}
                  </div>
                  <button className="panel-footer" onClick={() => setView("Action plan")}>
                    Open full action plan <ArrowRight size={15} />
                  </button>
                </section>
              </div>
            </>
          )}

          {snapshot && view === "My claims" && (
            <div className="content-grid">
              <section className="panel">
                <div className="panel-heading">
                  <div>
                    <span className="section-kicker">CLAIMS</span>
                    <h2>Select a claim</h2>
                  </div>
                </div>
                <div className="claim-list">
                  {claims.map((claim) => (
                    <article
                      className={`claim-row ${selectedClaim?.id === claim.id ? "selected-claim" : ""}`}
                      key={claim.id}
                      onClick={() => setSelectedClaimId(claim.id)}
                      style={{ cursor: "pointer" }}
                    >
                      <span className="icon-tile mint">
                        <Landmark size={18} />
                      </span>
                      <div className="claim-main">
                        <div className="claim-title-line">
                          <h3>{claim.title ?? claim.entitlement_code}</h3>
                          <span className="status-pill">
                            <span />
                            {claim.lifecycle_status}
                          </span>
                        </div>
                        <p>{claim.eligibility_status}</p>
                      </div>
                    </article>
                  ))}
                </div>
              </section>

              <section className="panel">
                {selectedClaim ? (
                  <>
                    <div className="panel-heading">
                      <div>
                        <span className="section-kicker">CLAIM WORKSPACE</span>
                        <h2>{selectedClaim.title ?? selectedClaim.entitlement_code}</h2>
                      </div>
                      <button
                        className="small-add"
                        onClick={() => handleDraftExport(selectedClaim.id)}
                      >
                        <Download size={14} /> Export Draft
                      </button>
                    </div>
                    <p className="panel-intro">
                      Status: <strong>{selectedClaim.lifecycle_status}</strong> · Eligibility:{" "}
                      <strong>{selectedClaim.eligibility_status}</strong>
                    </p>
                    {selectedClaim.official_sources.length > 0 && (
                      <div className="workspace-block">
                        <strong>Official sources</strong>
                        <ul className="source-list">
                          {selectedClaim.official_sources.map((src) => (
                            <li key={src.url}>
                              <a href={src.url} target="_blank" rel="noreferrer">
                                {src.label} <ExternalLink size={12} />
                              </a>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <div className="workspace-block">
                      <strong>Claim timeline</strong>
                      <div className="timeline-list">
                        {timeline
                          .filter((t) => !t.claim_id || t.claim_id === selectedClaim.id)
                          .map((ev) => (
                            <div className="timeline-item" key={ev.id}>
                              <span className="timeline-badge">{ev.event_type}</span>
                              <p>{ev.summary}</p>
                              <small>{new Date(ev.occurred_at).toLocaleString()}</small>
                            </div>
                          ))}
                      </div>
                    </div>
                  </>
                ) : (
                  <p>No claims discovered yet. Describe your retirement circumstances in the voice dock above.</p>
                )}
              </section>
            </div>
          )}

          {snapshot && view === "Action plan" && (
            <section className="panel">
              <div className="panel-heading">
                <div>
                  <span className="section-kicker">PRIORITIZED DEPENDENCIES</span>
                  <h2>Action Plan</h2>
                </div>
              </div>
              <div className="action-list">
                {actions.map((action) => (
                  <article
                    className={`action-row ${action.status === "DONE" ? "is-done" : ""}`}
                    key={action.id}
                  >
                    <span className="action-check">{action.status === "DONE" && <Check size={13} />}</span>
                    <div className="action-copy">
                      <h3>
                        #{action.priority} · {action.title ?? action.type}
                      </h3>
                      <p>{action.description}</p>
                      <small>
                        Status: {action.status} · Affects {action.affected_claim_ids.length} claim(s)
                      </small>
                    </div>
                  </article>
                ))}
              </div>
            </section>
          )}

          {snapshot && view === "Documents" && (
            <div className="content-grid">
              <section className="panel">
                <div className="panel-heading">
                  <div>
                    <span className="section-kicker">UPLOAD &amp; VALIDATE</span>
                    <h2>Documents</h2>
                  </div>
                </div>
                <div className="upload-bar">
                  <select value={docType} onChange={(e) => setDocType(e.target.value)} aria-label="Document type">
                    <option value="identity_proof">Identity proof</option>
                    <option value="service_record">Employment service record (including corrected copy)</option>
                    <option value="retirement_order">Retirement order</option>
                    <option value="correction_proof">Correction proof</option>
                  </select>
                  <label>
                    <input type="checkbox" checked={externalProcessingConsent} onChange={(e) => setExternalProcessingConsent(e.target.checked)} />
                    Send this document to Gemini or GroqCloud for extraction
                  </label>
                  <label className="small-add" style={{ cursor: "pointer" }}>
                    <Upload size={14} /> {uploading ? "Uploading…" : "Upload document"}
                    <input
                      type="file"
                      accept=".pdf,image/*"
                      onChange={handleDocumentUpload}
                      hidden
                      disabled={uploading}
                    />
                  </label>
                </div>

                <div className="claim-list">
                  {documents.map((doc) => (
                    <article className="claim-row" key={doc.id}>
                      <span className="icon-tile lavender">
                        <FileText size={18} />
                      </span>
                      <div className="claim-main">
                        <div className="claim-title-line">
                          <h3>{doc.type}</h3>
                          <span
                            className={`status-pill ${
                              doc.verification_status === "DISCREPANCY_DETECTED" ? "status-warn" : "status-ready"
                            }`}
                          >
                            <span />
                            {doc.verification_status}
                          </span>
                        </div>
                        <p>
                          {doc.extracted_field_summaries.map((f) => `${f.field}: ${f.value}`).join(" · ")}
                        </p>
                        {doc.verification_status === "AWAITING_REVIEW" && (
                          <button className="text-button" onClick={() => handleDocumentConfirmation(doc.id)}>
                            Confirm reviewed fields
                          </button>
                        )}
                      </div>
                    </article>
                  ))}
                </div>
              </section>

              <section className="panel">
                <div className="panel-heading">
                  <div>
                    <span className="section-kicker">DISCREPANCY DETECTION</span>
                    <h2>Document Issues</h2>
                  </div>
                </div>
                <div className="action-list">
                  {issues.map((issue) => (
                    <article className="action-row" key={issue.id}>
                      <span className="action-check">
                        {issue.resolution_status === "RESOLVED" ? <Check size={13} /> : "!"}
                      </span>
                      <div className="action-copy">
                        <h3>
                          {issue.field} ({issue.severity})
                        </h3>
                        <p>{issue.summary}</p>
                        <small>
                          Status: {issue.resolution_status} · Affects {issue.affected_claim_ids.length} claim(s)
                        </small>
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            </div>
          )}

          {snapshot && view === "Activity" && (
            <section className="panel">
              <div className="panel-heading">
                <div>
                  <span className="section-kicker">AUDIT TRAIL</span>
                  <h2>Case Timeline</h2>
                </div>
              </div>
              <div className="timeline-list">
                {timeline.map((ev) => (
                  <div className="timeline-item" key={ev.id}>
                    <span className="timeline-badge">{ev.event_type}</span>
                    <p>{ev.summary}</p>
                    <small>{new Date(ev.occurred_at).toLocaleString()}</small>
                  </div>
                ))}
              </div>
            </section>
          )}

          <section className="bottom-row">
            <div className="source-note">
              <span className="source-shield">
                <ShieldCheck size={17} />
              </span>
              <div>
                <strong>Guidance grounded in official sources</strong>
                <p>Eligibility rules and institutional links are separated from simulated demo actions.</p>
              </div>
            </div>
            <div className="privacy-note">
              <LockKeyhole size={15} />
              <span>API keys stay server-side</span>
            </div>
          </section>
        </div>
      </main>

      {notice && (
        <div className="toast" role="status">
          <CheckCircle2 size={17} />
          {notice}
          <button onClick={() => setNotice("")} aria-label="Dismiss">
            <X size={15} />
          </button>
        </div>
      )}
    </div>
  );
}

export default App;
