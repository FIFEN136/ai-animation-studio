import { useState } from "react"; import { Download, Library as Lib, Film, Music2, Mic, FileText } from "lucide-react"; import { useLibrary } from "@/lib/hooks"; import { mediaUrl } from "@/lib/api"; import { Input } from "@/components/ui/input"; import { Button } from "@/components/ui/button"; import { Card } from "@/components/ui/card"; import { Badge } from "@/components/ui/badge";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"; import { Empty, PageHeader, Spinner } from "@/components/Common"; import { fmtDate } from "@/lib/utils"; import type { Asset } from "@/lib/types";
const KINDS = [["", "Tout"], ["character", "Personnages"], ["environment", "Décors"], ["storyboard", "Storyboards"], ["keyframe", "Images clés"], ["clip", "Clips vidéo"], ["voice", "Voix"], ["music", "Musiques"], ["sfx", "Effets sonores"], ["final", "Vidéos finales"], ["mix", "Bandes-son"], ["subtitle", "Sous-titres"]];
function Preview({ a }: { a: Asset }) {
  if (a.mime.startsWith("image/")) return <img src={mediaUrl(a.id)} alt={a.name} loading="lazy" className="aspect-video w-full object-cover" />;
  if (a.mime.startsWith("video/")) return <video src={mediaUrl(a.id)} controls preload="metadata" className="aspect-video w-full bg-black" />;
  if (a.mime.startsWith("audio/")) return <div className="grid aspect-video place-items-center bg-secondary/60 p-3"><div className="w-full space-y-2 text-center">{a.kind === "voice" ? <Mic className="mx-auto size-6 text-primary" /> : <Music2 className="mx-auto size-6 text-primary" />}<audio controls preload="none" src={mediaUrl(a.id)} className="w-full" /></div></div>;
  return <div className="grid aspect-video place-items-center bg-secondary/60"><FileText className="size-8 text-muted-foreground" /></div>;
}
export default function LibraryPage() {
  const [kind, setKind] = useState(""); const [q, setQ] = useState(""); const { data, isLoading } = useLibrary(kind, q);
  const groups = (data || []).reduce<Record<string, Asset[]>>((m, a) => { (m[a.project_name || a.project_id] ||= []).push(a); return m; }, {});
  return (<div><PageHeader title="Bibliothèque multimédia" subtitle="Tous les fichiers générés, classés par projet et par type" actions={<Input aria-label="Rechercher un fichier" placeholder="Rechercher…" className="w-56" value={q} onChange={(e) => setQ(e.target.value)} />} />
    <Tabs value={kind} onValueChange={setKind}><TabsList>{KINDS.map(([v, l]) => <TabsTrigger key={v} value={v}>{l}</TabsTrigger>)}</TabsList></Tabs>
    <div className="mt-5 space-y-8">{isLoading ? <Spinner /> : !data?.length ? <Empty icon={<Lib />} title="Aucun fichier" text="Les images, clips, voix et vidéos générés apparaîtront ici." /> :
      Object.entries(groups).map(([name, items]) => <section key={name}><h2 className="mb-3 flex items-center gap-2 text-lg font-semibold"><Film className="size-4 text-primary" />{name}<Badge>{items.length}</Badge></h2>
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">{items.map((a) => <Card key={a.id} className="overflow-hidden" data-testid="asset"><Preview a={a} /><div className="space-y-1 p-3"><div className="truncate text-sm font-medium" title={a.name}>{a.name}</div><div className="flex items-center justify-between text-xs text-muted-foreground"><span>{a.kind} · {(a.size / 1024).toFixed(0)} Ko · {fmtDate(a.created_at)}</span><Button variant="ghost" size="icon" asChild aria-label={`Télécharger ${a.name}`}><a href={mediaUrl(a.id, true)}><Download /></a></Button></div></div></Card>)}</div></section>)}</div></div>);
}
