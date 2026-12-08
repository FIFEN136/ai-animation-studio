import { useState } from "react"; import { motion } from "framer-motion"; import { Film } from "lucide-react"; import { api } from "@/lib/api"; import { useStore } from "@/lib/store";
import { Button } from "@/components/ui/button"; import { Input } from "@/components/ui/input"; import { Label } from "@/components/ui/label"; import { Card } from "@/components/ui/card";
export default function Login() {
  const setAuth = useStore((s) => s.setAuth); const [mode, setMode] = useState<"login" | "register">("login"); const [email, setEmail] = useState(""); const [password, setPassword] = useState(""); const [name, setName] = useState(""); const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try { const r = await api(`/auth/${mode}`, { body: { email, password, name }, silent: true }); setAuth(r.token, r.user); } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (<div className="grid min-h-screen place-items-center p-4"><motion.div initial={{ opacity: 0, y: 16 }} animate={{ opacity: 1, y: 0 }} className="w-full max-w-md">
    <div className="mb-6 flex flex-col items-center gap-3 text-center"><div className="grad-bg grid size-14 place-items-center rounded-2xl shadow-xl shadow-primary/30"><Film className="size-7 text-white" /></div>
      <h1 className="text-3xl font-bold tracking-tight">AI <span className="grad-text">Animation Studio</span></h1><p className="text-sm text-muted-foreground">Décrivez votre histoire, les agents IA fabriquent la vidéo.</p></div>
    <Card className="p-6"><form onSubmit={submit} className="space-y-4">
      {mode === "register" && <div className="space-y-1.5"><Label htmlFor="name">Nom</Label><Input id="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="Votre prénom" /></div>}
      <div className="space-y-1.5"><Label htmlFor="email">E-mail</Label><Input id="email" type="email" required value={email} onChange={(e) => setEmail(e.target.value)} placeholder="vous@exemple.com" autoComplete="email" /></div>
      <div className="space-y-1.5"><Label htmlFor="password">Mot de passe</Label><Input id="password" type="password" required minLength={6} value={password} onChange={(e) => setPassword(e.target.value)} autoComplete={mode === "login" ? "current-password" : "new-password"} /></div>
      {err && <p role="alert" className="rounded-md border border-destructive/40 bg-destructive/15 p-2 text-sm">{err}</p>}
      <Button className="w-full" disabled={busy} type="submit">{busy ? "Patientez…" : mode === "login" ? "Se connecter" : "Créer mon compte"}</Button>
      <button type="button" className="w-full text-center text-sm text-muted-foreground hover:text-foreground" onClick={() => { setMode(mode === "login" ? "register" : "login"); setErr(""); }}>{mode === "login" ? "Pas de compte ? Créer un compte" : "Déjà inscrit ? Se connecter"}</button>
    </form></Card></motion.div></div>);
}
