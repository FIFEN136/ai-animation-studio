import { create } from "zustand";
interface User { id: string; email: string; name: string }
export interface Toast { id: number; kind: "info" | "success" | "error"; text: string }
export interface Notif { id: number; ts: number; text: string; project?: string; read: boolean }
interface S {
  token: string | null; user: User | null; currentProject: string | null; toasts: Toast[]; notifs: Notif[];
  setAuth: (t: string | null, u: User | null) => void; setCurrent: (id: string | null) => void;
  toast: (kind: Toast["kind"], text: string) => void; dismiss: (id: number) => void; notify: (text: string, project?: string) => void; readAll: () => void;
}
let n = 1; const ls = { get: (k: string) => { try { return localStorage.getItem(k); } catch { return null; } }, set: (k: string, v: string | null) => { try { v === null ? localStorage.removeItem(k) : localStorage.setItem(k, v); } catch { /* ignore */ } } };
export const useStore = create<S>((set, get) => ({
  token: ls.get("aias.token"), user: (() => { try { return JSON.parse(ls.get("aias.user") || "null"); } catch { return null; } })(), currentProject: ls.get("aias.current"), toasts: [], notifs: [],
  setAuth: (t, u) => { ls.set("aias.token", t); ls.set("aias.user", u ? JSON.stringify(u) : null); set({ token: t, user: u }); },
  setCurrent: (id) => { ls.set("aias.current", id); set({ currentProject: id }); },
  toast: (kind, text) => { if (get().toasts.some((t) => t.text === text)) return; const id = n++; set((s) => ({ toasts: [...s.toasts, { id, kind, text }] })); setTimeout(() => get().dismiss(id), kind === "error" ? 8000 : 4000); },
  dismiss: (id) => set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) })),
  notify: (text, project) => set((s) => ({ notifs: [{ id: n++, ts: Date.now(), text, project, read: false }, ...s.notifs].slice(0, 30) })),
  readAll: () => set((s) => ({ notifs: s.notifs.map((x) => ({ ...x, read: true })) })),
}));
