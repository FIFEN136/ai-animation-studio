import { useState } from "react";
import { Check, RotateCcw, X } from "lucide-react"; import { Button } from "@/components/ui/button";
import { useAction, useAssets } from "@/lib/hooks"; import { mediaUrl } from "@/lib/api"; import type { Project } from "@/lib/types";
/** v18k : validation des images clés. Un clic sur une image mal faite (décor non respecté, visage manquant…) la marque ; seules les images marquées sont refaites, les autres restent en cache. */
export function KeyframeReview({ p }: { p: Project }) {
  const act = useAction(p.id); const { data: assets } = useAssets(p.id); const [bad, setBad] = useState<string[]>([]); const [badDecor, setBadDecor] = useState<string[]>([]); const [reason, setReason] = useState("Décor non respecté");
  const flags: string[] = (p.state as any)?.kf_flags || []; const shots: any[] = (p.state as any)?.shots || []; const lint: any[] = (p.state as any)?.story?.lint || [];
  const kfs = (assets || []).filter((a) => a.kind === "keyframe").sort((a, b) => a.name.localeCompare(b.name, "fr", { numeric: true }));
  const decors = (assets || []).filter((a) => a.kind === "environment");
  const toggle = (id: string) => setBad((b) => (b.includes(id) ? b.filter((x) => x !== id) : [...b, id]));
  const toggleDecor = (k: string) => setBadDecor((b) => (b.includes(k) ? b.filter((x) => x !== k) : [...b, k]));
  const redoDecor = () => { act.mutate({ action: "validate_keyframes", decors: badDecor, reason: "Décor non respecté" }); setBadDecor([]); };
  const redo = (ids: string[]) => { act.mutate({ action: "validate_keyframes", shots: ids, reason }); setBad([]); };
  return (<div className="space-y-3 rounded-md border border-primary/30 bg-primary/5 p-3" data-testid="keyframe-review">
    <p className="text-sm">Vérifiez chaque image clé : <b>cliquez sur une image mal faite</b> (décor non respecté, visage manquant, personnage en double…). Seules les images marquées seront refaites, les autres restent en cache : aucune heure GPU perdue.</p>
    {lint.length > 0 && <div className="rounded border border-warning/50 p-2 text-xs" data-testid="script-lint"><b>Actions difficiles à filmer dans le scénario :</b><ul className="list-disc pl-5">{lint.slice(0, 8).map((x, i) => <li key={i}>scène {x.scene}, plan {x.plan} : {x.type} — {x.suggestion}</li>)}</ul></div>}
    {decors.length > 0 && <div><div className="mb-1 text-xs font-medium text-muted-foreground">Décors de référence : cliquez sur un décor qui ne correspond pas au lieu écrit (ex. café fermé au lieu d'une terrasse) pour le refaire</div><div className="flex flex-wrap items-center gap-2">{decors.map((d) => { const k = d.meta?.environment as string; const refused = badDecor.includes(k); return <button type="button" key={d.id} onClick={() => toggleDecor(k)} className={"relative rounded border-2 " + (refused ? "border-destructive" : "border-transparent")} data-testid={`decor-${k}`} title="Cliquer pour refuser ce décor"><img src={mediaUrl(d.id)} alt={d.name} className="h-20 rounded" />{refused && <span className="absolute right-1 top-1 rounded bg-destructive p-0.5 text-destructive-foreground"><X className="size-3" /></span>}</button>; })}{badDecor.length > 0 && <Button size="sm" variant="outline" disabled={act.isPending} onClick={redoDecor} data-testid="decor-redo"><RotateCcw /> Refaire {badDecor.length} décor(s)</Button>}</div></div>}
    <div className="grid grid-cols-2 gap-3 md:grid-cols-3 lg:grid-cols-4">{kfs.map((a) => { const id = a.meta?.shot as string; const refused = bad.includes(id); const sh = shots.find((s) => s.id === id);
      return (<div key={a.id} className={"overflow-hidden rounded-md border-2 " + (refused ? "border-destructive" : flags.includes(id) ? "border-warning" : "border-transparent")}>
        <button type="button" className="relative block w-full" onClick={() => toggle(id)} data-testid={`kf-${id}`} title="Cliquer pour marquer cette image comme mal faite">
          <img src={mediaUrl(a.id)} alt={a.name} className="w-full" />{refused && <span className="absolute right-1 top-1 rounded bg-destructive p-1 text-destructive-foreground"><X className="size-3" /></span>}</button>
        <div className="space-y-1 p-2 text-xs"><div className="font-medium">{a.name}{sh?.type ? ` · ${sh.type}` : ""}</div>{flags.includes(id) && <div className="text-warning">⚠ contrôle automatique : image douteuse</div>}
          <Button size="sm" variant="outline" disabled={act.isPending} onClick={() => redo([id])} data-testid={`kf-redo-${id}`}><RotateCcw /> Refaire seule</Button></div></div>); })}</div>
    <div className="flex flex-wrap items-center gap-2">
      {bad.length > 0 && <><input className="h-8 rounded border bg-background px-2 text-sm" value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Motif" /><Button variant="outline" disabled={act.isPending} onClick={() => redo(bad)} data-testid="kf-redo-marked"><RotateCcw /> Refaire les {bad.length} image(s) refusée(s)</Button></>}
      <Button disabled={act.isPending || bad.length > 0} onClick={() => act.mutate({ action: "validate_keyframes" })} data-testid="kf-validate"><Check /> Valider et lancer les clips</Button></div></div>);
}
