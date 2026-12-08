import { NavLink, Outlet, useNavigate, useLocation } from "react-router-dom"; import { AnimatePresence, motion } from "framer-motion";
import { LayoutDashboard, FolderKanban, Clapperboard, Wand2, Bot, Library, Settings, Bell, LogOut, Film, X, CheckCircle2 } from "lucide-react";
import * as Dd from "@radix-ui/react-dialog"; import { useStore } from "@/lib/store"; import { useCurrentId, useProjectLive, useProject } from "@/lib/hooks"; import { cn, fmtDate } from "@/lib/utils";
import { Button } from "@/components/ui/button"; import { StatusBadge } from "./Common"; import { useEffect, useState } from "react";

const NAV = [{ to: "/", label: "Dashboard", icon: LayoutDashboard, end: true }, { to: "/projects", label: "Mes projets", icon: FolderKanban }, { to: "/create", label: "Créer une vidéo", icon: Wand2 },
  { to: "/studio", label: "Studio IA", icon: Clapperboard, cur: true }, { to: "/agents", label: "Agents IA", icon: Bot, cur: true }, { to: "/library", label: "Bibliothèque", icon: Library }, { to: "/settings", label: "Paramètres", icon: Settings }];

export function AppShell() {
  const { user, setAuth, notifs, readAll, toasts, dismiss } = useStore(); const nav = useNavigate(); const id = useCurrentId(); useProjectLive(id); const { data: proj, error: projErr } = useProject(id); useEffect(() => { if ((projErr as any)?.status === 404) { useStore.getState().setCurrent(null); nav("/", { replace: true }); } }, [projErr, nav]); const [bell, setBell] = useState(false); const loc = useLocation();
  const unread = notifs.filter((n) => !n.read).length;
  return (
    <div className="flex min-h-screen flex-col">
      <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-border bg-background/80 px-4 backdrop-blur">
        <div className="flex items-center gap-2.5"><div className="grad-bg grid size-8 place-items-center rounded-lg"><Film className="size-4 text-white" /></div><span className="text-lg font-bold tracking-tight">AI <span className="grad-text">Studio</span></span></div>
        <div className="flex items-center gap-2">
          {proj && <button onClick={() => nav(`/studio/${proj.id}`)} className="hidden items-center gap-2 rounded-md border border-border bg-secondary/40 px-3 py-1.5 text-sm hover:bg-secondary sm:flex"><span className="max-w-[180px] truncate">{proj.name}</span><StatusBadge status={proj.status} /></button>}
          <Dd.Root open={bell} onOpenChange={(o) => { setBell(o); if (!o) readAll(); }}>
            <Dd.Trigger asChild><Button variant="ghost" size="icon" aria-label="Notifications" className="relative"><Bell />{unread > 0 && <span className="absolute right-1 top-1 grid size-4 place-items-center rounded-full bg-accent text-[10px] font-bold text-white">{unread}</span>}</Button></Dd.Trigger>
            <Dd.Portal><Dd.Overlay className="fixed inset-0 z-40" /><Dd.Content className="fixed right-4 top-14 z-50 w-80 rounded-lg border border-border bg-card p-3 shadow-2xl"><Dd.Title className="mb-2 text-sm font-semibold">Notifications</Dd.Title>
              <Dd.Description className="sr-only">Dernières notifications</Dd.Description>
              {notifs.length === 0 ? <p className="p-3 text-sm text-muted-foreground">Rien de nouveau.</p> : <ul className="max-h-72 space-y-1 overflow-y-auto">{notifs.map((n) => <li key={n.id}><button onClick={() => { setBell(false); n.project && nav(`/studio/${n.project}`); }} className="w-full rounded-md p-2 text-left text-sm hover:bg-secondary"><div>{n.text}</div><div className="text-xs text-muted-foreground">{new Date(n.ts).toLocaleTimeString("fr-FR")}</div></button></li>)}</ul>}</Dd.Content></Dd.Portal>
          </Dd.Root>
          <div className="flex items-center gap-2 rounded-full border border-border bg-secondary/40 py-1 pl-1 pr-3"><div className="grad-bg grid size-7 place-items-center rounded-full text-xs font-bold text-white">{(user?.name || "?").slice(0, 1).toUpperCase()}</div><span className="hidden text-sm sm:block">{user?.name}</span></div>
          <Button variant="ghost" size="icon" aria-label="Se déconnecter" onClick={() => { setAuth(null, null); nav("/login"); }}><LogOut /></Button>
        </div>
      </header>
      <div className="flex flex-1">
        <aside className="sticky top-14 hidden h-[calc(100vh-3.5rem)] w-56 shrink-0 flex-col gap-1 border-r border-border p-3 md:flex">
          {NAV.map((n) => <NavLink key={n.to} to={n.cur && id ? `${n.to}/${id}` : n.to} end={n.end} className={({ isActive }) => cn("flex items-center gap-3 rounded-md px-3 py-2 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground", (isActive || (n.cur && loc.pathname.startsWith(n.to))) && "grad-bg !text-white shadow-lg shadow-primary/20")}><n.icon className="size-4" />{n.label}</NavLink>)}
        </aside>
        <main className="min-w-0 flex-1 px-4 py-6 pb-24 sm:px-8 md:pb-6">
          <AnimatePresence mode="wait"><motion.div key={loc.pathname.split("/")[1]} initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: .2 }}><Outlet /></motion.div></AnimatePresence>
        </main>
      </div>
      <nav className="fixed inset-x-0 bottom-0 z-30 flex justify-around border-t border-border bg-background/95 py-1.5 backdrop-blur md:hidden">
        {NAV.filter((n) => ["/", "/projects", "/create", "/studio", "/library"].includes(n.to)).map((n) => <NavLink key={n.to} to={n.cur && id ? `${n.to}/${id}` : n.to} end={n.end} className={({ isActive }) => cn("flex flex-col items-center gap-0.5 px-2 py-1 text-[11px] text-muted-foreground", isActive && "text-primary")}><n.icon className="size-5" />{n.label.split(" ")[0]}</NavLink>)}
      </nav>
      <footer className="hidden border-t border-border py-2 text-center text-xs tracking-widest text-muted-foreground md:block">AI ANIMATION STUDIO</footer>
      <div className="pointer-events-none fixed bottom-20 right-4 z-[60] flex w-80 max-w-[90vw] flex-col gap-2 md:bottom-6">
        <AnimatePresence>{toasts.map((t) => <motion.div key={t.id} layout initial={{ opacity: 0, x: 40 }} animate={{ opacity: 1, x: 0 }} exit={{ opacity: 0, x: 40 }} className={cn("pointer-events-auto flex items-start gap-2 rounded-lg border p-3 text-sm shadow-xl backdrop-blur", t.kind === "error" ? "border-destructive/40 bg-destructive/20" : t.kind === "success" ? "border-success/40 bg-success/20" : "border-border bg-card")}>
          {t.kind === "success" && <CheckCircle2 className="mt-0.5 size-4 text-success" />}<span className="flex-1">{t.text}</span><button onClick={() => dismiss(t.id)} aria-label="Fermer"><X className="size-4 opacity-60" /></button></motion.div>)}</AnimatePresence>
      </div>
    </div>
  );
}
