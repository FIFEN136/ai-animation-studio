import * as D from "@radix-ui/react-dialog"; import { X } from "lucide-react"; import { cn } from "@/lib/utils";
export const Dialog = D.Root;
export function DialogContent({ title, description, children, className }: { title: string; description?: string; children: React.ReactNode; className?: string }) {
  return (<D.Portal><D.Overlay className="fixed inset-0 z-50 bg-black/60 backdrop-blur-sm" />
    <D.Content className={cn("fixed left-1/2 top-1/2 z-50 max-h-[85vh] w-[92vw] max-w-2xl -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-lg border border-border bg-card p-6 shadow-2xl", className)}>
      <D.Title className="text-lg font-semibold">{title}</D.Title>{description && <D.Description className="mt-1 text-sm text-muted-foreground">{description}</D.Description>}
      <div className="mt-4">{children}</div><D.Close className="absolute right-4 top-4 rounded p-1 opacity-70 hover:opacity-100" aria-label="Fermer"><X className="size-4" /></D.Close></D.Content></D.Portal>);
}
