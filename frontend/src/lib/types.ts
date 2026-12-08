export type Status = "draft" | "running" | "awaiting" | "done" | "error" | "interrupted";
export interface Project { id: string; name: string; prompt: string; style: string; duration: number; format: string; lang: string; voice: string; quality: string; validate_script: boolean;
  status: Status; stage: string; score: number; error: string; created_at: string; updated_at: string; running: boolean; thumb?: string | null; final_asset?: string | null; state?: any; }
export interface Check { label: string; status: "ok" | "partial" | "fail"; detail: string; weight: number; critical: boolean }
export interface Review { stage: string; attempt: number; score: number; ok: boolean; decision: string; checks: Check[]; instruction: string }
export interface Agent { agent: string; number: number; name: string; mission: string; group: string; status: "waiting" | "running" | "done" | "error" | "review"; progress: number; attempts: number; score: number; result: any; error: string; updated_at?: string }
export interface Asset { id: string; project_id: string; project_name?: string; kind: string; name: string; mime: string; size: number; meta: any; created_at: string }
export interface LogLine { id: number; ts: string; level: string; agent: string; message: string }
export interface Stats { total: number; done: number; running: number; awaiting: number; errors: number; recent: Project[] }
export const STAGES = ["story_writer", "script_doctor", "director", "character_designer", "environment_designer", "storyboard_artist", "prompt_engineer", "video_generator", "voice_actor", "sound_designer", "video_editor"] as const;
export const STATUS_LABEL: Record<string, string> = { draft: "Brouillon", running: "En cours", awaiting: "À valider", done: "Terminé", error: "Erreur", interrupted: "Interrompu", waiting: "En attente", review: "À valider" };
