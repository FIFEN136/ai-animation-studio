import { useEffect, useRef } from "react"; import { motion } from "framer-motion"; import { Bot, PenLine, Palette, Clapperboard, ShieldCheck, ChevronDown } from "lucide-react";
import { Card } from "@/components/ui/card"; import { Progress } from "@/components/ui/progress"; import { StatusBadge } from "./Common"; import { cn, fmtDate } from "@/lib/utils"; import type { Agent, LogLine, Review } from "@/lib/types";
const ICON: Record<string, any> = { Histoire: PenLine, Visuel: Palette, "Génération": Clapperboard, Supervision: ShieldCheck };
export function AgentCard({ a, onOpen }: { a: Agent; onOpen?: () => void }) {
  const Icon = ICON[a.group] || Bot; const review: Review | undefined = a.result?.review;
  return (<motion.div layout><Card className={cn("p-4 transition-colors", a.status === "running" && "border-primary/60 animate-glow", a.status === "error" && "border-destructive/50", a.status === "review" && "border-warning/50")} data-testid={`agent-${a.agent}`} data-status={a.status}>
    <div className="flex items-start justify-between gap-2"><div className="flex items-center gap-2.5"><div className="grid size-9 place-items-center rounded-lg bg-secondary"><Icon className="size-4 text-primary" /></div><div><div className="text-sm font-semibold leading-tight">{a.number}. {a.name}</div><div className="text-xs text-muted-foreground">{a.mission}</div></div></div><StatusBadge status={a.status} /></div>
    <div className="mt-3 flex items-center gap-3"><Progress value={a.progress} className="flex-1" /><span className="w-10 text-right text-xs tabular-nums text-muted-foreground">{a.progress}%</span></div>
    <div className="mt-2 flex flex-wrap items-center justify-between gap-1 text-xs text-muted-foreground"><span>{a.attempts > 0 ? `Tentative ${a.attempts}/3` : "—"}</span>{a.score > 0 && <span className={cn("font-medium", a.score >= 70 ? "text-success" : "text-warning")}>Score {a.score}/100</span>}</div>
    {a.error && <p className="mt-2 rounded border border-destructive/30 bg-destructive/10 p-2 text-xs">{a.error}</p>}
    {review && <button className="mt-2 flex w-full items-center justify-between text-xs text-primary hover:underline" onClick={onOpen}>Voir le contrôle du superviseur <ChevronDown className="size-3" /></button>}
  </Card></motion.div>);
}
export function ReviewView({ review }: { review?: Review }) {
  if (!review) return <p className="text-sm text-muted-foreground">Aucun contrôle pour le moment.</p>;
  const m = { ok: ["OUI", "text-success"], partial: ["PARTIELLEMENT", "text-warning"], fail: ["NON", "text-destructive"] } as const;
  return (<div className="space-y-3" data-testid="review"><div className="flex flex-wrap items-center gap-3"><div className={cn("text-3xl font-bold tabular-nums", review.ok ? "text-success" : "text-warning")}>{review.score}<span className="text-base text-muted-foreground">/100</span></div>
    <div><div className="text-sm font-semibold">Décision : {review.decision}</div><div className="text-xs text-muted-foreground">Tentative {review.attempt}</div></div></div>
    <ul className="space-y-1.5">{review.checks.map((c, i) => <li key={i} className="flex items-start gap-2 text-sm"><span className={cn("w-28 shrink-0 text-xs font-bold", m[c.status][1])}>{m[c.status][0]}</span><span>{c.label}{c.detail && <span className="text-muted-foreground"> — {c.detail}</span>}</span></li>)}</ul>
    {!review.ok && review.instruction && <div className="rounded-md border border-border bg-secondary/50 p-3 text-xs"><div className="mb-1 font-semibold">Nouvelle instruction</div>{review.instruction}</div>}</div>);
}
export function LogPanel({ logs, className }: { logs?: LogLine[]; className?: string }) {
  const ref = useRef<HTMLDivElement>(null); useEffect(() => { ref.current?.scrollTo({ top: ref.current.scrollHeight }); }, [logs?.length]);
  return (<div ref={ref} className={cn("h-72 overflow-y-auto rounded-lg border border-border bg-black/30 p-3 font-mono text-xs", className)} data-testid="logs">
    {!logs?.length ? <span className="text-muted-foreground">Le journal des agents apparaîtra ici.</span> : logs.map((l) => <div key={l.id} className={cn("whitespace-pre-wrap py-0.5", l.level === "error" ? "text-destructive" : l.level === "warn" ? "text-warning" : "text-foreground/85")}><span className="text-muted-foreground">{fmtDate(l.ts)}</span> {l.agent && <span className="text-primary">[{l.agent}]</span>} {l.message}</div>)}</div>);
}
