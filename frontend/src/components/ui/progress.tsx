import * as P from "@radix-ui/react-progress"; import { cn } from "@/lib/utils";
export const Progress = ({ value = 0, className, indicator }: { value?: number; className?: string; indicator?: string }) => (
  <P.Root value={value} className={cn("relative h-2 w-full overflow-hidden rounded-full bg-secondary", className)}><P.Indicator className={cn("h-full grad-bg transition-all duration-500", indicator)} style={{ width: `${value}%` }} /></P.Root>);
