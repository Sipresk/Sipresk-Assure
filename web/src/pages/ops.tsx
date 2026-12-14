import { useState } from "react";
import { post } from "../api";
import { t } from "../i18n";
import { Empty, Loading, Msg, PageHead, Pill, useAction, useApi, useApp } from "../ui";
import { Chart } from "./core";

export function Intake() {
  const { lang, me, go } = useApp();
  const reqs = useApi<any[]>("/requirements");
  const srcs = useApi<any[]>("/intake/sources");
  const offi = useApi<any[]>("/intake/official");
  const act = useAction();
  const [text, setText] = useState("");
  const [ver, setVer] = useState("2025");
  const [src, setSrc] = useState("2025");
  const admin = me.permissions.includes("framework.manage");
  const pending = srcs.data?.filter((s) => s.status === "received") ?? [];
  return (
    <>
      <PageHead title={t("intake", lang)} desc={t("intakeDesc", lang)} />
      <h2>Receive a new policy version</h2>
      {admin ? (
        <form className="card form" onSubmit={(e) => { e.preventDefault(); act.run(() => post("/intake/sources", src ? { framework: "DADM", version: src, official: src } : { framework: "DADM", version: ver, text }), (r) => r.note ?? `${r.changes.length} clause changes, ${r.drafts.length} drafts.`); }}>
          <label htmlFor="src">Source<select id="src" value={src} onChange={(e) => setSrc(e.target.value)}>
            {(offi.data ?? []).map((v) => <option key={v.version} value={v.version}>Official DADM {v.version}: {v.label}</option>)}
            <option value="">Paste text</option></select></label>
          {src === "" && <>
            <label htmlFor="ver">Version label<input id="ver" value={ver} onChange={(e) => setVer(e.target.value)} /></label>
            <label htmlFor="txt">Policy text (one numbered clause per line, for example "6.2.1. Notice. ...")<textarea id="txt" rows={10} value={text} onChange={(e) => setText(e.target.value)} /></label>
          </>}
          <p className="muted">The platform starts with the official 2019 text. Loading the official 2025 text replays the real June 24, 2025 amendment.</p>
          <button className="primary" type="submit">Compare and draft</button>
          <Msg msg={act.msg} />
        </form>
      ) : <p className="locked">Only a framework admin can load policy versions.</p>}
      {pending.map((s) => (
        <div className="card" key={s.id}>
          <b>{s.framework} {s.version}: drafts waiting for approval</b>
          <div className="tbl"><table><thead><tr><th>Requirement</th><th>Clause</th><th>Change</th><th>Applies from</th><th>Criteria</th><th>Draft confidence</th><th>Rationale</th></tr></thead>
            <tbody>{s.drafts.map((d: any) => <tr key={d.id}><td><span className="mono">{d.key} v{d.version}</span><div>{d.title}</div></td><td className="mono">{d.clause}</td><td><span className="tag">{d.change}</span></td>
              <td>Level {d.min_level}{d.genai_only ? ", generative only" : ""}</td><td className="mono">{JSON.stringify(d.criteria)}</td>
              <td className="mono">{d.confidence?.toFixed(2)}</td><td className="wide">{d.rationale}</td></tr>)}</tbody></table></div>
          <button className="primary" disabled={!admin} onClick={() => act.run(() => post(`/intake/sources/${s.id}/approve`, {}), (r) => { setTimeout(() => go("impact"), 600); return `Approved ${r.approved.length}. Impact: ${r.impact?.systems.length ?? 0} systems flagged.`; })}>Approve all and run impact analysis</button>
        </div>))}
      <h2>Requirements</h2>
      {reqs.data ? (
        <div className="tbl"><table><thead><tr><th>Requirement</th><th>Framework</th><th>Clause</th><th>Version</th><th>Status</th><th>Applies from</th><th>Controls</th><th>Criteria</th></tr></thead>
          <tbody>{reqs.data.map((r) => <tr key={`${r.key}${r.version}`} className={r.status === "retired" ? "faded" : ""}>
            <td><span className="mono">{r.key}</span><div>{lang === "fr" && r.title_fr ? r.title_fr : r.title_en}</div></td><td>{r.framework}</td><td className="mono">{r.clause}</td><td className="mono">v{r.version}</td>
            <td>{r.status === "active" ? <span className="st met">Active</span> : <span className="st na">Retired</span>}</td>
            <td>Level {r.min_level}{r.genai_only ? ", generative only" : ""}</td><td className="mono">{r.controls.join(", ")}</td><td className="mono">{JSON.stringify(r.criteria)}</td></tr>)}</tbody></table></div>
      ) : <Loading error={reqs.error} />}
    </>
  );
}

export function Impact() {
  const { lang, me } = useApp();
  const { data, error } = useApi<any[]>("/impact");
  const act = useAction();
  if (!data) return <Loading error={error} />;
  return (
    <>
      <PageHead title={t("impact", lang)} desc={t("impactDesc", lang)} />
      {data.length === 0 && <Empty>No impact runs yet. Approve a new policy version in Frameworks and intake.</Empty>}
      {data.map((r) => (
        <div className="card" key={r.id}>
          <b>Run {r.id}: {r.trigger}</b>
          <div className="tiles">
            <div className="tile"><b>{r.report.changed_requirements.length}</b><span>Changed requirements</span></div>
            <div className="tile"><b>{r.report.controls.length}</b><span>Affected controls</span></div>
            <div className="tile"><b>{r.report.systems.length}</b><span>Affected systems</span></div>
            <div className="tile"><b>{r.report.evidence_items}</b><span>Evidence to re-check</span></div>
          </div>
          <details><summary>Graph walk ({r.report.paths.length} paths)</summary>
            <pre>{r.report.paths.map((p: any) => `${p.requirement} v${p.from_version ?? "-"}→v${p.to_version ?? "-"} -> ${p.control} -> ${p.system} (${p.status}, ${p.evidence} evidence)`).join("\n")}</pre></details>
          {!r.reassessed ? (
            <button className="primary" disabled={!me.permissions.includes("reassess.run")} onClick={() => act.run(() => post(`/impact/${r.id}/reassess`), (x) => `${x.changes.length} results changed.`)}>Run reassessment</button>
          ) : (
            <div className="tbl"><table><thead><tr><th>System</th><th>Control</th><th>Before</th><th>After</th></tr></thead>
              <tbody>{r.result.changes.map((c: any, i: number) => <tr key={i}><td className="mono">{c.system}</td><td className="mono">{c.control}</td>
                <td>{c.from === "none" ? <span className="tag">new</span> : <Pill s={c.from} />}</td><td>{c.to === "retired" ? <span className="tag">retired</span> : <Pill s={c.to} />}</td></tr>)}</tbody></table></div>
          )}
        </div>))}
      <Msg msg={act.msg} />
    </>
  );
}

export function Monitoring() {
  const { lang } = useApp();
  const systems = useApi<any[]>("/systems");
  const [sys, setSys] = useState("SYS-C");
  const m = useApi(`/systems/${sys}/metrics`, [sys]);
  return (
    <>
      <PageHead title={t("monitoring", lang)} desc={t("monitoringDesc", lang)} />
      <p className="muted">Metric feeds arrive from each system's connector. Run <code>test-systems/run_pilot.py</code> to push weeks 7 to 10.</p>
      <label htmlFor="msys" className="note">System <select id="msys" value={sys} onChange={(e) => setSys(e.target.value)}>
        {systems.data?.map((s) => <option key={s.key} value={s.key}>{s.key} {s.name}</option>)}</select></label>
      {m.data ? <div className="cols"><Chart s={m.data.perf} thr={m.data.thresholds.perf} /><Chart s={m.data.fair} thr={m.data.thresholds.fair} /></div> : <Loading error={m.error} />}
      <Parameters />
    </>
  );
}

export function Tickets() {
  const { lang, me } = useApp();
  const tk = useApi<any[]>("/tickets");
  const al = useApi<any[]>("/alerts");
  const act = useAction();
  return (
    <>
      <PageHead title={t("tickets", lang)} desc={t("ticketsDesc", lang)} />
      <p className="muted">Lifecycle: opened when a result gets worse; closed automatically when the control passes; re-opened if marked resolved while still failing; on hold during an exception.</p>
      <Msg msg={act.msg} />
      {tk.data ? (
        <div className="tbl"><table><thead><tr><th>Ticket</th><th>System</th><th>Title</th><th>Severity</th><th>Due</th><th>Status</th><th>Re-opened</th><th /></tr></thead>
          <tbody>{tk.data.map((x) => <tr key={x.key}><td className="mono">{x.key}</td><td className="mono">{x.system}</td><td>{x.title}</td><td>{x.severity}</td>
            <td>{x.due.slice(0, 10)}</td><td><span className={`tag ${x.status}`}>{x.status.replace("_", " ")}</span></td><td>{x.reopen_count}</td>
            <td>{["open", "on_hold"].includes(x.status) && <button disabled={!me.permissions.includes("ticket.resolve")} onClick={() => act.run(() => post(`/tickets/${x.key}/resolve`), (r) => `${r.ticket}: ${r.status} (control is ${r.finding_state})`)}>Mark resolved</button>}</td></tr>)}</tbody></table></div>
      ) : <Loading error={tk.error} />}
      <h2>Alerts</h2>
      {al.data && <ul className="list">{al.data.map((a, i) => <li key={i}><span className={`tag ${a.severity}`}>{a.severity}</span> {lang === "fr" ? a.fr : a.en} <span className="note">{a.channel}{a.delivered ? " · delivered" : ""}</span></li>)}</ul>}
    </>
  );
}

function Parameters() {
  const { me } = useApp();
  const ps = useApi<any>("/parameters?include_retired=true");
  const act = useAction();
  const [value, setValue] = useState("0.80");
  const [source, setSource] = useState("");
  const approver = me.permissions.includes("parameter.set");
  return (
    <>
      <h2>Operating parameters</h2>
      <p className="muted">Values the policy leaves to the department. The DADM sets no fairness number, so each department sets one and says where it comes from. Changing a value reassesses the metric controls and is logged.</p>
      {ps.data ? <div className="tbl"><table><thead><tr><th>Parameter</th><th>System</th><th>Value</th><th>Source</th><th>Set by</th><th>Status</th></tr></thead>
        <tbody>{ps.data.items.length === 0 && <tr><td colSpan={6} className="muted">None set. Fairness controls show "Unable to determine" until an approver sets fairness.min_ratio.</td></tr>}
          {ps.data.items.map((p: any) => <tr key={p.id} className={p.status === "retired" ? "faded" : ""}><td className="mono">{p.key}</td><td>{p.system ?? "All"}</td>
            <td className="mono">{p.value}</td><td className="wide">{p.source}</td><td>{p.set_by}</td><td>{p.status}</td></tr>)}</tbody></table></div> : <Loading error={ps.error} />}
      {approver ? <form className="card form" onSubmit={(e) => { e.preventDefault(); act.run(() => post("/parameters", { key: "fairness.min_ratio", value: Number(value), source }), (r) => `Set to ${r.parameter.value}. ${r.changes.length} results changed.`); }}>
        <label htmlFor="pv">fairness.min_ratio<input id="pv" type="number" step="0.01" min="0" max="1" value={value} onChange={(e) => setValue(e.target.value)} /></label>
        <label htmlFor="ps">Source (policy, standard or decision record)<input id="ps" value={source} onChange={(e) => setSource(e.target.value)} /></label>
        <button className="primary" type="submit">Set value</button><Msg msg={act.msg} />
      </form> : <p className="locked">Only an approver can set operating parameters.</p>}
    </>
  );
}
