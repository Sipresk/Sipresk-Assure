import { useEffect, useState } from "react";
import { api, currentUser, setCurrentUser } from "./api";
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
const DEMO_USERS = [["owner", "System owner"], ["reviewer", "Compliance reviewer"], ["admin", "Framework admin"],
  ["approver", "Approver"], ["auditor", "Auditor"], ["platform", "Platform admin"],
  ["goc-reviewer", "Reviewer, real GC records"], ["goc-auditor", "Auditor, real GC records"], ["goc-admin", "Admin, real GC records"]];

function readHash(): [string, string | undefined] {
  const [v, arg] = location.hash.slice(1).split("-SEP-");
  return [v || "dashboard", arg];
}

export default function App() {
  const [[view, arg], setRoute] = useState(readHash());
  const [lang, setLang] = useState<Lang>("en");
  const [me, setMe] = useState<any>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  const [user, setUser] = useState(currentUser());

  useEffect(() => { api("/me").then((m) => { setMe(m); setLang(m.language === "fr" ? "fr" : "en"); setErr(null); }).catch((e) => setErr(e.message)); }, [user]);
  useEffect(() => { const h = () => setRoute(readHash()); addEventListener("hashchange", h); return () => removeEventListener("hashchange", h); }, []);
  useEffect(() => { document.documentElement.lang = lang; }, [lang]);

  const go = (v: string, a?: string) => { location.hash = a ? `${v}-SEP-${a}` : v; };
  const refresh = () => setTick((x) => x + 1);
  if (!me) return <div className="boot"><Loading error={err && `Cannot reach the API: ${err}`} /></div>;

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

  return (
    <Ctx.Provider value={{ lang, me, go, tick, refresh }}>
      <div className="app">
        <aside>
          <div className="brand">Sipresk Assure</div>
          <div className="sub">{lang === "fr" ? me.tenant.name_fr : me.tenant.name_en}</div>
          <nav aria-label="Main">
            {NAV.map(([g, items]) => (
              <div key={g}>
                <div className="grp">{t(g, lang)}</div>
                {items.map((k) => <a key={k} href={`#${k}`} className={view === k || (k === "systems" && view === "system") ? "on" : ""}>{t(k, lang)}</a>)}
              </div>
            ))}
          </nav>
        </aside>
        <div className="main">
          <header className="top">
            <label htmlFor="user">{t("signedInAs", lang)}{" "}
              <select id="user" value={user} onChange={(e) => { setCurrentUser(e.target.value); setUser(e.target.value); refresh(); }}>
                {DEMO_USERS.map(([u, r]) => <option key={u} value={u}>{u} ({r})</option>)}
              </select>
            </label>
            <span className="muted">{me.name} · {me.role_name}</span>
            <button onClick={() => setLang(lang === "en" ? "fr" : "en")} aria-label="Switch language">{lang === "en" ? "Français" : "English"}</button>
            <button onClick={refresh}>Refresh</button>
          </header>
          <main className="view">{page}</main>
        </div>
      </div>
    </Ctx.Provider>
  );
}
