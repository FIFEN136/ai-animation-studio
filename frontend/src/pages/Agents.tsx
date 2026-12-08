import { useState } from "react"; import { useParams, Link } from "react-router-dom"; import { Bot } from "lucide-react";
import { useAgents, useCurrentId, useLogs, useProject, useProjects } from "@/lib/hooks"; import { useStore } from "@/lib/store"; import { Button } from "@/components/ui/button"; import { Dialog, DialogContent } from "@/components/ui/dialog"; import { Select } from "@/components/ui/select";
import { Empty, PageHeader, Spinner, Stagger, Item } from "@/components/Common"; import { AgentCard, LogPanel, ReviewView } from "@/components/Agents"; import type { Agent } from "@/lib/types";
export default function AgentsPage() {
  const { id: param } = useParams(); const id = useCurrentId(param); const { data: projects } = useProjects(); const { data: agents, isLoading } = useAgents(id); const { data: logs } = useLogs(id); const { data: p } = useProject(id); const setCurrent = useStore((s) => s.setCurrent); const [open, setOpen] = useState<Agent | null>(null);
  if (!id) return <Empty icon={<Bot />} title="Aucun projet" text="Créez une vidéo pour voir les agents au travail." action={<Button asChild><Link to="/create">Créer une vidéo</Link></Button>} />;
  const groups = ["Histoire", "Visuel", "Génération", "Supervision"];
  return (<div><PageHeader title="Agents IA" subtitle={p ? `Projet : ${p.name}` : ""} actions={<div className="w-64"><Select value={id} onValueChange={setCurrent} options={(projects || []).map((x) => ({ value: x.id, label: x.name }))} /></div>} />
    {isLoading || !agents ? <Spinner /> : <div className="space-y-6">{groups.map((g) => <section key={g}><h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-muted-foreground">{g}</h2>
      <Stagger className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{agents.filter((a) => a.group === g).map((a) => <Item key={a.agent}><AgentCard a={a} onOpen={() => setOpen(a)} /></Item>)}</Stagger></section>)}
      <section><h2 className="mb-3 text-sm font-semibold uppercase tracking-wider text-muted-foreground">Journal des agents</h2><LogPanel logs={logs} /></section></div>}
    <Dialog open={!!open} onOpenChange={(o) => !o && setOpen(null)}>{open && <DialogContent title={`Contrôle : ${open.name}`} description="Vérifications réelles effectuées par le Quality Supervisor"><ReviewView review={open.result?.review} /></DialogContent>}</Dialog></div>);
}
