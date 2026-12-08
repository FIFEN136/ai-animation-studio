import { Link, useParams } from "react-router-dom"; import { Download, RotateCcw, ArrowLeft, Film, CheckCircle2 } from "lucide-react"; import { useAction, useAssets, useCurrentId, useProject } from "@/lib/hooks"; import { downloadUrl, mediaUrl } from "@/lib/api";
import { Button } from "@/components/ui/button"; import { Card, CardContent } from "@/components/ui/card"; import { Empty, PageHeader, Spinner } from "@/components/Common"; import { fmtDur } from "@/lib/utils";
export default function Delivery() {
  const { id: param } = useParams(); const id = useCurrentId(param); const { data: p, isLoading } = useProject(id); const { data: assets } = useAssets(id); const act = useAction(id || "");
  if (!id) return <Empty icon={<Film />} title="Aucun projet" text="Créez une vidéo pour la retrouver ici." />;
  if (isLoading || !p) return <Spinner />;
  const final = assets?.find((a) => a.kind === "final"); const e = p.state?.edit;
  if (!final || !e) return <div><PageHeader title="Livraison finale" subtitle={p.name} /><Empty icon={<Film />} title="La vidéo finale n'est pas encore prête" text="Suivez l'avancement dans le studio." action={<Button asChild><Link to={`/studio/${p.id}`}>Retour au studio</Link></Button>} /></div>;
  const extra = (assets || []).filter((a) => ["subtitle", "mix"].includes(a.kind) || (a.kind === "voice" && a.meta.full));
  return (<div><PageHeader title="Livraison finale" subtitle="Votre vidéo est prête" />
    <div className="grid gap-5 lg:grid-cols-[2fr_1fr]"><Card className="overflow-hidden"><video key={final.id + final.created_at} src={mediaUrl(final.id)} controls className="aspect-video w-full bg-black" data-testid="final-player" /></Card>
      <Card><CardContent className="space-y-4 pt-5"><div className="flex items-center gap-2 text-success"><CheckCircle2 className="size-5" /><span className="font-semibold">Production terminée · score {p.score}/100</span></div><h2 className="text-xl font-bold">{p.name}</h2>
        <dl className="grid grid-cols-[110px_1fr] gap-y-2 text-sm"><dt className="text-muted-foreground">Durée</dt><dd>{fmtDur(e.duration)}</dd><dt className="text-muted-foreground">Résolution</dt><dd>{e.w}×{e.h} ({p.format})</dd><dt className="text-muted-foreground">Format</dt><dd>MP4 · H.264 + AAC 48 kHz</dd><dt className="text-muted-foreground">Taille</dt><dd>{(final.size / 1e6).toFixed(1)} Mo</dd><dt className="text-muted-foreground">Voix</dt><dd>WAV 48 kHz / 24 bits</dd></dl>
        <div className="flex flex-col gap-2"><Button size="lg" asChild><a href={downloadUrl(p.id)} data-testid="download"><Download /> Télécharger la vidéo</a></Button>
          <Button variant="outline" disabled={act.isPending || p.status === "running"} onClick={() => act.mutate({ action: "regenerate", stage: "video_generator" })}><RotateCcw /> Regénérer</Button><Button variant="ghost" asChild><Link to={`/studio/${p.id}`}><ArrowLeft /> Retourner au studio</Link></Button></div>
        {extra.length > 0 && <div className="border-t border-border pt-3 text-xs"><div className="mb-1 font-medium">Autres fichiers</div>{extra.map((a) => <a key={a.id} className="block truncate text-primary hover:underline" href={mediaUrl(a.id, true)}>{a.name}</a>)}</div>}</CardContent></Card></div></div>);
}
