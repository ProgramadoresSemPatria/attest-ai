import { Loader2 } from "lucide-react";

import { Skeleton } from "@/components/ui/skeleton";

/** Holds the question's place while the server prepares it. */
export function InterviewSkeleton() {
  return (
    <main aria-busy="true" className="mx-auto flex w-full max-w-180 flex-col gap-4 px-4 py-8">
      <p className="flex items-center gap-2 text-sm text-muted-foreground">
        <Loader2 className="size-4 animate-spin" aria-hidden />
        Preparando a próxima pergunta...
      </p>
      <Skeleton className="h-12 w-full" />
      <Skeleton className="h-6 w-3/4" />
      <Skeleton className="h-32 w-full" />
    </main>
  );
}