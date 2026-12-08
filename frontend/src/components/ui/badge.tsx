import { cva, type VariantProps } from "class-variance-authority"; import { cn } from "@/lib/utils";
const v = cva("inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-medium", { variants: { variant: {
  default: "border-primary/30 bg-primary/15 text-primary", success: "border-success/30 bg-success/15 text-success", warning: "border-warning/30 bg-warning/15 text-warning",
  destructive: "border-destructive/30 bg-destructive/15 text-destructive", muted: "border-border bg-secondary text-muted-foreground" } }, defaultVariants: { variant: "muted" } });
export const Badge = ({ className, variant, ...p }: React.HTMLAttributes<HTMLSpanElement> & VariantProps<typeof v>) => <span className={cn(v({ variant }), className)} {...p} />;
