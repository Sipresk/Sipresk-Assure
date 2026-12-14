import { useState } from "react";
import { post } from "../api";
import { t } from "../i18n";
import { Bar, Empty, Loading, Msg, PageHead, Pill, useAction, useApi, useApp } from "../ui";

export function Dashboard() {
  const { lang, go } = useApp();
  const { data, error } = useApi("/dashboard");
  if (!data) return <Loading error={error} />;
  return (
    <>
      <PageHead title={t("dashboard", lang)} desc={t("dashboardDesc", lang)} />
      <div className="tiles">
        <div className="tile"><b>{data.systems.length}</b><span>{t("systemsCount", lang)}</span></div>
        <div className="tile"><b>{data.score}%</b><span>{t("score", lang)}</span></div>
        <div className="tile"><b>{data.not_met}</b><span>{t("notMetCount", lang)}</span></div>
        <div className="tile"><b>{data.review_queue}</b><span>{t("toReview", lang)}</span></div>
        <div className="tile"><b>{data.open_tickets}</b><span>{t("openTickets", lang)}</span></div>
      </div>
      <SystemsTable rows={data.systems} onOpen={(k) => go("system", k)} />
      <h2>{t("alerts", lang)}</h2>
      {data.alerts.length ? (
        <ul className="list">{data.alerts.map((a: any, i: number) => <li key={i}><span className={`tag ${a.severity}`}>{a.severity}</span> {lang === "fr" ? a.fr : a.en}</li>)}</ul>
      ) : <Empty>No alerts at the moment.</Empty>}
    </>
  );
}

function SystemsTable({ rows, onOpen }: { rows: any[]; onOpen: (k: string) => void }) {
  return (
    <div className="tbl"><table>
      <thead><tr><th>ID</th><th>System</th><th>AIA level</th><th>Status</th><th>Score</th><th>Results</th><th>Flags</th></tr></thead>
      <tbody>{rows.map((s) => (
        <tr key={s.key} className="click" onClick={() => onOpen(s.key)} tabIndex={0} onKeyDown={(e) => e.key === "Enter" && onOpen(s.key)}>
          <td className="mono">{s.key}</td><td>{s.name}<div className="note">{s.owner}</div></td><td>{s.impact_level}</td><td>{s.status}</td>
          <td>{s.score}%</td><td><Bar counts={s.counts} /></td><td>{s.needs_reassessment && <span className="tag flag">Reassessment required</span>}</td>
        </tr>))}</tbody>
    </table></div>
  );
}

export function Systems() {
  const { lang, go, me } = useApp();
  const { data, error } = useApi<any[]>("/systems");
  const act = useAction();
  const [form, setForm] = useState({ name: "Document intake triage", owner: "Program team", intent: "Route documents to the right team",
    client: "External (public)", status: "Design", funding: "Pending", genai: false,
    aia: '{\n  "aia_id": "AIA-2026-022",\n  "impact_level": 2\n}' });
  if (!data) return <Loading error={error} />;
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    let aia: any;
    try { aia = JSON.parse(form.aia); } catch { act.setMsg("The AIA JSON could not be read. Check brackets and quotes."); return; }
    act.run(() => post("/systems", { ...form, aia }), (r) => `${r.system} registered. Connector key (shown once): ${r.connector_key}`);
  };
  return (
    <>
      <PageHead title={t("systems", lang)} desc={t("systemsDesc", lang)} />
      <SystemsTable rows={data} onOpen={(k) => go("system", k)} />
      <h2>Register a new AI system</h2>
      {me.permissions.includes("system.register") ? (
        <form className="card form" onSubmit={submit}>
          {(["name", "owner", "intent", "client", "status", "funding"] as const).map((f) => (
            <label key={f} htmlFor={`f-${f}`}>{f}<input id={`f-${f}`} value={(form as any)[f]} onChange={(e) => setForm({ ...form, [f]: e.target.value })} /></label>
          ))}
          <label htmlFor="f-genai" className="inline"><input id="f-genai" type="checkbox" checked={form.genai} onChange={(e) => setForm({ ...form, genai: e.target.checked })} /> Generative AI</label>
          <label htmlFor="f-aia">AIA results (JSON exported from the AIA tool)<textarea id="f-aia" rows={5} value={form.aia} onChange={(e) => setForm({ ...form, aia: e.target.value })} /></label>
          <button className="primary" type="submit">Register and assess</button>
          <Msg msg={act.msg} />
        </form>
      ) : <p className="locked">Your role cannot register systems.</p>}
    </>
  );
}

export function SystemDetail({ id }: { id: string }) {
  const { me, go } = useApp();
  const { data, error } = useApi(`/systems/${id}`, [id]);
  const act = useAction();
  const [ev, setEv] = useState({ control: "CTL-NOTICE", title: "French notice on application form", ref: `records://${id.toLowerCase()}/notice-fr`,
    en: false, fr: true, excerpt: "Avis : a notice that an automated system helps with the decision is shown in French." });
  if (!data) return <Loading error={error} />;
  const docControls = data.findings.filter((f: any) => f.state !== "na").map((f: any) => f.control);
  return (
    <>
      <PageHead title={`${data.key} · ${data.name}`} desc={data.intent}
        crumb={{ label: "All systems", onClick: () => go("systems") }} />
      <div className="cols">
        <div className="card"><table><tbody>
          {[["Owner", data.owner], ["Group", data.group], ["Status", data.status], ["Funding", data.funding], ["Client", data.client],
            ["Vendor", data.vendor], ["AIA", `${data.aia_id} · level ${data.impact_level}`], ["AIA published", data.aia_published ? "Yes" : "No"],
            ["Score", `${data.score}%`]].map(([k, v]) => <tr key={k}><th>{k}</th><td>{v}</td></tr>)}
        </tbody></table></div>
        <div className="card"><Bar counts={data.counts} />
          {data.needs_reassessment && <p><span className="tag flag">Reassessment required</span></p>}
          <button disabled={!me.permissions.includes("reassess.run")} onClick={() => act.run(() => post(`/systems/${id}/reassess`), (r) => `${r.changes.length} results changed`)}>Reassess now</button>
          <Msg msg={act.msg} />
        </div>
      </div>
      <h2>Findings</h2>
      <FindingTable rows={data.findings} />
      <h2>Evidence</h2>
      <div className="tbl"><table>
        <thead><tr><th>ID</th><th>Control</th><th>Title</th><th>Languages</th><th>Provided by</th><th>SHA-256</th></tr></thead>
        <tbody>{data.evidence.map((e: any) => (
          <tr key={e.key}><td className="mono">{e.key}</td><td className="mono">{e.control}</td><td>{e.title}{!e.authorized && <span className="tag flag">not authorized</span>}</td>
            <td>{e.languages.join(", ").toUpperCase()}</td><td>{e.provided_by}<div className="note">{e.role}</div></td><td className="mono">{e.sha256.slice(0, 12)}</td></tr>))}</tbody>
      </table></div>
      <h2>Add evidence</h2>
      {me.permissions.includes("evidence.submit") ? (
        <form className="card form" onSubmit={(e) => { e.preventDefault();
          act.run(() => post(`/systems/${id}/evidence`, { control: ev.control, title: ev.title, ref: ev.ref, excerpt: ev.excerpt,
            languages: [ev.en && "en", ev.fr && "fr"].filter(Boolean) }), (r) => `${r.evidence} stored (hash ${r.sha256.slice(0, 12)}). ${r.changes.map((c: any) => `${c.control}: ${c.from} to ${c.to}`).join("; ") || "No result changed."}`); }}>
          <label htmlFor="e-ctl">Control<select id="e-ctl" value={ev.control} onChange={(e) => setEv({ ...ev, control: e.target.value })}>{docControls.map((c: string) => <option key={c}>{c}</option>)}</select></label>
          <label htmlFor="e-title">Title<input id="e-title" value={ev.title} onChange={(e) => setEv({ ...ev, title: e.target.value })} /></label>
          <label htmlFor="e-ref">Reference in the records system<input id="e-ref" value={ev.ref} onChange={(e) => setEv({ ...ev, ref: e.target.value })} /></label>
          <label htmlFor="e-ex">Text the judge may read (personal data is replaced before any LLM call)<textarea id="e-ex" rows={3} value={ev.excerpt} onChange={(e) => setEv({ ...ev, excerpt: e.target.value })} /></label>
          <div className="row"><label className="inline"><input type="checkbox" checked={ev.en} onChange={(e) => setEv({ ...ev, en: e.target.checked })} /> English</label>
            <label className="inline"><input type="checkbox" checked={ev.fr} onChange={(e) => setEv({ ...ev, fr: e.target.checked })} /> French</label></div>
          <button className="primary" type="submit">Submit evidence</button>
          <Msg msg={act.msg} />
        </form>
      ) : <p className="locked">Only the system owner can submit evidence.</p>}
      <h2>Metrics</h2>
      <div className="cols"><Chart s={data.metrics.perf} thr={data.metrics.thresholds.perf} /><Chart s={data.metrics.fair} thr={data.metrics.thresholds.fair} /></div>
    </>
  );
}

export function Chart({ s, thr }: { s: any[]; thr: number | null }) {
  if (!s.length) return <Empty>No metric data yet.</Empty>;
  const W = 520, H = 170, p = { l: 34, r: 10, t: 10, b: 24 }, lo = 0.5, hi = 1.0;
  const x = (i: number) => p.l + (i * (W - p.l - p.r)) / Math.max(1, s.length - 1);
  const y = (v: number) => p.t + ((hi - Math.max(lo, v)) / (hi - lo)) * (H - p.t - p.b);
  const last = s[s.length - 1];
  return (
    <div className="card"><b>{last.name}</b> <span className="muted">threshold {thr == null ? "not set" : thr.toFixed(2)} · now {last.value.toFixed(2)}</span> {thr == null ? <Pill s="unable" /> : last.value < thr ? <Pill s="notmet" /> : <Pill s="met" />}
      <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label={`${last.name} over time`}>
        {[0.5, 0.6, 0.7, 0.8, 0.9, 1.0].map((v) => <g key={v}><line x1={p.l} x2={W - p.r} y1={y(v)} y2={y(v)} style={{ stroke: "var(--line)" }} /><text x={2} y={y(v) + 4}>{v.toFixed(1)}</text></g>)}
        {s.map((m, i) => <text key={i} x={x(i) - 10} y={H - 6}>{m.period}</text>)}
        {thr != null && <line x1={p.l} x2={W - p.r} y1={y(thr)} y2={y(thr)} style={{ stroke: "var(--bad)" }} strokeDasharray="4 3" />}
        <polyline points={s.map((m, i) => `${x(i)},${y(m.value)}`).join(" ")} style={{ fill: "none", stroke: "var(--accent)" }} strokeWidth={2} />
        {s.map((m, i) => <circle key={i} cx={x(i)} cy={y(m.value)} r={i === s.length - 1 ? 4.5 : 2.5} style={{ fill: thr != null && m.value < thr ? "var(--bad)" : "var(--accent)" }} />)}
      </svg>
    </div>
  );
}

export function FindingTable({ rows, showSystem }: { rows: any[]; showSystem?: boolean }) {
  const { go } = useApp();
  return (
    <div className="tbl"><table>
      <thead><tr><th>Finding</th>{showSystem && <th>System</th>}<th>Control</th><th>Requirement</th><th>Result</th><th>Confidence</th><th>Explanation</th><th /></tr></thead>
      <tbody>{rows.map((f) => (
        <tr key={f.key}><td className="mono">{f.key}</td>{showSystem && <td className="mono">{f.system}</td>}<td className="mono">{f.control}</td>
          <td className="mono">{f.requirement} v{f.requirement_version}</td><td><Pill s={f.state} />{f.reviewed && f.state !== f.engine_state && <span className="tag">reviewed</span>}</td>
          <td className="mono">{f.confidence.toFixed(2)}</td><td className="wide">{f.explanation}</td>
          <td><button onClick={() => go("trace", f.key)}>Trace</button></td></tr>))}</tbody>
    </table></div>
  );
}

export function Findings() {
  const { lang } = useApp();
  const [state, setState] = useState("");
  const { data, error } = useApi<any[]>(`/findings${state ? `?state=${state}` : ""}`, [state]);
  return (
    <>
      <PageHead title={t("findings", lang)} desc={t("findingsDesc", lang)} />
      <label htmlFor="fstate" className="note">Filter <select id="fstate" value={state} onChange={(e) => setState(e.target.value)}>
        <option value="">All</option>{["met", "partial", "unable", "notmet", "na"].map((s) => <option key={s} value={s}>{t(s, lang)}</option>)}</select></label>
      {data ? <FindingTable rows={data} showSystem /> : <Loading error={error} />}
    </>
  );
}

export function Review() {
  const { lang, me } = useApp();
  const { data, error } = useApi<any[]>("/review/queue");
  const act = useAction();
  const [choice, setChoice] = useState<Record<string, { s: string; n: string }>>({});
  if (!data) return <Loading error={error} />;
  const canReview = me.permissions.includes("finding.review");
  const canExc = me.permissions.includes("exception.grant");
  return (
    <>
      <PageHead title={t("review", lang)}
        desc="Findings arrive here when confidence is below 0.60 or the result is not met, partially met or unable to determine." />
      {!canReview && <p className="locked">Your role cannot review findings.</p>}
      <Msg msg={act.msg} />
      {data.length === 0 && <Empty>The review queue is empty. Nothing is waiting on you.</Empty>}
      {data.map((f) => {
        const c = choice[f.key] ?? { s: f.state, n: "" };
        return (
          <div className="card" key={f.key}>
            <div className="row"><span className="mono">{f.key}</span><Pill s={f.state} /><span className="tag">confidence {f.confidence.toFixed(2)}</span>
              {f.confidence < 0.6 && <span className="tag flag">low confidence</span>}</div>
            <p><b>{f.system}</b> · <span className="mono">{f.control}</span> ({f.requirement} v{f.requirement_version})</p>
            <p>{f.explanation}</p>
            <div className="row">
              <label htmlFor={`s-${f.key}`} className="note">Result</label>
              <select id={`s-${f.key}`} disabled={!canReview} value={c.s} onChange={(e) => setChoice({ ...choice, [f.key]: { ...c, s: e.target.value } })}>
                {["met", "partial", "notmet", "na", "unable"].map((s) => <option key={s} value={s}>{t(s, lang)}</option>)}</select>
              <input aria-label="Annotation" placeholder="Annotation" disabled={!canReview} value={c.n} onChange={(e) => setChoice({ ...choice, [f.key]: { ...c, n: e.target.value } })} />
              <button className="primary" disabled={!canReview} onClick={() => act.run(() => post(`/findings/${f.key}/decision`, { to_state: c.s, note: c.n }), () => `${f.key} saved.`)}>Save decision</button>
              {f.state === "notmet" && <button disabled={!canExc} onClick={() => act.run(() => post(`/findings/${f.key}/exception`, { days: 14, condition: "All outputs reviewed by an officer" }), (r) => `Exception ${r.exception} granted.`)}>Grant 14-day exception</button>}
            </div>
          </div>
        );
      })}
    </>
  );
}
