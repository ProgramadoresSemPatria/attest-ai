import { Skeleton } from "@/components/ui/skeleton";
import { RESULTS_COPY } from "@/constants/assessmentResults";

/** Holds the results layout while the assessment loads, so nothing jumps when it arrives. */
export function ResultsSkeleton() {
  return (
    <main aria-busy="true" className="mx-auto flex w-full max-w-3xl flex-1 flex-col gap-8 px-4 py-10">
      <p role="status" className="sr-only">
        {RESULTS_COPY.loading}
      </p>
      <div className="flex flex-col gap-2">
        <Skeleton className="h-7 w-64" />
        <Skeleton className="h-4 w-40" />
      </div>
      <div className="grid gap-5 sm:grid-cols-3 sm:gap-8">
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
        <Skeleton className="h-16 w-full" />
      </div>
      <Skeleton className="h-48 w-full" />
    </main>
  );
}
