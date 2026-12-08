import { useNavigate } from "react-router-dom"; import { Film } from "lucide-react"; import { Card } from "@/components/ui/card"; import { StatusBadge } from "./Common"; import { mediaUrl } from "@/lib/api"; import { fmtDate, fmtDur } from "@/lib/utils"; import type { Project } from "@/lib/types";
export function ProjectCard({ p }: { p: Project }) {
  const nav = useNavigate(); const go = () => nav(p.status === "done" ? `/delivery/${p.id}` : `/studio/${p.id}`);
  return (<Card className="group cursor-pointer overflow-hidden transition-all hover:-translate-y-0.5 hover:border-primary/50" onClick={go} role="link" tabIndex={0} onKeyDown={(e) => e.key === "Enter" && go()} data-testid="project-card">
    <div className="relative aspect-video bg-secondary">{p.thumb ? <img src={mediaUrl(p.thumb)} alt="" className="size-full object-cover" loading="lazy" /> : <div className="grid size-full place-items-center text-muted-foreground"><Film className="size-8" /></div>}<div className="absolute right-2 top-2"><StatusBadge status={p.status} /></div></div>
    <div className="space-y-1 p-4"><div className="truncate font-semibold group-hover:text-primary">{p.name}</div><div className="flex justify-between text-xs text-muted-foreground"><span>{fmtDur(p.duration)} · {p.format} · {p.style}</span><span>{fmtDate(p.updated_at)}</span></div></div></Card>);
}
