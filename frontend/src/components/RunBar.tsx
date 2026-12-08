import { Loader2, Hand, Play, Square, RotateCcw, Check } from "lucide-react"; import { Card } from "@/components/ui/card"; import { Button } from "@/components/ui/button"; import { Progress } from "@/components/ui/progress";
import { KeyframeReview } from "./KeyframeReview"; import { StatusBadge } from "./Common"; import { ReviewView } from "./Agents"; import { useAction } from "@/lib/hooks"; import type { Agent, Project } from "@/lib/types"; import { STAGES } from "@/lib/types";
export function RunBar({ p, agents }: { p: Project; agents?: Agent[] }) {
  const act = useAction(p.id); const prod = (agents || []).filter((a) => (STAGES as readonly string[]).includes(a.agent)); const done = prod.filter((a) => a.status === "done").length;
  const cur = prod.find((a) => a.status === "running" || a.status === "review"); const aw = p.state?.awaiting; const pct = Math.round(((done + (cur ? cur.progress / 100 : 0)) / 11) * 100);
  const sup = agents?.find((a) => a.agent === "quality_supervisor");
  return (<Card className="mb-5 space-y-3 p-4" data-testid="runbar"><div className="flex flex-wrap items-center justify-between gap-3">
    <div className="flex items-center gap-3"><StatusBadge status={p.status} /><div className="text-sm">{p.status === "running" && <>{cur ? <><b>{cur.name}</b> travaille… {cur.progress}%</> : "Démarrage…"}</>}{p.status === "awaiting" && (aw?.kind === "script" ? <b>Scénario prêt : relisez-le puis validez pour lancer la production.</b> : aw?.kind === "keyframes" ? <b>Images clés prêtes : vérifiez-les avant de lancer les clips.</b> : <b>Trois tentatives épuisées : votre décision est nécessaire.</b>)}
      {p.status === "done" && <>Production terminée — score global <b>{p.score}/100</b></>}{p.status === "error" && <span className="text-destructive">{p.error || "Erreur"}</span>}{p.status === "interrupted" && "Génération interrompue."}{p.status === "draft" && "Prêt à démarrer."}</div></div>
    <div className="flex flex-wrap gap-2">
      {p.status === "running" && <Button variant="outline" size="sm" onClick={() => act.mutate({ action: "cancel" })}><Square /> Interrompre</Button>}
      {p.status === "awaiting" && aw?.kind === "script" && <Button onClick={() => act.mutate({ action: "validate_script" })} disabled={act.isPending} data-testid="validate-script"><Check /> Valider le scénario et produire</Button>}
      {p.status === "awaiting" && aw?.kind === "quality" && <><Button variant="outline" onClick={() => act.mutate({ action: "accept" })}><Check /> Accepter tel quel</Button><Button onClick={() => act.mutate({ action: "retry", stage: aw.stage })}><RotateCcw /> Réessayer l'étape</Button></>}
      {(p.status === "interrupted" || p.status === "error") && <Button onClick={() => act.mutate({ action: "resume" })}><Play /> Reprendre</Button>}
      {p.status === "draft" && <Button onClick={() => act.mutate({ action: "regenerate", stage: "story_writer" })}><Play /> Lancer</Button>}
    </div></div>
    {(p.status === "running" || p.status === "done") && <div className="flex items-center gap-3"><Progress value={p.status === "done" ? 100 : pct} /><span className="w-10 text-right text-xs tabular-nums text-muted-foreground">{p.status === "done" ? 100 : pct}%</span></div>}
    {p.status === "awaiting" && aw?.kind === "keyframes" && <KeyframeReview p={p} />}
    {p.status === "awaiting" && aw?.kind === "quality" && <div className="rounded-md border border-warning/30 bg-warning/5 p-3"><ReviewView review={aw.review} /></div>}
    {p.status === "running" && sup && sup.status === "running" && <div className="flex items-center gap-2 text-xs text-muted-foreground"><Loader2 className="size-3 animate-spin" /> Le superviseur a demandé une correction (tentative {sup.attempts}).</div>}
  </Card>);
}
