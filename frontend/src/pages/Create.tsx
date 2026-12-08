import { useState } from "react"; import { useNavigate } from "react-router-dom"; import { useMutation, useQueryClient } from "@tanstack/react-query"; import { Sparkles } from "lucide-react";
import { api } from "@/lib/api"; import { useStore } from "@/lib/store"; import { Button } from "@/components/ui/button"; import { Input, Textarea } from "@/components/ui/input"; import { Label } from "@/components/ui/label"; import { Select } from "@/components/ui/select"; import { Card } from "@/components/ui/card";
import { PageHeader } from "@/components/Common";
const EX = "Un jeune étudiant découvre une ville futuriste, rencontre un robot nommé Nox et part avec lui à la recherche d'un laboratoire secret.";
export default function Create() {
  const nav = useNavigate(); const qc = useQueryClient(); const setCurrent = useStore((s) => s.setCurrent);
  const [f, setF] = useState({ name: "", prompt: "", style: "3d", duration: "30", format: "16:9", lang: "fr", voice: "auto", quality: "draft", validate_script: true });
  const set = (k: string) => (v: any) => setF((s) => ({ ...s, [k]: v }));
  const m = useMutation({ mutationFn: async () => { const p = await api("/projects", { body: { ...f, name: f.name.trim() || f.prompt.trim().slice(0, 40), duration: Number(f.duration) } }); await api(`/projects/${p.id}/generate`, { method: "POST", body: {} }); return p; },
    onSuccess: (p) => { setCurrent(p.id); qc.invalidateQueries({ queryKey: ["projects"] }); qc.invalidateQueries({ queryKey: ["stats"] }); nav(`/studio/${p.id}`); } });
  const ok = f.prompt.trim().length >= 10;
  return (<div className="mx-auto max-w-3xl"><PageHeader title="Créer une vidéo" subtitle="Décrivez l'histoire : les agents d'écriture démarrent dès que vous cliquez." />
    <Card className="space-y-5 p-6"><form onSubmit={(e) => { e.preventDefault(); if (ok) m.mutate(); }} className="space-y-5">
      <div className="space-y-1.5"><Label htmlFor="name">Nom du projet</Label><Input id="name" value={f.name} onChange={(e) => set("name")(e.target.value)} placeholder="Ex. Le robot et la ville" /></div>
      <div className="space-y-1.5"><div className="flex items-center justify-between"><Label htmlFor="prompt">Description de l'histoire</Label><button type="button" className="text-xs text-primary hover:underline" onClick={() => set("prompt")(EX)}>Utiliser un exemple</button></div>
        <Textarea id="prompt" className="min-h-[150px]" value={f.prompt} onChange={(e) => set("prompt")(e.target.value)} placeholder="Racontez votre histoire : personnages (avec leur prénom), lieux, événements, émotions…" /><p className="text-xs text-muted-foreground">Les prénoms et événements que vous écrivez sont repris tels quels dans le scénario. {f.prompt.trim().length}/8000</p></div>
      <div className="grid gap-4 sm:grid-cols-2">
        <div className="space-y-1.5"><Label htmlFor="style">Style graphique</Label><Select id="style" value={f.style} onValueChange={set("style")} options={[{ value: "3d", label: "3D stylisé (type film d'animation)" }, { value: "2d", label: "2D net (contours nets, aplats)" }, { value: "peint", label: "2D peint (illustration peinte, type livre)" }, { value: "realiste", label: "Photoréaliste" }, { value: "anime", label: "Anime" }, { value: "cartoon", label: "Cartoon 2D" }, { value: "pixel", label: "Pixel art" }]} /></div>
        <div className="space-y-1.5"><Label htmlFor="duration">Durée</Label><Select id="duration" value={f.duration} onValueChange={set("duration")} options={[{ value: "20", label: "20 secondes" }, { value: "30", label: "30 secondes" }, { value: "60", label: "1 minute" }, { value: "120", label: "2 minutes" }]} /></div>
        <div className="space-y-1.5"><Label htmlFor="format">Format</Label><Select id="format" value={f.format} onValueChange={set("format")} options={[{ value: "16:9", label: "16:9 (paysage)" }, { value: "9:16", label: "9:16 (vertical)" }, { value: "1:1", label: "1:1 (carré)" }]} /></div>
        <div className="space-y-1.5"><Label htmlFor="lang">Langue des dialogues</Label><Select id="lang" value={f.lang} onValueChange={set("lang")} options={[{ value: "fr", label: "Français" }, { value: "en", label: "English" }, { value: "es", label: "Español" }]} /></div>
        <div className="space-y-1.5"><Label htmlFor="voice">Voix</Label><Select id="voice" value={f.voice} onValueChange={set("voice")} options={[{ value: "auto", label: "Automatique (une voix par personnage)" }]} /></div>
        <div className="space-y-1.5"><Label htmlFor="quality">Qualité</Label><Select id="quality" value={f.quality} onValueChange={set("quality")} options={[{ value: "draft", label: "Brouillon (rapide)" }, { value: "high", label: "Qualité supérieure (720p)" }]} /></div></div>
      <label className="flex items-center gap-2 text-sm"><input type="checkbox" className="size-4 accent-[hsl(var(--primary))]" checked={f.validate_script} onChange={(e) => set("validate_script")(e.target.checked)} />Me demander de valider le scénario avant de produire les images et la vidéo</label>
      <Button size="lg" className="w-full" disabled={!ok || m.isPending} type="submit"><Sparkles /> {m.isPending ? "Lancement…" : "Générer mon scénario"}</Button>
    </form></Card></div>);
}
