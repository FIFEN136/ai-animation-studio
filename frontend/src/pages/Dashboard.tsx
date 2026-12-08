import { Link } from "react-router-dom"; import { Sparkles, Film, Loader2, AlertTriangle, FolderKanban, Hand } from "lucide-react"; import { useStats } from "@/lib/hooks"; import { useStore } from "@/lib/store";
import { Button } from "@/components/ui/button"; import { Card } from "@/components/ui/card"; import { Empty, PageHeader, Spinner, Stagger, Item } from "@/components/Common"; import { ProjectCard } from "@/components/ProjectCard";
export default function Dashboard() {
  const { data, isLoading } = useStats(); const user = useStore((s) => s.user);
  const tiles = [{ label: "Projets", v: data?.total, icon: FolderKanban, c: "text-primary" }, { label: "Vidéos terminées", v: data?.done, icon: Film, c: "text-success" }, { label: "Générations en cours", v: (data?.running ?? 0) + (data?.awaiting ?? 0), icon: Loader2, c: "text-accent" }, { label: "En erreur", v: data?.errors, icon: AlertTriangle, c: "text-destructive" }];
  return (<div>
    <Card className="mb-6 overflow-hidden p-6 sm:p-8"><div className="flex flex-wrap items-center justify-between gap-4"><div><p className="text-sm text-muted-foreground">Bienvenue, {user?.name}</p>
      <h1 className="mt-1 text-2xl font-bold tracking-tight sm:text-4xl">Votre studio de <span className="grad-text">production vidéo IA</span></h1><p className="mt-2 max-w-xl text-sm text-muted-foreground">Décrivez une histoire en quelques phrases : douze agents spécialisés écrivent, dessinent, filment, doublent et montent votre animation.</p></div>
      <Button asChild size="lg"><Link to="/create"><Sparkles /> Créer une vidéo</Link></Button></div></Card>
    {isLoading ? <div className="grid place-items-center p-10"><Spinner /></div> : <>
      <Stagger className="mb-8 grid grid-cols-2 gap-4 lg:grid-cols-4">{tiles.map((t) => <Item key={t.label}><Card className="p-5" data-testid={`stat-${t.label}`}><div className="flex items-center justify-between"><span className="text-sm text-muted-foreground">{t.label}</span><t.icon className={`size-5 ${t.c}`} /></div><div className="mt-2 text-3xl font-bold tabular-nums">{t.v ?? 0}</div></Card></Item>)}</Stagger>
      {(data?.awaiting ?? 0) > 0 && <Card className="mb-6 flex items-center gap-3 border-warning/40 p-4"><Hand className="size-5 text-warning" /><span className="text-sm">{data!.awaiting} projet(s) attendent votre validation.</span></Card>}
      <div className="mb-3 flex items-center justify-between"><h2 className="text-lg font-semibold">Projets récents</h2><Link to="/projects" className="text-sm text-primary hover:underline">Tout voir</Link></div>
      {data?.recent.length ? <Stagger className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{data.recent.map((p) => <Item key={p.id}><ProjectCard p={p} /></Item>)}</Stagger>
        : <Empty icon={<Sparkles />} title="Aucun projet pour le moment" text="Créez votre première vidéo : donnez un titre, racontez l'histoire, choisissez le style." action={<Button asChild><Link to="/create">Créer une vidéo</Link></Button>} />}</>}
  </div>);
}
