import * as T from "@radix-ui/react-tabs"; import { cn } from "@/lib/utils";
export const Tabs = T.Root;
export const TabsList = ({ className, ...p }: React.ComponentPropsWithoutRef<typeof T.List>) => <T.List className={cn("inline-flex max-w-full gap-1 overflow-x-auto rounded-lg bg-secondary/60 p-1", className)} {...p} />;
export const TabsTrigger = ({ className, ...p }: React.ComponentPropsWithoutRef<typeof T.Trigger>) => <T.Trigger className={cn("whitespace-nowrap rounded-md px-3 py-1.5 text-sm font-medium text-muted-foreground transition-all data-[state=active]:grad-bg data-[state=active]:text-white data-[state=active]:shadow", className)} {...p} />;
export const TabsContent = ({ className, ...p }: React.ComponentPropsWithoutRef<typeof T.Content>) => <T.Content className={cn("mt-4 focus-visible:outline-none", className)} {...p} />;
