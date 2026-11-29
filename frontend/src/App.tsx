import { useState, type FormEvent } from "react";
import {
  Activity, ArrowDownRight, ArrowRight, ArrowUpRight, AudioLines, Bell,
  Check, CheckCircle2, ChevronDown, CircleHelp, Clock3, FileCheck2,
  FileText, Filter, Flag, FolderOpen, HeartHandshake, Home, Landmark,
  Languages, LifeBuoy, LockKeyhole, Menu, Mic2, MoreHorizontal, Plus,
  Search, Settings2, ShieldCheck, Sparkles, Upload, UserRound, WalletCards,
  X,
} from "lucide-react";

type View = "Overview" | "My claims" | "Action plan" | "Documents" | "Activity";
type Claim = { title: string; organization: string; status: string; progress: number; amount: string; icon: "bank" | "heart" | "file"; tone: string };

const initialClaims: Claim[] = [
  { title: "EPF account transfer", organization: "Employees' Provident Fund", status: "In progress", progress: 68, amount: "₹1,24,800", icon: "bank", tone: "mint" },
  { title: "Group insurance benefit", organization: "Workplace insurance", status: "Needs attention", progress: 36, amount: "₹2,00,000", icon: "heart", tone: "peach" },
  { title: "Gratuity settlement", organization: "Previous employer", status: "Ready to prepare", progress: 82, amount: "₹86,400", icon: "file", tone: "lavender" },
];

const initialActions = [
  { title: "Update your name on the EPF profile", detail: "Unblocks 2 claims · Usually takes 5–7 days", urgent: true, done: false },
  { title: "Upload your latest bank passbook", detail: "Needed for your insurance benefit", urgent: false, done: false },
  { title: "Review gratuity application draft", detail: "Ready for your review", urgent: false, done: false },
];

function IconTile({ icon, tone }: { icon: Claim["icon"]; tone: string }) {
  const Icon = icon === "bank" ? Landmark : icon === "heart" ? HeartHandshake : FileText;
  return <span className={`icon-tile ${tone}`}><Icon size={19} strokeWidth={1.8} /></span>;
}

function App() {
  const [view, setView] = useState<View>("Overview");
  const [claims, setClaims] = useState(initialClaims);
  const [actions, setActions] = useState(initialActions);
  const [transcript, setTranscript] = useState("");
  const [notice, setNotice] = useState("");
  const [mobileOpen, setMobileOpen] = useState(false);

  function addVoiceNote(event: FormEvent) {
    event.preventDefault();
    if (!transcript.trim()) return;
    setNotice("Your note is saved to this demo case. Review it before taking action.");
    setTranscript("");
  }

  function finishAction(index: number) {
    setActions((items) => items.map((item, i) => i === index ? { ...item, done: !item.done } : item));
    setNotice("Action plan updated.");
  }

  function addClaim() {
    setClaims((items) => [...items, {
      title: "New benefit to explore", organization: "Added to your workspace", status: "Needs review", progress: 8, amount: "To be checked", icon: "file", tone: "sky",
    }]);
    setNotice("A new claim has been added to your workspace.");
  }

  return (
    <div className="app-shell">
      <aside className={`sidebar ${mobileOpen ? "open" : ""}`}>
        <a className="brand" href="#overview" onClick={() => setView("Overview")}>
          <span className="brand-mark"><Activity size={18} strokeWidth={2.5} /></span>
          <span>claimrelay<span className="brand-dot">.</span></span>
          <button className="icon-button mobile-close" onClick={() => setMobileOpen(false)} aria-label="Close menu"><X size={18} /></button>
        </a>
        <div className="workspace-label">YOUR WORKSPACE</div>
        <nav className="main-nav" aria-label="Main navigation">
          {([
            ["Overview", Home], ["My claims", WalletCards], ["Action plan", CheckCircle2], ["Documents", FolderOpen], ["Activity", Activity],
          ] as const).map(([label, Icon]) => (
            <button className={`nav-item ${view === label ? "active" : ""}`} key={label} onClick={() => { setView(label); setMobileOpen(false); }}>
              <Icon size={18} strokeWidth={1.8} /><span>{label}</span>{label === "Action plan" && <span className="nav-count">3</span>}
            </button>
          ))}
        </nav>
        <div className="sidebar-spacer" />
        <div className="help-card"><span className="help-icon"><LifeBuoy size={17} /></span><div><strong>Need a hand?</strong><p>We’re here to help you move forward.</p><button onClick={() => setNotice("Help centre is coming soon.")}>Visit help centre <ArrowRight size={13} /></button></div></div>
        <button className="profile-row"><span className="avatar">AK</span><span className="profile-copy"><strong>Arjun Kumar</strong><small>Personal workspace</small></span><MoreHorizontal size={19} /></button>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <button className="icon-button menu-toggle" onClick={() => setMobileOpen(true)} aria-label="Open menu"><Menu size={20} /></button>
          <div className="breadcrumbs"><span>Workspace</span><span className="crumb-slash">/</span><strong>{view}</strong></div>
          <div className="topbar-actions"><button className="language-button"><Languages size={16} /> English <ChevronDown size={14} /></button><button className="icon-button notification-button" aria-label="Notifications"><Bell size={18} /><i /></button><span className="top-avatar">AK</span></div>
        </header>

        <div className="page-content">
          <div className="welcome-row"><div><div className="eyebrow">SUNDAY, 29 NOVEMBER 2026 <span className="eyebrow-dot">·</span> YOUR BENEFITS, IN ONE PLACE</div><h1>{view === "Overview" ? <>Good morning, Arjun <span className="wave">✳</span></> : view}</h1><p className="welcome-subtitle">{view === "Overview" ? "A little progress today can make a big difference tomorrow." : `Keep your ${view.toLowerCase()} moving, one clear step at a time.`}</p></div><button className="outline-button" onClick={() => setNotice("Your demo workspace is up to date.")}><Clock3 size={16} /> Last synced just now</button></div>

          <section className="voice-banner">
            <div className="voice-orb"><AudioLines size={23} /></div>
            <div className="voice-copy"><span className="voice-kicker"><span className="live-dot" /> YOUR VOICE, YOUR STARTING POINT</span><h2>What’s on your mind?</h2><p>Tell us what changed. We’ll help figure out the next step.</p></div>
            <form className="voice-entry" onSubmit={addVoiceNote}><Mic2 size={17} /><input value={transcript} onChange={(event) => setTranscript(event.target.value)} placeholder="Try: I changed jobs last month…" aria-label="Describe what happened" /><button type="submit" aria-label="Save voice note"><ArrowRight size={18} /></button><small>Type here or dictate with Wispr Flow</small></form>
            <div className="voice-spark spark-one">✳</div><div className="voice-spark spark-two">✳</div>
          </section>

          <div className="section-heading"><div><span className="section-kicker">YOUR SNAPSHOT</span><h2>Everything, at a glance</h2></div><button className="text-button" onClick={() => setView("My claims")}>View all claims <ArrowRight size={15} /></button></div>

          <section className="stats-grid" aria-label="Claims summary">
            <article className="stat-card"><span className="stat-icon mint"><WalletCards size={18} /></span><span className="stat-label">Active claims</span><div className="stat-value">{claims.length}<span className="stat-trend"><ArrowUpRight size={13} /> +1 this month</span></div><div className="stat-foot">Across 3 institutions</div></article>
            <article className="stat-card"><span className="stat-icon peach"><Sparkles size={18} /></span><span className="stat-label">Potential benefits</span><div className="stat-value">₹4.1L<span className="stat-trend neutral">to explore</span></div><div className="stat-foot">Based on your shared details</div></article>
            <article className="stat-card"><span className="stat-icon lavender"><CheckCircle2 size={18} /></span><span className="stat-label">Completed this month</span><div className="stat-value">2<span className="stat-trend"><ArrowUpRight size={13} /> Looking good</span></div><div className="stat-foot">You’re building momentum</div></article>
            <article className="stat-card"><span className="stat-icon butter"><Clock3 size={18} /></span><span className="stat-label">Needs your attention</span><div className="stat-value">{actions.filter((action) => !action.done).length}<span className="stat-trend attention"><ArrowDownRight size={13} /> Next step ready</span></div><div className="stat-foot">One step can unblock 2 claims</div></article>
          </section>

          <div className="content-grid">
            <section className="panel claims-panel"><div className="panel-heading"><div><span className="section-kicker">IN PROGRESS</span><h2>Your claims</h2></div><div className="panel-actions"><button className="icon-button subtle" aria-label="Filter claims" onClick={() => setNotice("Showing all claims.")}><Filter size={17} /></button><button className="small-add" onClick={addClaim}><Plus size={15} /> Add claim</button></div></div>
              <div className="claim-list">{claims.map((claim, index) => <article className="claim-row" key={`${claim.title}-${index}`}><IconTile icon={claim.icon} tone={claim.tone} /><div className="claim-main"><div className="claim-title-line"><h3>{claim.title}</h3><span className={`status-pill ${claim.status === "Needs attention" ? "status-warn" : claim.status === "Ready to prepare" ? "status-ready" : ""}`}><span />{claim.status}</span></div><p>{claim.organization}</p><div className="progress-line"><div className="progress-track"><span style={{ width: `${claim.progress}%` }} /></div><small>{claim.progress}% complete</small></div></div><div className="claim-amount"><strong>{claim.amount}</strong><small>Potential value</small></div><button className="row-arrow" aria-label={`Open ${claim.title}`} onClick={() => setView("My claims")}><ArrowRight size={17} /></button></article>)}</div>
              <button className="panel-footer" onClick={() => setView("My claims")}>See all your claims <ArrowRight size={15} /></button>
            </section>

            <section className="panel actions-panel"><div className="panel-heading"><div><span className="section-kicker">A CLEAR NEXT STEP</span><h2>Your action plan</h2></div><button className="icon-button subtle" aria-label="Action plan options"><MoreHorizontal size={19} /></button></div><p className="panel-intro">We’ve sorted what matters most, so you don’t have to.</p><div className="action-list">{actions.map((action, index) => <article className={`action-row ${action.done ? "is-done" : ""}`} key={action.title}><button className="action-check" onClick={() => finishAction(index)} aria-label={action.done ? "Mark incomplete" : "Mark complete"}>{action.done && <Check size={13} />}</button><div className="action-copy"><h3>{action.title}</h3><p>{action.detail}</p>{action.urgent && !action.done && <span className="priority-tag"><Flag size={11} /> HIGH IMPACT</span>}</div><button className="action-arrow" aria-label="Open action" onClick={() => setNotice("This demo keeps action details in your local workspace.")}><ArrowRight size={16} /></button></article>)}</div><button className="panel-footer" onClick={() => setView("Action plan")}>Open full action plan <ArrowRight size={15} /></button></section>
          </div>

          <section className="bottom-row"><div className="source-note"><span className="source-shield"><ShieldCheck size={17} /></span><div><strong>Guidance grounded in official sources</strong><p>We show where information comes from, so you can make decisions with confidence.</p></div><button onClick={() => setNotice("Official source links will appear alongside each benefit.")}><CircleHelp size={17} /></button></div><div className="privacy-note"><LockKeyhole size={15} /><span>Your documents stay private</span><button onClick={() => setNotice("Your data is private to this demo workspace.")}>Learn how <ArrowRight size={13} /></button></div></section>
          <footer className="page-footer"><span>© 2026 ClaimRelay</span><span>Made for your next step <span className="footer-heart">♥</span></span><span><button onClick={() => setView("Documents")}>Your data, your choice</button><span className="footer-separator">·</span><button onClick={() => setNotice("Support details coming soon.")}>Get support</button></span></footer>
        </div>
      </main>

      {notice && <div className="toast" role="status"><CheckCircle2 size={17} />{notice}<button onClick={() => setNotice("")} aria-label="Dismiss"><X size={15} /></button></div>}
    </div>
  );
}

export default App;
