import { useEffect, useState } from "react";
import { api, currentUser, demoPassword, post, READONLY_USER, setCurrentUser, setDemoPassword } from "./api";
import { Lang, t } from "./i18n";
import { Ctx, Loading } from "./ui";
import { Dashboard, Findings, Review, SystemDetail, Systems } from "./pages/core";
import { Impact, Intake, Monitoring, Tickets } from "./pages/ops";
import { AiModel, Audit, GcRegister, Graph, Privacy, Register, Trace } from "./pages/assurance";

const NAV: [string, string[]][] = [
  ["overview", ["dashboard"]],
  ["governance", ["systems", "intake", "graph", "findings", "review"]],
  ["operations", ["monitoring", "impact", "tickets"]],
  ["assurance", ["audit", "trace", "register", "gcregister", "privacy", "aimodel"]],
];
const DEMO_USERS = [["auditor", "Auditor — read only"], ["owner", "System owner"], ["reviewer", "Compliance reviewer"],
  ["admin", "Framework admin"], ["approver", "Approver"], ["platform", "Platform admin"],
  ["goc-reviewer", "Reviewer, real GC records"], ["goc-auditor", "Auditor, real GC records"], ["goc-admin", "Admin, real GC records"]];
// Roles that only read. Everything else needs the demo password.
const READONLY_USERS = new Set([READONLY_USER, "goc-auditor"]);

function readHash(): [string, string | undefined] {
  const [v, arg] = location.hash.slice(1).split("-SEP-");
  return [v || "dashboard", arg];
}

// Bump when a brand file changes: the query makes it a new URL at any CDN.
const BRAND_V = "2";
const brand = (f: string) => `/brand/${f}?v=${BRAND_V}`;

function initials(name: string) {
  const parts = String(name || "").trim().split(/[\s@._-]+/).filter(Boolean);
  if (!parts.length) return "?";
  return (parts[0][0] + (parts[1]?.[0] ?? "")).toUpperCase();
}

export default function App() {
  const [[view, arg], setRoute] = useState(readHash());
  const [lang, setLang] = useState<Lang>("en");
  const [me, setMe] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [user, setUser] = useState(currentUser());
  const [gate, setGate] = useState<{ want: string } | null>(null);
  const [pw, setPw] = useState("");
  const [pwErr, setPwErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [contact, setContact] = useState("info@sipresk.ca");
  const [gateOn, setGateOn] = useState(false);

  useEffect(() => {
    api("/me")
      .then((m) => { setMe(m); setLang(m.language === "fr" ? "fr" : "en"); setErr(null); })
      .catch((e) => {
        // The browser may remember a write role from an earlier visit, or the password may have
        // changed. Never strand the visitor: fall back to the read-only role and carry on.
        if (e?.status === 401 && currentUser() !== READONLY_USER) {
          setDemoPassword("");
          setCurrentUser(READONLY_USER);
          setUser(READONLY_USER);
          setErr(null);
          return;
        }
        setErr(e.message);
      });
  }, [user]);
  useEffect(() => { api("/health").then((h: any) => { setGateOn(!!h.demo_gate); if (h.demo_contact) setContact(h.demo_contact); }).catch(() => {}); }, []);

  useEffect(() => { const h = () => setRoute(readHash()); addEventListener("hashchange", h); return () => removeEventListener("hashchange", h); }, []);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);
  useEffect(() => { document.title = `${t(view === "system" ? "systems" : view, lang)} · Sipresk Assure`; }, [view, lang]);

  const go = (v: string, a?: string) => { location.hash = a ? `${v}-SEP-${a}` : v; };
  const refresh = () => setTick((x) => x + 1);

  // Switching role: read-only roles are open; the rest need the password once per tab.
  const chooseUser = (u: string) => {
    if (u === user) return;
    if (!gateOn || READONLY_USERS.has(u) || demoPassword()) { setCurrentUser(u); setUser(u); refresh(); return; }
    setPw(""); setPwErr(null); setGate({ want: u });
  };
  const cancelGate = () => {
    setGate(null); setPwErr(null); setPw("");
    if (user !== READONLY_USER) { setCurrentUser(READONLY_USER); setUser(READONLY_USER); refresh(); }
  };
  const submitGate = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!gate) return;
    setBusy(true); setPwErr(null);
    try {
      setDemoPassword(pw);
      await post("/demo-unlock", { password: pw });
      setCurrentUser(gate.want); setUser(gate.want); setGate(null); setPw(""); refresh();
    } catch (ex: any) {
      setDemoPassword("");
      setPwErr(ex.message || "That password is not right.");
    } finally { setBusy(false); }
  };

  if (!me) {
    return (
      <div className="boot">
        <div className="inner">
          <picture>
            <source srcSet={brand("wordmark-dark.png")} media="(prefers-color-scheme: dark)" />
            <img src={brand("wordmark-light.png")} alt="Sipresk" className="boot-mark" />
          </picture>
          <Loading error={err && `Cannot reach the API: ${err}`} />
        </div>
      </div>
    );
  }

  const page = (() => {
    switch (view) {
      case "systems": return <Systems />;
      case "system": return <SystemDetail id={arg!} />;
      case "intake": return <Intake />;
      case "graph": return <Graph />;
      case "findings": return <Findings />;
      case "review": return <Review />;
      case "monitoring": return <Monitoring />;
      case "impact": return <Impact />;
      case "tickets": return <Tickets />;
      case "audit": return <Audit />;
      case "trace": return <Trace id={arg} />;
      case "register": return <Register />;
      case "gcregister": return <GcRegister />;
      case "aimodel": return <AiModel />;
      case "privacy": return <Privacy />;
      default: return <Dashboard />;
    }
  })();

  const tenant = lang === "fr" ? me.tenant.name_fr : me.tenant.name_en;

  return (
    <Ctx.Provider value={{ lang, me, go, tick, refresh }}>
      <div className="app">
        <aside>
          <div className="brandbox">
            <img src={brand("wordmark-dark.png")} alt="Sipresk" width={136} />
            <div className="product">Assure</div>
            <div className="tenant">{tenant}</div>
          </div>
          <nav aria-label="Main">
            {NAV.map(([g, items]) => (
              <div key={g}>
                <div className="grp">{t(g, lang)}</div>
                {items.map((k) => {
                  const on = view === k || (k === "systems" && view === "system");
                  return <a key={k} href={`#${k}`} className={on ? "on" : ""} aria-current={on ? "page" : undefined}>{t(k, lang)}</a>;
                })}
              </div>
            ))}
          </nav>
        </aside>
        <div className="main">
          <header className="top">
            <label htmlFor="user">{t("signedInAs", lang)}
              <select id="user" value={user} onChange={(e) => chooseUser(e.target.value)}>
                {DEMO_USERS.map(([u, r]) => <option key={u} value={u}>{u} ({r}){gateOn && !READONLY_USERS.has(u) ? " \u2014 password" : ""}</option>)}
              </select>
            </label>
            <div className="who">
              <span className="avatar" aria-hidden="true">{initials(me.name)}</span>
              <span>
                <span className="nm">{me.name}</span>
                <span className="rl">{me.role_name}</span>
              </span>
            </div>
            {gateOn && READONLY_USERS.has(user) && <span className="ro" title={`Write access: contact ${contact}`}>Read only</span>}
            <span className="spacer" />
            <button onClick={() => setLang(lang === "en" ? "fr" : "en")} aria-label="Switch language">{lang === "en" ? "Français" : "English"}</button>
            <button onClick={refresh}>{t("refresh", lang)}</button>
          </header>
          <main className="view">{page}</main>
        </div>
      </div>

      {gate && (
        <div className="modal-wrap" role="dialog" aria-modal="true" aria-labelledby="gate-title"
          onKeyDown={(e) => { if (e.key === "Escape") cancelGate(); }}
          onMouseDown={(e) => { if (e.target === e.currentTarget) cancelGate(); }}>
          <form className="modal" onSubmit={submitGate}>
            <h2 id="gate-title">Write access needs a password</h2>
            <p>
              The demo opens as <b>Auditor</b>, which can read everything. To try the roles that
              change data — registering a system, submitting evidence, reviewing findings — ask for
              the demo password at <a href={`mailto:${contact}`}>{contact}</a>. You can keep browsing
              the whole site as Auditor without one.
            </p>
            <label htmlFor="gate-pw">Demo password
              <input id="gate-pw" type="password" autoFocus value={pw} autoComplete="current-password"
                onChange={(e) => { setPw(e.target.value); setPwErr(null); }} />
            </label>
            {pwErr && <p className="err">{pwErr}</p>}
            <div className="row" style={{ justifyContent: "flex-end" }}>
              <button type="button" onClick={cancelGate}>Continue as Auditor</button>
              <button className="primary" type="submit" disabled={busy || !pw}>
                {busy ? "Checking…" : `Continue as ${gate.want}`}
              </button>
            </div>
          </form>
        </div>
      )}
    </Ctx.Provider>
  );
}
