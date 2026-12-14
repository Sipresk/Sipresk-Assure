import { useMemo, useState } from "react";
import { api, post } from "../api";
import { t } from "../i18n";
import { Loading, Msg, PageHead, Pill, useAction, useApi, useApp } from "../ui";

export function Audit() {
  const { lang, me } = useApp();
  const { data, error } = useApi<any[]>(me.permissions.includes("audit.read") ? "/audit" : null);
  const [out, setOut] = useState<any>(null);
  if (!me.permissions.includes("audit.read")) return <><h1>{t("audit", lang)}</h1><p className="locked">Your role cannot read the audit log.</p></>;
  return (
    <>
      <PageHead title={t("audit", lang)} desc={t("auditDesc", lang)} />
      <p className="muted">Append-only. Each entry stores the SHA-256 hash of the entry before it.</p>
      <button className="primary" onClick={() => api("/audit/verify").then(setOut)}>Verify chain</button>
      {out && <p>{out.intact ? <span className="st met">Chain intact: {out.checked} entries</span> : <span className="st notmet">Chain broken at entry {out.broken_at}</span>}</p>}
      {data ? (
        <div className="tbl"><table><thead><tr><th>#</th><th>Time (UTC)</th><th>Actor</th><th>Role</th><th>Action</th><th>Target</th><th>Detail</th><th>Hash</th></tr></thead>
          <tbody>{data.map((e) => <tr key={e.seq}><td className="mono">{e.seq}</td><td className="mono">{e.at}</td><td>{e.actor}</td><td>{e.role}</td><td>{e.action}</td>
            <td className="mono">{e.target}</td><td className="wide">{e.detail}</td><td className="mono" title={e.hash}>{e.hash.slice(0, 12)}</td></tr>)}</tbody></table></div>
      ) : <Loading error={error} />}
    </>
  );
}

export function Trace({ id }: { id?: string }) {
  const { lang } = useApp();
  const list = useApi<any[]>("/findings");
  const [sel, setSel] = useState(id ?? "");
  const key = sel || list.data?.find((f) => f.system === "SYS-C" && f.control === "CTL-NOTICE")?.key || list.data?.[0]?.key;
  const tr = useApi(key ? `/findings/${key}/trace` : null, [key]);
  return (
    <>
      <PageHead title={t("trace", lang)} desc={t("traceDesc", lang)} />
      <label htmlFor="tsel" className="note">Finding <select id="tsel" value={key ?? ""} onChange={(e) => setSel(e.target.value)}>
        {list.data?.map((f) => <option key={f.key} value={f.key}>{f.key} · {f.system} · {f.control} · {t(f.state, lang)}</option>)}</select></label>
      {tr.data ? (() => { const d: any = tr.data; return (
        <div className="chain">
          <div><b>Policy source</b>{d.policy_source.framework_name} · clause {d.policy_source.clause} · source version {d.policy_source.source_version_id ?? "n/a"}</div>
          <div><b>Requirement</b><span className="mono">{d.requirement.key} v{d.requirement.version}</span> {d.requirement.title} · level {d.requirement.min_level}+ · <span className="mono">{JSON.stringify(d.requirement.criteria)}</span> · approved by {d.requirement.approved_by}</div>
          {d.requirement.text && <div><b>Clause text</b><span>{lang === "fr" && d.requirement.text_fr ? d.requirement.text_fr : d.requirement.text}{lang === "fr" && !d.requirement.text_fr ? " (texte français non chargé)" : ""}</span></div>}
          <div><b>Why it applies</b>{d.applicability.system} · {d.applicability.aia_id} · impact level {d.applicability.impact_level} · applies: {String(d.applicability.applies)}</div>
          <div><b>Control</b><span className="mono">{d.control.key}</span> {d.control.title} · {d.control.type}{d.control.rubric && <div className="note">Rubric: {d.control.rubric}</div>}</div>
          <div><b>Evidence considered</b>{d.evidence.length ? d.evidence.map((e: any) => <div key={e.key}><span className="mono">{e.key}</span> {e.title} · {e.languages.join(", ").toUpperCase()} · {e.provided_by} ({e.role}) · <span className="mono">{e.sha256.slice(0, 16)}</span></div>)
            : d.finding.metric?.name ? `Metric ${d.finding.metric.name} = ${d.finding.metric.value} (threshold ${d.finding.metric.threshold}, ${d.finding.metric.period})` : "None"}</div>
          <div><b>Finding</b><span className="mono">{d.finding.key}</span> <Pill s={d.finding.state} /> · confidence {d.finding.confidence.toFixed(2)} · {d.finding.engine_version} {d.finding.model_version} {d.finding.prompt_version}<div>{d.finding.explanation}</div></div>
          <div><b>History</b>{d.history.map((h: any, i: number) => <div key={i}>{h.at.slice(0, 19)} · {h.state}{h.confidence != null ? ` (${h.confidence.toFixed(2)})` : ""} · {h.reason}</div>)}</div>
          <div><b>Human decisions</b>{d.decisions.length ? d.decisions.map((x: any, i: number) => <div key={i}>{x.at.slice(0, 19)} · {x.by}: {x.from} to {x.to} {x.note}</div>) : "None"}
            {d.exceptions.map((x: any) => <div key={x.key}>Exception {x.key} until {x.until.slice(0, 10)}: {x.condition}</div>)}</div>
          <div><b>Tickets</b>{d.tickets.length ? d.tickets.map((x: any) => <div key={x.key}>{x.key} {x.title} · {x.status}</div>) : "None"}</div>
        </div>); })() : <Loading error={tr.error} />}
    </>
  );
}

const COLS = ["framework", "requirement", "control", "evidence", "system"];
const STATE_COLOR: Record<string, string> = { met: "var(--ok)", partial: "var(--warn)", notmet: "var(--bad)", unable: "var(--unk)", na: "var(--na)" };

export function Graph() {
  const { lang } = useApp();
  const [opt, setOpt] = useState({ system: "", evidence: false, na: false, retired: false });
  const [sel, setSel] = useState<string | null>(null);
  const q = `/graph?evidence=${opt.evidence}&na=${opt.na}&retired=${opt.retired}${opt.system ? `&system=${opt.system}` : ""}`;
  const { data, error } = useApi(q, [q]);
  const systems = useApi<any[]>("/systems");
  const layout = useMemo(() => {
    if (!data) return null;
    const d: any = data;
    const cols = COLS.filter((c) => c !== "evidence" || opt.evidence);
    const by: Record<string, any[]> = {};
    cols.forEach((c) => (by[c] = d.nodes.filter((n: any) => n.kind === c)));
    const max = Math.max(...cols.map((c) => by[c].length)), GAP = 28, NW = 150, NH = 20, W = Math.max(900, cols.length * 210);
    const pos: Record<string, { x: number; y: number }> = {};
    cols.forEach((c, i) => by[c].forEach((n, j) => (pos[n.id] = { x: 20 + (i * (W - 40 - NW)) / (cols.length - 1), y: 34 + ((max - by[c].length) * GAP) / 2 + j * GAP })));
    return { d, cols, pos, W, H: 34 + max * GAP + 10, NW, NH };
  }, [data, opt.evidence]);
  const related = useMemo(() => {
    if (!sel || !layout) return null;
    const out = new Set([sel]);
    const walk = (fwd: boolean) => { const q2 = [sel]; while (q2.length) { const n = q2.shift()!; layout.d.edges.forEach((e: any) => { const [a, b] = fwd ? [e.source, e.target] : [e.target, e.source]; if (a === n && !out.has(b)) { out.add(b); q2.push(b); } }); } };
    walk(true); walk(false);
    return out;
  }, [sel, layout]);
  return (
    <>
      <PageHead title={t("graph", lang)} desc={t("graphDesc", lang)} />
      <div className="row">
        <label htmlFor="gs" className="note">System <select id="gs" value={opt.system} onChange={(e) => { setSel(null); setOpt({ ...opt, system: e.target.value }); }}>
          <option value="">All</option>{systems.data?.map((s) => <option key={s.key} value={s.key}>{s.key}</option>)}</select></label>
        {(["evidence", "na", "retired"] as const).map((k) => <label key={k} className="inline"><input type="checkbox" checked={opt[k]} onChange={(e) => setOpt({ ...opt, [k]: e.target.checked })} /> Show {k === "na" ? "not applicable" : k === "retired" ? "retired versions" : "evidence"}</label>)}
        {sel && <button onClick={() => setSel(null)}>Clear selection</button>}
      </div>
      {!layout ? <Loading error={error} /> : (
        <div className="gwrap"><svg viewBox={`0 0 ${layout.W} ${layout.H}`} width={layout.W} height={layout.H} role="img" aria-label="Governance graph">
          {layout.cols.map((c, i) => <text key={c} x={20 + (i * (layout.W - 40 - layout.NW)) / (layout.cols.length - 1)} y={18} className="gh">{c}</text>)}
          {layout.d.edges.map((e: any, i: number) => { const a = layout.pos[e.source], b = layout.pos[e.target]; if (!a || !b) return null;
            const x1 = a.x + layout.NW, y1 = a.y + layout.NH / 2, x2 = b.x, y2 = b.y + layout.NH / 2, mx = (x1 + x2) / 2;
            const on = !related || (related.has(e.source) && related.has(e.target));
            return <path key={i} d={`M${x1} ${y1}C${mx} ${y1},${mx} ${y2},${x2} ${y2}`} style={{ fill: "none", stroke: e.state ? STATE_COLOR[e.state] : "var(--line)", opacity: on ? 1 : 0.08 }} strokeWidth={e.state ? 1.6 : 1} strokeDasharray={e.retired || e.state === "na" ? "4 3" : undefined} />; })}
          {layout.d.nodes.map((n: any) => { const p = layout.pos[n.id]; if (!p) return null; const on = !related || related.has(n.id);
            return <g key={n.id} className={`gn k-${n.kind}`} style={{ opacity: on ? 1 : 0.18, cursor: "pointer" }} onClick={() => setSel(sel === n.id ? null : n.id)} tabIndex={0} role="button" aria-label={`${n.kind} ${n.label}`}
              onKeyDown={(ev) => (ev.key === "Enter" || ev.key === " ") && setSel(sel === n.id ? null : n.id)}>
              <title>{n.title ?? n.label}</title>
              <rect x={p.x} y={p.y} width={layout.NW} height={layout.NH} rx={4} strokeDasharray={n.status === "retired" ? "3 2" : undefined} strokeWidth={sel === n.id ? 2.5 : 1} />
              <text x={p.x + 7} y={p.y + 14}>{n.label.length > 22 ? n.label.slice(0, 21) + "…" : n.label}</text></g>; })}
        </svg></div>)}
      {sel && layout && <div className="card"><b>{sel}</b> · {[...(related ?? [])].filter((x) => x !== sel).length} connected nodes. If this node changes, change impact walks these same links.</div>}
    </>
  );
}

export function Register() {
  const { lang } = useApp();
  const { data, error } = useApi("/register/export");
  const [msg, setMsg] = useState<string | null>(null);
  if (!data) return <Loading error={error} />;
  const json = JSON.stringify((data as any).records, null, 2);
  return (
    <>
      <PageHead title={t("register", lang)} desc={t("registerDesc", lang)} />
      <p className="muted">Only approved, publishable fields, using the column names of the published GC AI Register. Values already in the register are kept; the platform fills the gaps.</p>
      <button className="primary" onClick={() => navigator.clipboard.writeText(json).then(() => setMsg("Copied."), () => setMsg("Copy was blocked; select the text instead."))}>Copy JSON</button>
      <Msg msg={msg} />
      <pre>{json}</pre>
    </>
  );
}

export function Privacy() {
  const { lang, me } = useApp();
  const act = useAction();
  const [text, setText] = useState("Applicant: Marie Tremblay, born on 1988-04-12, SIN 046 454 286, email marie.t@example.ca, phone (613) 555-0142. Lives at 25 Rideau Street, Ottawa K1N 5Y1. PROTECTED B.");
  const [out, setOut] = useState<any>(null);
  if (!me.permissions.includes("privacy.preview")) return <><h1>{t("privacy", lang)}</h1><p className="locked">Only a framework or platform admin can use the preview.</p></>;
  return (
    <>
      <PageHead title={t("privacy", lang)} desc={t("privacyDesc", lang)} />
      <p className="muted">Shows exactly what the LLM would receive. Each value becomes a keyed HMAC-SHA256 token; values never leave the platform.</p>
      <label htmlFor="ptext" className="note">Text</label>
      <textarea id="ptext" rows={5} value={text} onChange={(e) => setText(e.target.value)} />
      <p><button className="primary" onClick={() => act.run(() => post("/privacy/preview", { text }).then(setOut), () => "Checked.")}>Preview what the model sees</button></p>
      <Msg msg={act.msg} />
      {out && (out.blocked ? <p className="locked">Blocked: {out.reason}</p> : <>
        <pre>{out.sanitized}</pre>
        <p className="note">Classification: {out.classification} · replaced: {Object.entries(out.counts).map(([k, v]) => `${k} ${v}`).join(", ") || "nothing"}</p></>)}
    </>
  );
}

export function GcRegister() {
  const { lang, go } = useApp();
  const sum = useApi<any>("/gc-register/summary");
  const [q, setQ] = useState("");
  const [scr, setScr] = useState("");
  const [sel, setSel] = useState<any>(null);
  const list = useApi<any>(`/gc-register?limit=100&q=${encodeURIComponent(q)}&screening=${encodeURIComponent(scr)}`);
  return (
    <>
      <PageHead title={t("gcregister", lang)} desc={t("gcregisterDesc", lang)} />
      <p className="muted">Real data: {sum.data?.source}. Read-only and the same for every department. The screening hint is a first sort, not a scope decision.</p>
      {sum.data && <div className="tiles">
        <div className="tile"><b>{sum.data.total}</b><span>Registered systems</span></div>
        <div className="tile"><b>{sum.data.by_status["In production"] ?? 0}</b><span>In production</span></div>
        <div className="tile"><b>{sum.data.by_personal_info["Y"] ?? 0}</b><span>Use personal information</span></div>
        <div className="tile"><b>{sum.data.by_screening["check first"] ?? 0}</b><span>Check first (public + personal information)</span></div>
        <div className="tile"><b>{sum.data.linked_to_governed_systems}</b><span>Linked to governed systems</span></div>
      </div>}
      <div className="row">
        <label htmlFor="gq">Search<input id="gq" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name or register ID" /></label>
        <label htmlFor="gs">Screening<select id="gs" value={scr} onChange={(e) => setScr(e.target.value)}>
          <option value="">All</option><option>check first</option><option>check</option><option>likely out of scope</option></select></label>
      </div>
      {list.data ? (
        <div className="tbl"><p className="muted">{list.data.total} results{list.data.total > 100 ? ", first 100 shown" : ""}.</p>
          <table><thead><tr><th>Register ID</th><th>System</th><th>Organization</th><th>Status</th><th>Users</th><th>Personal info</th><th>Screening</th><th>Governed here</th></tr></thead>
            <tbody>{list.data.items.map((e: any) => <tr key={e.register_id} onClick={() => api(`/gc-register/${e.register_id}`).then(setSel)} style={{ cursor: "pointer" }}>
              <td className="mono">{e.register_id}</td><td>{lang === "fr" && e.name_fr ? e.name_fr : e.name}</td><td>{e.organization.split(" / ")[lang === "fr" ? 1 : 0] ?? e.organization}</td>
              <td>{e.status || "(blank)"}</td><td>{e.primary_users}</td><td>{e.personal_info || "?"}</td><td><span className="tag">{e.screening}</span></td>
              <td>{e.linked_system && e.linked_system !== "(other department)" ? <a href="#" onClick={(ev) => { ev.preventDefault(); ev.stopPropagation(); go("system", e.linked_system); }}>{e.linked_system}</a> : e.linked_system}</td></tr>)}</tbody></table></div>
      ) : <Loading error={list.error} />}
      {sel && <div className="card"><b>{sel.register_id}: {sel.name}</b>
        <dl>{Object.entries(sel.row).filter(([k, v]) => v && k.endsWith(lang === "fr" ? "_fr" : "_en")).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{String(v)}</dd></div>)}</dl></div>}
    </>
  );
}

export function AiModel() {
  const { lang, me } = useApp();
  const [check, setCheck] = useState(false);
  const d = useApi<any>(`/llm?check=${check}`, [check]);
  const act = useAction();
  const admin = me.permissions.includes("settings.manage");
  const inUse = d.data?.models?.find((m: any) => m.selected);
  return (
    <>
      <PageHead title={t("aimodel", lang)} desc={t("aimodelDesc", lang)} />
      <p className="muted">The model that drafts requirements and judges evidence. Every finding records the model that produced it. The listed vLLM models run on your own servers; start one with <code>scripts/serve-model.sh &lt;key&gt;</code>. Rows marked <b>Hosted</b> are third-party APIs: the text leaves your network, so they are capped at UNCLASSIFIED and the privacy guard removes personal data first.</p>
      {d.data ? <>
        <p>Mode: <b>{d.data.mode}</b>{d.data.mode === "mock" && " (offline rules; the choice below applies when the server runs with AIGOV_LLM_MODE=remote)"}.
          {d.data.fixed_by_environment && " The server fixes the model with AIGOV_LLM_PRESET, so it cannot be changed here."}</p>
        {inUse?.hosted && (
          <p className="locked">
            In use: {inUse.name}. This is a third-party API, so evidence text leaves your network.
            Assessments are capped at {inUse.max_classification ?? "UNCLASSIFIED"}.
          </p>
        )}
        <div className="tbl"><table><thead><tr><th></th><th>Key</th><th>Model</th><th>Hosting</th><th>GPUs</th><th>Server</th><th>Note</th>{check && <th>Answers</th>}<th></th></tr></thead>
          <tbody>{d.data.models.map((m: any) => <tr key={m.key}>
            <td>{m.selected ? <span className="tag">In use</span> : ""}</td><td className="mono">{m.key}</td>
            <td>{m.name}<div className="mono muted">{m.model}{m.gated ? " · licence gate" : ""}</div></td>
            <td>{m.hosted
              ? <><span className="tag High">Hosted</span>{m.max_classification && <div className="note">max {m.max_classification}</div>}</>
              : <><span className="tag closed">On your network</span>{m.max_classification && <div className="note">max {m.max_classification}</div>}</>}</td>
            <td>{m.gpus ?? ""}</td><td className="mono">{m.base_url}</td><td>{m.note}</td>
            {check && <td>{m.reachable === undefined ? <span className="muted">checking…</span>
              : <><span className={`st ${m.reachable ? "met" : "notmet"}`}>{m.reachable ? "Yes" : "No"}</span>
                {m.reachable_why && <div className="note">{m.reachable_why}</div>}</>}</td>}
            <td>{admin && !m.selected && !d.data.fixed_by_environment &&
              <button onClick={() => act.run(() => post("/llm", { model: m.key }), (r) => `Now using ${r.model}.${r.warning ? " " + r.warning : ""}`).then(() => d.reload?.())}>Use</button>}</td>
          </tr>)}</tbody></table></div>
        <div className="row">
          <button onClick={() => setCheck(true)} disabled={check && !d.data.models.some((m: any) => m.reachable !== undefined)}>
            {check ? "Check again" : "Check which servers answer"}
          </button>
          {check && <span className="note">A hosted API counts as answering when its key is set; it is not called, so this costs nothing.</span>}
          <Msg msg={act.msg} />
        </div>
        {!admin && <p className="locked">Only the platform admin can change the model.</p>}
      </> : <Loading error={d.error} />}
    </>
  );
}
