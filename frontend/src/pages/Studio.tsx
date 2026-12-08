import { useEffect, useState } from "react"; import { Link, useParams } from "react-router-dom"; import { useMutation, useQueryClient } from "@tanstack/react-query"; import { RotateCcw, Save, Sparkles, Film, Music2, Mic } from "lucide-react";
import { useAction, useAgents, useAssets, useCurrentId, useLogs, useProject } from "@/lib/hooks"; import { api, mediaUrl } from "@/lib/api"; import { useStore } from "@/lib/store";
import { Button } from "@/components/ui/button"; import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"; import { Input, Textarea } from "@/components/ui/input"; import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { Badge } from "@/components/ui/badge"; import { Select } from "@/components/ui/select"; import { Empty, PageHeader, Spinner } from "@/components/Common"; import { RunBar } from "@/components/RunBar"; import { LogPanel, ReviewView } from "@/components/Agents"; import { fmtDur } from "@/lib/utils"; import type { Agent, Asset, Project } from "@/lib/types";

function Regen({ p, stage, label = "Régénérer cette étape" }: { p: Project; stage: string; label?: string }) {
  const act = useAction(p.id); const busy = p.status === "running";
  return <Button variant="outline" size="sm" disabled={busy || act.isPending} onClick={() => act.mutate({ action: "regenerate", stage })}><RotateCcw /> {label}</Button>;
}
const Img = ({ id, alt, className }: { id?: string; alt: string; className?: string }) => id ? <img src={mediaUrl(id)} alt={alt} className={className} loading="lazy" /> : <div className={`grid place-items-center bg-secondary text-muted-foreground ${className}`}><Film className="size-6" /></div>;

function ScenarioTab({ p }: { p: Project }) {
  const story = p.state?.story; const [draft, setDraft] = useState<any>(null); const qc = useQueryClient(); const toast = useStore((s) => s.toast);
  useEffect(() => { setDraft(story ? JSON.parse(JSON.stringify(story)) : null); }, [story]);
  const save = useMutation({ mutationFn: () => api(`/projects/${p.id}/state`, { method: "PATCH", body: { story: draft } }), onSuccess: () => { qc.invalidateQueries({ queryKey: ["project", p.id] }); toast("success", "Scénario enregistré"); } });
  if (!draft) return <Empty icon={<Sparkles />} title="Scénario en cours d'écriture" text="Le Story Writer, le Script Doctor et le Director AI préparent votre histoire." />;
  const locked = p.status === "running"; const doc = p.state?.doctor;
  return (<div className="space-y-4">
    <Card><CardHeader><CardTitle>Histoire</CardTitle></CardHeader><CardContent className="space-y-3"><Input aria-label="Titre" disabled={locked} value={draft.title} onChange={(e) => setDraft({ ...draft, title: e.target.value })} />
      <Textarea aria-label="Résumé" disabled={locked} value={draft.summary} onChange={(e) => setDraft({ ...draft, summary: e.target.value })} />
      <div className="flex flex-wrap gap-2 text-xs text-muted-foreground"><Badge>Source : {draft.source || "—"}</Badge>{draft.structure && ["beginning", "development", "conclusion"].map((k) => <Badge key={k} variant="muted">{({ beginning: "Début", development: "Développement", conclusion: "Conclusion" } as any)[k]} : {String(draft.structure[k]).slice(0, 50)}…</Badge>)}</div></CardContent></Card>
    {(draft.characters || []).length > 0 && <Card><CardHeader><CardTitle>Personnages : genre (image et voix)</CardTitle></CardHeader><CardContent className="grid gap-3 sm:grid-cols-2">{draft.characters.map((c: any, ci: number) => <div key={c.name} className="flex items-center gap-3"><Badge variant="default" className="w-24 justify-center">{c.name}</Badge><Select id={`g-${ci}`} className="flex-1" value={c.gender || ""} onValueChange={(v) => { const d = { ...draft, characters: draft.characters.map((x: any, k: number) => k === ci ? { ...x, gender: v } : x) }; setDraft(d); }} options={[{ value: "", label: "À préciser" }, { value: "woman", label: "Femme" }, { value: "man", label: "Homme" }]} /></div>)}<p className="text-xs text-muted-foreground sm:col-span-2">Le genre fixe l'apparence et la voix du personnage. Enregistrez avant de valider.</p></CardContent></Card>}
    {doc && <Card><CardHeader><CardTitle>Script Doctor</CardTitle></CardHeader><CardContent className="text-sm"><p className="text-muted-foreground">{doc.issues.length} problème(s) détecté(s), {doc.fixes.length} correction(s). Parole estimée : {doc.estimated_spoken_seconds}s pour {doc.target}s.</p>{doc.fixes.length > 0 && <ul className="mt-2 list-disc pl-5 text-xs text-muted-foreground">{doc.fixes.map((f: string, i: number) => <li key={i}>{f}</li>)}</ul>}</CardContent></Card>}
    {draft.scenes.map((s: any, si: number) => <Card key={s.id} data-testid="scene"><CardHeader className="flex-row items-center justify-between"><CardTitle>Scène {s.id} · {s.location} <span className="font-normal text-muted-foreground">({s.time})</span></CardTitle>{p.state?.direction?.[s.id] && <Badge variant="default">{p.state.direction[s.id].framing}</Badge>}</CardHeader>
      <CardContent className="space-y-2"><Textarea aria-label={`Résumé scène ${s.id}`} disabled={locked} className="min-h-[60px]" value={s.summary} onChange={(e) => { const d = { ...draft }; d.scenes[si].summary = e.target.value; setDraft(d); }} />
        {s.dialogues.map((d: any, di: number) => <div key={di} className="flex flex-wrap items-center gap-2"><Badge variant="default" className="w-24 justify-center">{d.who}</Badge><Input aria-label={`Réplique ${s.id}.${di + 1}`} disabled={locked} className="min-w-[200px] flex-1" value={d.text} onChange={(e) => { const x = { ...draft }; x.scenes[si].dialogues[di].text = e.target.value; setDraft(x); }} /><Badge variant={d.emotion === "neutre" ? "muted" : "warning"}>{d.emotion}</Badge></div>)}</CardContent></Card>)}
    <div className="flex flex-wrap gap-2"><Button onClick={() => save.mutate()} disabled={locked || save.isPending}><Save /> Enregistrer les modifications</Button><Regen p={p} stage="story_writer" label="Réécrire tout le scénario" /></div></div>);
}

function CharactersTab({ p }: { p: Project }) {
  const cs: any[] = p.state?.characters || []; const [notes, setNotes] = useState<Record<string, string>>({}); const qc = useQueryClient(); const toast = useStore((s) => s.toast);
  const save = useMutation({ mutationFn: () => api(`/projects/${p.id}/state`, { method: "PATCH", body: { character_notes: notes } }), onSuccess: () => { qc.invalidateQueries({ queryKey: ["project", p.id] }); toast("success", "Fiches mises à jour : régénérez pour appliquer"); } });
  if (!cs.length) return <Empty icon={<Sparkles />} title="Personnages pas encore créés" text="Validez le scénario : le Character Designer produira les fiches et les images de référence." />;
  return (<div className="space-y-4"><div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">{cs.map((c) => <Card key={c.name} className="overflow-hidden" data-testid="character"><Img id={c.ref_asset} alt={`Référence ${c.name}`} className="aspect-[4/5] w-full object-cover" />
    <CardContent className="space-y-2 pt-4"><div className="flex items-center justify-between"><div className="text-lg font-semibold">{c.name}</div><Badge>{c.kind === "robot" ? "Robot" : `${c.age} ans`}</Badge></div>
      <dl className="grid grid-cols-[80px_1fr] gap-y-1 text-xs"><dt className="text-muted-foreground">Vêtements</dt><dd>{c.clothes}</dd><dt className="text-muted-foreground">Coiffure</dt><dd>{c.hair}</dd><dt className="text-muted-foreground">Morphologie</dt><dd>{c.build}</dd><dt className="text-muted-foreground">Couleurs</dt><dd className="flex gap-1">{["top", "bottom", "hair", "skin"].map((k) => <span key={k} title={k} className="size-4 rounded-full border border-border" style={{ background: c.palette[k] }} />)}</dd></dl>
      <Textarea aria-label={`Particularités ${c.name}`} className="min-h-[60px] text-xs" placeholder="Particularités visuelles…" defaultValue={c.particularities} onChange={(e) => setNotes({ ...notes, [c.name]: e.target.value })} /></CardContent></Card>)}</div>
    <div className="flex gap-2"><Button variant="outline" size="sm" disabled={!Object.keys(notes).length || p.status === "running"} onClick={() => save.mutate()}><Save /> Enregistrer les notes</Button><Regen p={p} stage="character_designer" /></div></div>);
}

function EnvTab({ p }: { p: Project }) {
  const es: any[] = p.state?.environments || [];
  if (!es.length) return <Empty icon={<Sparkles />} title="Décors pas encore créés" text="Les décors apparaissent après la validation du scénario." />;
  return (<div className="space-y-4"><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{es.map((e) => <Card key={e.key} className="overflow-hidden"><Img id={e.ref_asset} alt={e.name} className="aspect-video w-full object-cover" /><CardContent className="space-y-2 pt-4"><div className="font-semibold">{e.name} <span className="text-xs font-normal text-muted-foreground">· {e.time}</span></div><div className="flex gap-1">{e.palette.map((c: string, i: number) => <span key={i} className="size-5 rounded border border-border" style={{ background: c }} />)}</div><p className="text-xs text-muted-foreground">{e.lighting} · ambiance {e.ambience} · scènes {e.scenes.join(", ")}</p></CardContent></Card>)}</div><Regen p={p} stage="environment_designer" /></div>);
}

function BoardTab({ p }: { p: Project }) {
  const shots: any[] = p.state?.shots || [];
  if (!shots.length) return <Empty icon={<Sparkles />} title="Storyboard en attente" text="Le Storyboard Artist découpe chaque scène en plans." />;
  return (<div className="space-y-4"><div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{shots.map((s) => <Card key={s.id} className="overflow-hidden" data-testid="shot"><Img id={s.frame_asset} alt={`Plan ${s.scene}.${s.n}`} className="aspect-video w-full object-cover" /><CardContent className="space-y-1.5 pt-3 text-sm"><div className="flex items-center justify-between"><b>Plan {s.scene}.{s.n}</b><span className="text-xs text-muted-foreground">{s.dur}s</span></div>
    <div className="flex flex-wrap gap-1"><Badge>{s.type}</Badge><Badge variant="muted">{s.action}</Badge><Badge variant={s.emotion === "neutre" ? "muted" : "warning"}>{s.emotion}</Badge></div>
    <p className="text-xs text-muted-foreground">{s.desc}</p>{s.lines.map((l: any, i: number) => <p key={i} className="text-xs"><b>{l.who} :</b> {l.text}</p>)}</CardContent></Card>)}</div><Regen p={p} stage="storyboard_artist" /></div>);
}

function VideoTab({ p, assets, agents }: { p: Project; assets: Asset[]; agents?: Agent[] }) {
  const clips = assets.filter((a) => a.kind === "clip"); const rv = agents?.find((a) => a.agent === "video_generator")?.result?.review; const pr = p.state?.prompts || {};
  if (!clips.length) return <Empty icon={<Film />} title="Aucun clip pour le moment" text="Le Video Generator produit les séquences après les prompts." />;
  return (<div className="space-y-4"><div className="grid gap-4 md:grid-cols-2">{clips.map((c) => <Card key={c.id} className="overflow-hidden" data-testid="clip"><video src={mediaUrl(c.id)} controls preload="metadata" className="aspect-video w-full bg-black" /><CardContent className="pt-3 text-xs"><b className="text-sm">{c.name}</b> · {c.meta.dur}s · tentative {c.meta.attempt}<details className="mt-1 text-muted-foreground"><summary className="cursor-pointer">Prompt</summary>{pr[c.meta.shot]?.positive}</details></CardContent></Card>)}</div>
    <Card><CardHeader><CardTitle>Contrôle du superviseur — vidéos</CardTitle></CardHeader><CardContent><ReviewView review={rv} /></CardContent></Card><Regen p={p} stage="video_generator" /></div>);
}

function AudioTab({ p, assets, agents }: { p: Project; assets: Asset[]; agents?: Agent[] }) {
  const voices = assets.filter((a) => a.kind === "voice" && !a.meta.full); const full = assets.find((a) => a.kind === "voice" && a.meta.full); const music = assets.filter((a) => a.kind === "music" || a.kind === "sfx"); const rv = agents?.find((a) => a.agent === "voice_actor")?.result?.review;
  if (!voices.length) return <Empty icon={<Mic />} title="Audio en attente" text="Les voix, la musique et les bruitages sont produits après les clips." />;
  return (<div className="space-y-4"><Card><CardHeader><CardTitle className="flex items-center gap-2"><Mic className="size-4" /> Voix (WAV 48 kHz · 24 bits)</CardTitle></CardHeader><CardContent className="space-y-2">{voices.map((v) => <div key={v.id} className="flex flex-wrap items-center gap-3 text-sm"><div className="min-w-0 flex-1"><b>{v.meta.speaker}</b> <span className="text-muted-foreground">{v.meta.text}</span></div><audio controls preload="none" src={mediaUrl(v.id)} className="h-8" /></div>)}</CardContent></Card>
    <Card><CardHeader><CardTitle className="flex items-center gap-2"><Music2 className="size-4" /> Musique et bruitages</CardTitle></CardHeader><CardContent className="space-y-2">{music.map((v) => <div key={v.id} className="flex flex-wrap items-center gap-3 text-sm"><span className="flex-1">{v.name}</span><audio controls preload="none" src={mediaUrl(v.id)} className="h-8" /></div>)}</CardContent></Card>
    <Card><CardHeader><CardTitle>Contrôle du superviseur — audio</CardTitle></CardHeader><CardContent><ReviewView review={rv} /></CardContent></Card><div className="flex flex-wrap gap-2"><Regen p={p} stage="voice_actor" label="Régénérer les voix" /><Regen p={p} stage="sound_designer" label="Régénérer la musique" />{full && <Button variant="outline" size="sm" asChild><a href={mediaUrl(full.id, true)}>Télécharger la voix complète (WAV)</a></Button>}</div></div>);
}

function EditTab({ p }: { p: Project }) {
  const e = p.state?.edit; if (!e) return <Empty icon={<Film />} title="Montage en attente" text="Le Video Editor assemble les clips, voix, musique et sous-titres avec FFmpeg." />;
  return (<Card><CardContent className="space-y-3 pt-5 text-sm"><p>Montage prêt : <b>{fmtDur(e.duration)}</b>, {e.w}×{e.h}, {e.subtitles} sous-titres, {e.timeline.length} plans.</p><div className="flex gap-2"><Button asChild><Link to={`/montage/${p.id}`}>Ouvrir le montage</Link></Button><Button variant="outline" asChild><Link to={`/delivery/${p.id}`}>Livraison finale</Link></Button></div></CardContent></Card>);
}

export default function Studio() {
  const { id: param } = useParams(); const id = useCurrentId(param); const { data: p, isLoading } = useProject(id); const { data: agents } = useAgents(id); const { data: logs } = useLogs(id); const { data: assets } = useAssets(id);
  if (!id) return <Empty icon={<Sparkles />} title="Aucun projet" text="Créez une vidéo pour ouvrir le studio de production." action={<Button asChild><Link to="/create">Créer une vidéo</Link></Button>} />;
  if (isLoading || !p) return <Spinner />;
  return (<div><PageHeader title={p.name} subtitle={`Studio de production · ${p.style} · ${fmtDur(p.duration)} · ${p.format}`} actions={<Button variant="outline" asChild><Link to={`/agents/${p.id}`}>Suivre les agents</Link></Button>} />
    <RunBar p={p} agents={agents} />
    <Tabs defaultValue="scenario"><TabsList>{[["scenario", "Scénario"], ["characters", "Personnages"], ["envs", "Décors"], ["board", "Storyboard"], ["video", "Génération vidéo"], ["audio", "Audio"], ["edit", "Montage"], ["logs", "Journal"]].map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList>
      <TabsContent value="scenario"><ScenarioTab p={p} /></TabsContent><TabsContent value="characters"><CharactersTab p={p} /></TabsContent><TabsContent value="envs"><EnvTab p={p} /></TabsContent><TabsContent value="board"><BoardTab p={p} /></TabsContent>
      <TabsContent value="video"><VideoTab p={p} assets={assets || []} agents={agents} /></TabsContent><TabsContent value="audio"><AudioTab p={p} assets={assets || []} agents={agents} /></TabsContent><TabsContent value="edit"><EditTab p={p} /></TabsContent>
      <TabsContent value="logs"><LogPanel logs={logs} className="h-96" /></TabsContent></Tabs></div>);
}
