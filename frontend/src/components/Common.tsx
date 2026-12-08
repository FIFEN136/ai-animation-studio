import { motion } from "framer-motion"; import { Badge } from "@/components/ui/badge"; import { cn } from "@/lib/utils"; import { STATUS_LABEL } from "@/lib/types";
import { Loader2, CheckCircle2, AlertTriangle, Clock, Hand, XCircle } from "lucide-react";
export function StatusBadge({ status }: { status: string }) {
  const m: Record<string, [any, any]> = { done: ["success", <CheckCircle2 className="size-3" />], running: ["default", <Loader2 className="size-3 animate-spin" />], awaiting: ["warning", <Hand className="size-3" />], review: ["warning", <Hand className="size-3" />],
    error: ["destructive", <XCircle className="size-3" />], interrupted: ["destructive", <AlertTriangle className="size-3" />], waiting: ["muted", <Clock className="size-3" />], draft: ["muted", <Clock className="size-3" />] };
  const [v, icon] = m[status] || ["muted", null]; return <Badge variant={v}>{icon}{STATUS_LABEL[status] || status}</Badge>;
}
export const PageHeader = ({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: React.ReactNode }) => (
  <div className="mb-6 flex flex-wrap items-end justify-between gap-3"><div><h1 className="text-2xl font-bold tracking-tight sm:text-3xl">{title}</h1>{subtitle && <p className="mt-1 text-sm text-muted-foreground">{subtitle}</p>}</div><div className="flex flex-wrap gap-2">{actions}</div></div>);
export const Stagger = ({ children, className }: { children: React.ReactNode; className?: string }) => <motion.div className={className} initial="h" animate="s" variants={{ h: {}, s: { transition: { staggerChildren: .05 } } }}>{children}</motion.div>;
export const Item = ({ children, className }: { children: React.ReactNode; className?: string }) => <motion.div className={className} variants={{ h: { opacity: 0, y: 10 }, s: { opacity: 1, y: 0 } }}>{children}</motion.div>;
export const Empty = ({ icon, title, text, action }: { icon: React.ReactNode; title: string; text: string; action?: React.ReactNode }) => (
  <div className="flex flex-col items-center gap-3 rounded-lg border border-dashed border-border p-10 text-center"><div className="grad-bg grid size-12 place-items-center rounded-full text-white">{icon}</div><div className="text-lg font-semibold">{title}</div><p className="max-w-md text-sm text-muted-foreground">{text}</p>{action}</div>);
export const Spinner = ({ className }: { className?: string }) => <Loader2 className={cn("size-5 animate-spin text-primary", className)} />;
