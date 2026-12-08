import { useStore } from "./store";
export class ApiError extends Error { constructor(public status: number, message: string, public requestId?: string) { super(message); } }
const reqId = () => Math.random().toString(36).slice(2, 10);
export async function api<T = any>(path: string, opts: { method?: string; body?: unknown; silent?: boolean } = {}): Promise<T> {
  const { token } = useStore.getState(); const rid = reqId(); const t0 = performance.now();
  let res: Response;
  try {
    res = await fetch("/api" + path, { method: opts.method || (opts.body ? "POST" : "GET"), headers: { "Content-Type": "application/json", "X-Request-ID": rid, ...(token ? { Authorization: "Bearer " + token } : {}) }, body: opts.body ? JSON.stringify(opts.body) : undefined });
  } catch (e) {
    console.error(`[api] ${opts.method || "GET"} ${path} : réseau injoignable`, e); throw new ApiError(0, "Serveur injoignable. Vérifiez que le backend tourne.", rid);
  }
  const ms = Math.round(performance.now() - t0); let data: any = null; try { data = await res.json(); } catch { /* corps vide */ }
  if (!res.ok) {
    const msg = data?.error || data?.detail || `Erreur ${res.status}`; const err = new ApiError(res.status, typeof msg === "string" ? msg : JSON.stringify(msg), data?.request_id || res.headers.get("x-request-id") || rid);
    console.error(`[api] ${opts.method || "GET"} ${path} -> ${res.status} (${ms} ms) req=${err.requestId} : ${err.message}`);
    if (res.status === 401 && token && !path.startsWith("/auth")) { useStore.getState().setAuth(null, null); }
    const gone = res.status === 404 ? /^\/projects\/([0-9a-f]{6,})/.exec(path) : null;   // projet d'une ancienne base : on l'oublie, sans message
    if (gone) { const st = useStore.getState(); if (st.currentProject === gone[1]) st.setCurrent(null); }
    if (!opts.silent && res.status !== 401 && !gone) useStore.getState().toast("error", `${err.message}${err.requestId ? `  (réf. ${err.requestId})` : ""}`);
    throw err;
  }
  if (ms > 2000) console.warn(`[api] ${path} lent : ${ms} ms`);
  return data as T;
}
export const mediaUrl = (assetId: string, dl = false) => `/api/assets/${assetId}/file?token=${useStore.getState().token}${dl ? "&dl=1" : ""}`;
export const downloadUrl = (pid: string) => `/api/projects/${pid}/download?token=${useStore.getState().token}`;
/** Les erreurs JavaScript du navigateur sont envoyées au journal du serveur pour faciliter le diagnostic. */
export function installErrorReporting() {
  const send = (message: string, stack = "") => { try { fetch("/api/client-log", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ level: "error", message, stack, url: location.href }) }); } catch { /* ignore */ } };
  window.addEventListener("error", (e) => send(e.message, e.error?.stack || ""));
  window.addEventListener("unhandledrejection", (e) => send("Promesse rejetée : " + String((e.reason && e.reason.message) || e.reason), e.reason?.stack || ""));
}
