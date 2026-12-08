import { useEffect, useRef } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "./api"; import { useStore } from "./store";
import type { Agent, Asset, LogLine, Project, Stats } from "./types";

export const useStats = () => useQuery({ queryKey: ["stats"], queryFn: () => api<Stats>("/stats"), refetchInterval: 8000 });
export const useProjects = () => useQuery({ queryKey: ["projects"], queryFn: () => api<Project[]>("/projects"), refetchInterval: 10000 });
export const useProject = (id?: string | null) => useQuery({ queryKey: ["project", id], queryFn: () => api<Project>(`/projects/${id}`), enabled: !!id });
export const useAgents = (id?: string | null) => useQuery({ queryKey: ["agents", id], queryFn: () => api<Agent[]>(`/projects/${id}/agents`), enabled: !!id });
export const useLogs = (id?: string | null) => useQuery({ queryKey: ["logs", id], queryFn: () => api<LogLine[]>(`/projects/${id}/logs`), enabled: !!id });
export const useAssets = (id?: string | null) => useQuery({ queryKey: ["assets", id], queryFn: () => api<Asset[]>(`/projects/${id}/assets`), enabled: !!id });
export const useLibrary = (kind: string, q: string) => useQuery({ queryKey: ["library", kind, q], queryFn: () => api<Asset[]>(`/assets?kind=${encodeURIComponent(kind)}&q=${encodeURIComponent(q)}`) });

/** Id du projet courant : paramètre d'URL, sinon dernier projet ouvert, sinon le plus récent. */
export function useCurrentId(param?: string) {
  const { currentProject, setCurrent } = useStore(); const { data } = useProjects();
  const id = param || currentProject || data?.[0]?.id || null;   // un identifiant périmé est oublié par api() dès le premier 404
  useEffect(() => { if (param && param !== currentProject) setCurrent(param); }, [param, currentProject, setCurrent]);
  return id;
}

/** Abonnement SSE : agents, journal, statut et fichiers se mettent à jour sans recharger la page. */
export function useProjectLive(id?: string | null) {
  const qc = useQueryClient(); const token = useStore((s) => s.token); const notify = useStore((s) => s.notify); const last = useRef<string>("");
  useEffect(() => {
    if (!id || !token) return;
    let es: EventSource | null = null; let stop = false; let retry = 1000;
    const open = () => {
      es = new EventSource(`/api/projects/${id}/events?token=${token}`);
      es.addEventListener("snapshot", (e) => { retry = 1000; const d = JSON.parse((e as MessageEvent).data); qc.setQueryData(["agents", id], d.agents); last.current = d.project.status; qc.invalidateQueries({ queryKey: ["project", id] }); });
      es.onmessage = (m) => {
        const ev = JSON.parse(m.data);
        if (ev.type === "agent") qc.setQueryData<Agent[]>(["agents", id], (old) => (old || []).map((a) => (a.agent === ev.data.agent ? ev.data : a)));
        else if (ev.type === "log") qc.setQueryData<LogLine[]>(["logs", id], (old) => [...(old || []), ev.data].slice(-400));
        else if (ev.type === "asset") qc.invalidateQueries({ queryKey: ["assets", id] });
        else if (ev.type === "project") {
          qc.setQueryData<Project>(["project", id], (old) => (old ? { ...old, ...ev.data, running: ev.data.status === "running" } : old));
          if (ev.data.status !== last.current) {
            qc.invalidateQueries({ queryKey: ["project", id] }); qc.invalidateQueries({ queryKey: ["projects"] }); qc.invalidateQueries({ queryKey: ["stats"] }); qc.invalidateQueries({ queryKey: ["assets", id] });
            const name = qc.getQueryData<Project>(["project", id])?.name || "Projet";
            if (ev.data.status === "awaiting") notify(`« ${name} » attend votre validation`, id); if (ev.data.status === "done") notify(`« ${name} » : vidéo terminée`, id); if (ev.data.status === "error") notify(`« ${name} » : erreur de génération`, id);
            last.current = ev.data.status;
          }
        }
      };
      es.onerror = () => { es?.close(); if (!stop) { console.warn(`[sse] connexion perdue pour ${id}, nouvelle tentative dans ${retry} ms`); setTimeout(open, retry); retry = Math.min(retry * 2, 15000); } };
    };
    open(); return () => { stop = true; es?.close(); };
  }, [id, token, qc, notify]);
}

export function useAction(id: string) {
  const qc = useQueryClient(); const toast = useStore((s) => s.toast);
  return useMutation({ mutationFn: (b: { action: string; stage?: string; feedback?: string; shots?: string[]; decors?: string[]; reason?: string }) => api(`/projects/${id}/action`, { body: b }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["project", id] }); qc.invalidateQueries({ queryKey: ["agents", id] }); qc.invalidateQueries({ queryKey: ["projects"] }); toast("info", "Génération relancée"); } });
}
