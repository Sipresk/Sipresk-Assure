import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api } from "./api";
import { Lang, t } from "./i18n";

export const Ctx = createContext<{ lang: Lang; me: any; go: (v: string, arg?: string) => void; tick: number; refresh: () => void }>(null as any);
export const useApp = () => useContext(Ctx);

export function useApi<T = any>(path: string | null, deps: unknown[] = []) {
  const { tick } = useApp();
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const load = useCallback(() => {
    if (!path) return;
    api<T>(path).then((d) => { setData(d); setError(null); }).catch((e) => setError(e.message));
  }, [path]);
  useEffect(load, [load, tick, ...deps]);
  return { data, error, reload: load };
}

export function Pill({ s }: { s: string }) {
  const { lang } = useApp();
  return <span className={`st ${s}`}>{t(s, lang)}</span>;
}

export function PageHead({ title, desc, crumb, children }:
  { title: string; desc?: string; crumb?: { label: string; onClick: () => void }; children?: any }) {
  return (
    <div className="phead">
      {crumb && (
        <div className="crumb">
          <a href="#" onClick={(e) => { e.preventDefault(); crumb.onClick(); }}>&larr; {crumb.label}</a>
        </div>
      )}
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start", gap: 16 }}>
        <div style={{ minWidth: 0 }}>
          <h1>{title}</h1>
          {desc && <p>{desc}</p>}
        </div>
        {children && <div className="row">{children}</div>}
      </div>
    </div>
  );
}

export function Empty({ children }: { children: any }) {
  return <div className="empty">{children}</div>;
}

export function Loading({ error }: { error?: string | null }) {
  const lang = useContext(Ctx)?.lang ?? "en";
  return error ? <p className="err">{error}</p> : <p className="muted">{t("loading", lang)}</p>;
}

export function Bar({ counts }: { counts: Record<string, number> }) {
  const order = ["met", "partial", "unable", "notmet", "na"];
  const n = order.reduce((a, k) => a + (counts[k] ?? 0), 0) || 1;
  return (
    <div className="bar" title={order.map((k) => `${k}: ${counts[k] ?? 0}`).join(", ")}>
      {order.map((k) => <i key={k} className={`b-${k}`} style={{ width: `${((counts[k] ?? 0) / n) * 100}%` }} />)}
    </div>
  );
}

export function useAction() {
  const { refresh } = useApp();
  const [msg, setMsg] = useState<string | null>(null);
  const run = async (fn: () => Promise<any>, ok?: (r: any) => string) => {
    try { const r = await fn(); setMsg(ok ? ok(r) : "Done."); refresh(); return r; } catch (e: any) { setMsg(e.message); }
  };
  return { msg, run, setMsg };
}

export const Msg = ({ msg }: { msg: string | null }) => (msg ? <p className="note" role="status">{msg}</p> : null);
