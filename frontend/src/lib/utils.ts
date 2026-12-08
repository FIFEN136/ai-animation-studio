import { clsx, type ClassValue } from "clsx"; import { twMerge } from "tailwind-merge";
export const cn = (...i: ClassValue[]) => twMerge(clsx(i));
export const fmtDur = (s?: number) => { if (!s && s !== 0) return "—"; const m = Math.floor(s / 60), r = Math.round(s % 60); return m ? `${m} min ${r.toString().padStart(2, "0")} s` : `${r} s`; };
export const fmtDate = (iso?: string) => iso ? new Date(iso + (iso.endsWith("Z") ? "" : "Z")).toLocaleString("fr-FR", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }) : "";
