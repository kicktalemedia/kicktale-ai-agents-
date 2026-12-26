import { useMemo, useState } from "react";
import {
  Activity, ArrowDownRight, ArrowUpRight, AudioLines, BadgeCheck, BarChart3,
  Bell, Check, CheckCircle2, ChevronDown, ChevronRight, CircleHelp, Clapperboard,
  Clock3, Command, Compass, FileText, Film, Gauge, Globe2, LayoutDashboard,
  LoaderCircle, Menu, Mic2, Play, Plus, Search, Settings2, ShieldCheck,
  Sparkles, WandSparkles, X, Zap
} from "lucide-react";

const DEFAULT_API = "https://kicktale-ai-researcher.onrender.com";
const nav = [
  { label: "Workspace", items: [{ id: "overview", name: "Overview", icon: LayoutDashboard }, { id: "research", name: "Story research", icon: Compass }, { id: "selection", name: "Selection & approval", icon: BadgeCheck }] },
  { label: "Create", items: [{ id: "script", name: "Script studio", icon: FileText }, { id: "visuals", name: "Visual direction", icon: Clapperboard }, { id: "voice", name: "Voiceover", icon: AudioLines }, { id: "render", name: "Video renderer", icon: Film }] },
  { label: "Manage", items: [{ id: "quality", name: "Quality control", icon: ShieldCheck }, { id: "settings", name: "Settings", icon: Settings2 }] }
];
const categories = ["AI_AND_TECHNOLOGY","HISTORY","GHOST_AND_PARANORMAL","SCIENCE_AND_SPACE","NATURE_AND_ANIMALS","MYSTERIES","UNBELIEVABLE_REAL_STORIES"];
const pretty = (s="") => s.toLowerCase().replaceAll("_"," ").replace(/\b\w/g, c=>c.toUpperCase());
const score = (n) => Number.isFinite(Number(n)) ? Math.round(Number(n)) : "—";

function App() {
  const [api, setApi] = useState(localStorage.getItem("kicktale-api") || DEFAULT_API);
  const [page, setPage] = useState("overview");
  const [mobileNav, setMobileNav] = useState(false);
  const [connected, setConnected] = useState(false);
  const [health, setHealth] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [research, setResearch] = useState(null);
  const [script, setScript] = useState(null);
  const [storyApproved, setStoryApproved] = useState(false);
  const [scriptApproved, setScriptApproved] = useState(false);
  const [limit, setLimit] = useState(6);
  const [days, setDays] = useState(7);
  const [showSettings, setShowSettings] = useState(false);
  const winner = research?.selected_story;
  const candidates = research?.ranked_candidates || [];
  const selection = research?.story_selection_agent?.selection?.selected_stories?.[0] || research?.story_selection_agent?.selection?.winning_story;
  const status = research?.status || "Not started";
  const currentStage = script ? "Script ready" : winner ? "Awaiting your approval" : research ? "Research complete" : "Ready to research";

  const request = async (path, body) => {
    const response = await fetch(api.replace(/\/$/, "") + path, {
      method: "POST", headers: { "Content-Type": "application/json", "Accept": "application/json" },
      body: JSON.stringify(body)
    });
    const type = response.headers.get("content-type") || "";
    if (!response.ok) {
      let detail = response.statusText;
      try { const payload = await response.json(); detail = typeof payload.detail === "string" ? payload.detail : JSON.stringify(payload.detail || payload); } catch {}
      throw new Error("API " + response.status + ": " + detail);
    }
    if (type.includes("application/json")) return response.json();
    return response;
  };
  const checkConnection = async (url=api) => {
    setBusy("health"); setError("");
    try {
      const res = await fetch(url.replace(/\/$/, "") + "/health");
      if (!res.ok) throw new Error("Health check returned HTTP " + res.status);
      const data = await res.json(); setHealth(data); setConnected(true); setApi(url); localStorage.setItem("kicktale-api",url);
      return data;
    } catch (e) { setConnected(false); setHealth(null); setError(e.message + ". Check the API URL and CORS configuration."); throw e; }
    finally { setBusy(""); }
  };
  const runResearch = async () => {
    setBusy("research"); setError(""); setResearch(null); setScript(null); setStoryApproved(false); setScriptApproved(false);
    try {
      const data = await request("/research-trends", { limit: Number(limit), days_back: Number(days) });
      setResearch(data); setPage("selection");
    } catch(e) { setError(e.message); }
    finally { setBusy(""); }
  };
  const approveStoryAndWrite = async () => {
    if (!winner) return;
    setBusy("script"); setError("");
    try {
      const data = await request("/write-script", {
        headline: winner.headline || winner.title,
        story_summary: winner.story_summary || winner.summary || winner.description || winner.headline,
        story_angle: winner.story_angle || winner.selection_reason || "Explain the documented discovery and why it matters.",
        hook_idea: winner.hook_idea || "",
        target_duration: 55,
        story_category: winner.category || winner.story_category || research?.selected_category || "UNBELIEVABLE_REAL_STORIES",
        evidence_status: winner.evidence_status || "UNVERIFIED",
        verification_report: JSON.stringify(winner.verification || winner.verification_report || research?.research_quality_assessment || {}),
        unsupported_details: winner.unsupported_details || [],
        source_material: (research?.source_material || []).slice(0, 30)
      });
      setScript(data); setStoryApproved(true); setScriptApproved(false); setPage("script");
    } catch(e) { setError(e.message); }
    finally { setBusy(""); }
  };
  const editorial = selection || research?.story_selection_agent?.selected_editorial_story || {};\n  const selectedHeadline = winner?.suggested_title || winner?.topic || winner?.headline || winner?.title || editorial?.headline;
  const navPage = nav.flatMap(g=>g.items).find(x=>x.id===page);
  const stats = [
    { label: "Stories discovered", value: research?.articles_found ?? "—", note: "Across 7 categories", icon: Search },
    { label: "Candidates evaluated", value: research?.story_candidates_found ?? "—", note: "After duplicate filtering", icon: BarChart3 },
    { label: "Selected story", value: winner ? "01" : "—", note: winner ? "Waiting for approval" : "No winner yet", icon: Sparkles },
    { label: "Production status", value: script ? "01" : "00", note: script ? "Script generated" : "Not started", icon: Clapperboard }
  ];
  return <div className="app-shell">
    <aside className={`sidebar ${mobileNav?"sidebar-open":""}`}>
      <div className="brand"><div className="brand-mark">K</div><div><div className="brand-name">KICKTALE</div><div className="brand-sub">CREATOR STUDIO</div></div><button className="icon-btn mobile-close" onClick={()=>setMobileNav(false)}><X size={18}/></button></div>
      <div className="workspace-switch"><div className="workspace-avatar">KT</div><div className="workspace-copy"><b>My workspace</b><span>Creator plan</span></div><ChevronDown size={15}/></div>
      {nav.map(group=><div className="nav-group" key={group.label}><div className="nav-label">{group.label}</div>{group.items.map(item=><button key={item.id} className={`nav-item ${page===item.id?"active":""}`} onClick={()=>{setPage(item.id);setMobileNav(false)}}><item.icon size={17}/><span>{item.name}</span>{item.id==="selection"&&winner&&!storyApproved&&<i className="nav-dot"/>}</button>)}</div>)}
      <div className="sidebar-bottom"><div className="help-card"><div className="help-icon"><CircleHelp size={17}/></div><b>Need a hand?</b><p>Your AI production team is ready when you are.</p><button onClick={()=>setPage("settings")}>API & help <ArrowUpRight size={13}/></button></div><div className="profile"><div className="profile-avatar">K</div><div><b>KICKTALE</b><span>Every Story Has a Secret.</span></div><button className="icon-btn" onClick={()=>setPage("settings")}><Settings2 size={17}/></button></div></div>
    </aside>
    {mobileNav&&<div className="mobile-scrim" onClick={()=>setMobileNav(false)}/>}
    <main className="main-area">
      <header className="topbar"><div className="top-left"><button className="icon-btn mobile-menu" onClick={()=>setMobileNav(true)}><Menu size={19}/></button><div className="crumb">Workspace <ChevronRight size={13}/><b>{navPage?.name || "Overview"}</b></div></div><div className="top-actions"><div className={`api-pill ${connected?"online":""}`}><span/>{connected?"API connected":"API not connected"}</div><button className="icon-btn notification" title="Notifications"><Bell size={17}/></button><div className="top-avatar">KT</div></div></header>
      <div className="content">
        {error&&<div className="error-banner"><X size={17}/><span>{error}</span><button onClick={()=>setError("")}><X size={15}/></button></div>}
        {page==="overview"&&<><div className="page-heading"><div><div className="eyebrow"><span className="eyebrow-line"/> YOUR STORY WORKSPACE</div><h1>Good stories deserve<br/><em>great storytelling.</em></h1><p>Discover the story. Shape the narrative. Create the Short.</p></div><button className="primary-btn" onClick={runResearch} disabled={!!busy}><Sparkles size={16}/>{busy==="research"?"Researching…":"Start new research"}<ArrowUpRight size={16}/></button></div>
          <div className="hero-panel"><div className="hero-glow"/><div className="hero-content"><div className="hero-kicker"><span className="pulse"/> KICKTALE INTELLIGENCE</div><h2>Every story has<br/><span>a secret.</span></h2><p>Seven categories. One standout story.<br/>Your next Short starts here.</p><button className="hero-btn" onClick={runResearch} disabled={!!busy}><WandSparkles size={16}/> {busy==="research"?"Finding stories…":"Discover today's stories"} <ChevronRight size={16}/></button></div><div className="hero-art"><div className="orbit orbit-one"/><div className="orbit orbit-two"/><div className="orbit orbit-three"/><div className="hero-core"><span>K</span><small>STORY<br/>ENGINE</small></div><div className="orbit-tag tag-one"><Globe2 size={14}/> 07 CATEGORIES</div><div className="orbit-tag tag-two"><Zap size={14}/> AI POWERED</div><div className="orbit-tag tag-three"><Film size={14}/> SHORTS ONLY</div></div><div className="hero-foot"><span>01 / DISCOVER</span><span>02 / SELECT</span><span>03 / CREATE</span></div></div>
          <div className="section-head"><div><h3>Studio overview</h3><p>Your latest pipeline activity at a glance.</p></div><span className="live-label"><span/> LIVE WORKSPACE</span></div>
          <div className="stats-grid">{stats.map((s,i)=><div className="stat-card" key={s.label}><div className="stat-top"><span>{s.label}</span><s.icon size={17}/></div><div className="stat-value">{s.value}</div><div className="stat-note">{s.note}</div></div>)}</div>
          <div className="lower-grid"><div className="panel pipeline-panel"><div className="panel-heading"><div><h3>Production pipeline</h3><p>From discovery to final review.</p></div><span className="subtle-tag">SHORTS WORKFLOW</span></div><div className="pipeline">{[{n:"01",name:"Research",sub:"Discover stories",done:!!research,icon:Compass},{n:"02",name:"Story selection",sub:"AI editorial pick",done:!!winner,icon:Sparkles},{n:"03",name:"Script",sub:"55-second narration",done:!!script,icon:FileText},{n:"04",name:"Visuals & voice",sub:"Assets and narration",done:false,icon:AudioLines},{n:"05",name:"Render & QC",sub:"Final Short review",done:false,icon:Film}].map((p,i)=><div className={`pipe-step ${p.done?"done":""}`} key={p.n}><div className="pipe-icon"><p.icon size={16}/></div><div className="pipe-copy"><b>{p.name}</b><span>{p.sub}</span></div><div className="pipe-status">{p.done?<CheckCircle2 size={16}/>:i===0&&!research?"Ready":"Waiting"}</div>{i!==4&&<div className="pipe-line"/>}</div>)}</div></div>
          <div className="panel activity-panel"><div className="panel-heading"><div><h3>Current project</h3><p>Your active story workspace.</p></div><span className="status-tag">{currentStage}</span></div>{winner?<><div className="project-category">{pretty(winner.category||winner.story_category||research?.selected_category)}</div><h4 className="project-title">{selectedHeadline}</h4><p className="project-desc">{winner.summary||winner.story_summary||"Your selected story is ready for review."}</p><button className="text-btn" onClick={()=>setPage("selection")}>Open story <ArrowUpRight size={15}/></button></>:<div className="empty-state"><div className="empty-icon"><Sparkles size={20}/></div><b>No active story yet</b><p>Run research to let the agents find your next story.</p><button className="secondary-btn" onClick={runResearch} disabled={!!busy}>Find a story <ArrowUpRight size={14}/></button></div>}</div></div>
        </>}
        {page==="research"&&<><div className="page-title-row"><div><div className="eyebrow">DISCOVERY ENGINE</div><h1>Story research</h1><p>Search all seven KICKTALE categories for fresh stories.</p></div><button className="primary-btn" onClick={runResearch} disabled={!!busy}><Sparkles size={16}/>{busy==="research"?"Researching…":"Run research"}</button></div><div className="panel research-controls"><div><label>Research window</label><select value={days} onChange={e=>setDays(e.target.value)}><option value="7">Last 7 days</option><option value="3">Last 3 days</option><option value="14">Last 14 days</option><option value="30">Last 30 days</option></select></div><div><label>Candidate limit</label><select value={limit} onChange={e=>setLimit(e.target.value)}><option value="3">3 candidates</option><option value="6">6 candidates</option><option value="9">9 candidates</option><option value="12">12 candidates</option></select></div><div className="category-summary"><span>Searching across</span><b>07 editorial categories</b></div></div><div className="category-grid">{categories.map((c,i)=><div className="category-chip" key={c}><span>0{i+1}</span>{pretty(c)}</div>)}</div>{research?<div className="panel result-panel"><div className="panel-heading"><div><h3>Latest research run</h3><p>{research.articles_found||0} articles · {research.story_candidates_found||0} candidates · {research.research_period_days||days} day window</p></div><span className={`status-tag ${research.status==="completed"?"success":""}`}>{research.status}</span></div><button className="text-btn" onClick={()=>setPage("selection")}>Review selection <ArrowUpRight size={15}/></button></div>:<div className="empty-wide"><Search size={23}/><h3>Your research results will appear here</h3><p>Run research to discover recent stories, sources and audience signals.</p></div>}</>}
        {page==="selection"&&<><div className="page-title-row"><div><div className="eyebrow">EDITORIAL DECISION</div><h1>Selection & approval</h1><p>The Story Selection Agent recommends one story. You make the final call.</p></div><span className="weight-chip">40 / 35 / 25 scoring</span></div>{!research?<div className="empty-wide"><Sparkles size={23}/><h3>No selection to review</h3><p>Run story research first. The selector receives candidates automatically.</p><button className="primary-btn" onClick={runResearch}>Start research <ArrowUpRight size={15}/></button></div>:winner?<><div className="winner-card"><div className="winner-top"><div className="winner-badge"><Sparkles size={14}/> AI EDITOR'S PICK</div><span className="status-tag warning">{storyApproved?"Approved by you":"Awaiting your review"}</span></div><div className="winner-body"><div className="winner-copy"><div className="project-category">{pretty(winner.category||winner.story_category||research.selected_category)}</div><h2>{selectedHeadline}</h2><p>{winner.story_summary||winner.summary||"No summary was returned by the API."}</p><div className="hook-box"><span>STORY ANGLE</span><b>{editorial.story_angle||editorial.selection_reason||"Review the research evidence before approving."}</b></div><div className="winner-actions"><button className="primary-btn" onClick={approveStoryAndWrite} disabled={!!busy||storyApproved}>{busy==="script"?<LoaderCircle className="spin" size={16}/> :<Check size={16}/>} {storyApproved?"Story approved":"Approve & write script"}</button><button className="secondary-btn" onClick={()=>setPage("research")}>Back to research</button></div></div><div className="score-panel"><div className="score-big">{score(selection?.total_score??winner.total_score??winner.selection_score)}<small>/100</small></div><span className="score-caption">EDITORIAL SCORE</span>{[{label:"Storytelling",value:selection?.storytelling_interest_score??winner.storytelling_interest_score,max:40},{label:"Audience potential",value:selection?.audience_potential_score??winner.audience_potential_score,max:35},{label:"Research availability",value:selection?.research_availability_score??winner.research_availability_score,max:25}].map(x=><div className="score-row" key={x.label}><div><span>{x.label}</span><b>{score(x.value)} / {x.max}</b></div><div className="score-track"><i style={{width:`${Math.min(100,Math.max(0,Number(x.value)||0)/x.max*100)}%`}}/></div></div>)}<div className="score-note"><ShieldCheck size={15}/> Scores are AI assessments, not proof of factual accuracy.</div></div></div><div className="winner-footer"><span><ShieldCheck size={14}/> Evidence status: <b>{winner.evidence_status||"UNVERIFIED"}</b></span><span>Selection by dedicated Story Selector Agent</span></div></div><div className="section-head"><div><h3>Other candidates</h3><p>Research Agent's ranked alternatives.</p></div><span className="subtle-tag">{candidates.length} CANDIDATES</span></div><div className="candidate-list">{candidates.filter(c=>(c.suggested_title||c.topic||c.headline||c.title)!==selectedHeadline).map((c,i)=><div className="candidate-row" key={c.candidate_reference||i}><span className="candidate-rank">#{i+1}</span><div className="candidate-info"><b>{c.suggested_title||c.topic||c.headline||c.title}</b><span>{pretty(c.category||c.story_category)} · {c.source_publishers?.length??"—"} sources</span></div><b className="candidate-score">{score(c.total_score??c.final_score??c.story_selection_score??c.metrics?.story_selection_score)}</b><ChevronRight size={16}/></div>)}</div></>:<div className="empty-wide"><ShieldCheck size={23}/><h3>No story was selected</h3><p>{research.recommendation||research.story_selection_error||"The selector did not return a valid winner. Review the ranked candidates and warnings."}</p><button className="secondary-btn" onClick={()=>setPage("research")}>View research results</button></div>}</>}
        {page==="script"&&<><div className="page-title-row"><div><div className="eyebrow">NARRATIVE WORKSHOP</div><h1>Script studio</h1><p>Shape the story into a cinematic, 55-second Short.</p></div>{script&&<span className="status-tag success">SCRIPT GENERATED</span>}</div>{!script?<div className="empty-wide"><FileText size={23}/><h3>No script generated yet</h3><p>Approve a selected story to send it to the Scriptwriter Agent.</p><button className="secondary-btn" onClick={()=>setPage("selection")}>Review selected story</button></div>:<div className="panel script-panel"><div className="panel-heading"><div><h3>{selectedHeadline}</h3><p>Scriptwriter Agent · Human review required</p></div><span className="subtle-tag">SHORTS · 9:16</span></div><pre>{JSON.stringify(script,null,2)}</pre><div className="script-actions"><button className="primary-btn" onClick={()=>setScriptApproved(true)} disabled={scriptApproved}><Check size={16}/>{scriptApproved?"Script approved":"Approve script"}</button><button className="secondary-btn" onClick={()=>GenNoop()}>Export / copy coming soon</button></div>{scriptApproved&&<div className="success-note"><CheckCircle2 size={16}/> Script approval recorded in this browser. Visual, voice and rendering handoffs are not yet connected in this dashboard.</div>}</div>}</>}
        {["visuals","voice","render","quality"].includes(page)&&<div className="page-title-row"><div><div className="eyebrow">PRODUCTION WORKSPACE</div><h1>{navPage?.name}</h1><p>Production tools for your approved KICKTALE Short.</p></div></div>}
        {["visuals","voice","render","quality"].includes(page)&&<div className="panel coming-panel"><div className="coming-icon"><WandSparkles size={22}/></div><span className="subtle-tag">NEXT INTEGRATION</span><h2>This studio is being connected.</h2><p>The API has separate endpoints for visual planning, stock assets, ElevenLabs voiceover, FFmpeg rendering and quality checks. We'll connect each handoff after verifying its request and response format. No production action will run before your approval.</p><div className="coming-steps"><span><CheckCircle2 size={15}/> API endpoints identified</span><span><Clock3 size={15}/> Frontend handoff pending</span></div></div>}
        {page==="settings"&&<><div className="page-title-row"><div><div className="eyebrow">WORKSPACE CONFIGURATION</div><h1>Settings</h1><p>Connect Creator Studio to your KICKTALE API.</p></div></div><div className="panel settings-panel"><div className="panel-heading"><div><h3>API connection</h3><p>Use your deployed FastAPI service.</p></div><span className={`status-tag ${connected?"success":""}`}>{connected?"CONNECTED":"NOT CONNECTED"}</span></div><label>API base URL</label><input value={api} onChange={e=>setApi(e.target.value)} placeholder="https://your-api.onrender.com"/><div className="settings-actions"><button className="primary-btn" onClick={()=>checkConnection()} disabled={busy==="health"}>{busy==="health"?<LoaderCircle className="spin" size={16}/>:<Activity size={16}/>} Test connection</button><button className="secondary-btn" onClick={()=>{setApi(DEFAULT_API);localStorage.setItem("kicktale-api",DEFAULT_API)}}>Reset default</button></div>{health&&<pre className="health-json">{JSON.stringify(health,null,2)}</pre>}<p className="settings-hint">The API URL is saved in this browser only. Never enter Groq, ElevenLabs or other secret API keys here.</p></div></>}
      </div>
      <footer className="footer"><span>© 2026 KICKTALE CREATOR STUDIO</span><span>EVERY STORY HAS A SECRET <i>✦</i></span><span>SHORTS ONLY · HUMAN APPROVAL FIRST</span></footer>
    </main>
  </div>;
}
function GenNoop(){ }
export default App;
