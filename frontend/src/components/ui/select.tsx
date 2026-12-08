import * as S from "@radix-ui/react-select"; import { Check, ChevronDown } from "lucide-react"; import { cn } from "@/lib/utils";
export function Select({ value, onValueChange, options, id, className }: { value: string; onValueChange: (v: string) => void; options: { value: string; label: string }[]; id?: string; className?: string }) {
  return (<S.Root value={value} onValueChange={onValueChange}>
    <S.Trigger id={id} className={cn("flex h-10 w-full items-center justify-between rounded-md border border-input bg-secondary/40 px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring", className)}><S.Value /><S.Icon><ChevronDown className="size-4 opacity-60" /></S.Icon></S.Trigger>
    <S.Portal><S.Content position="popper" sideOffset={4} className="z-50 min-w-[var(--radix-select-trigger-width)] overflow-hidden rounded-md border border-border bg-card shadow-xl"><S.Viewport className="p-1">
      {options.map((o) => <S.Item key={o.value} value={o.value} className="relative flex cursor-pointer select-none items-center rounded-sm py-2 pl-8 pr-3 text-sm outline-none data-[highlighted]:bg-secondary">
        <S.ItemIndicator className="absolute left-2"><Check className="size-4" /></S.ItemIndicator><S.ItemText>{o.label}</S.ItemText></S.Item>)}</S.Viewport></S.Content></S.Portal></S.Root>);
}
