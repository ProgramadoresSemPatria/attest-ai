import { Skeleton } from "@/components/ui/skeleton";
import { RESULTS_COPY } from "@/constants/assessmentResults";

/** Holds the report layout while the assessment loads, so nothing jumps when it arrives. */
export function ReportSkeleton() {
  return (
    <main aria-busy="true" className="mx-auto flex w-full max-w-180 flex-1 flex-col gap-8 px-4 py-8">
      <p role="status" className="sr-only">
        {RESULTS_COPY.loading}
      </p>
      <div className="flex items-start justify-between gap-4">
        <div className="flex flex-col gap-2">
          <Skeleton className="h-6 w-64" />
          <Skeleton className="h-4 w-40" />
        </div>
        <Skeleton className="h-5 w-20" />
      </div>
      <div className="flex flex-col gap-4">
        <Skeleton className="h-6 w-full" />
        <Skeleton className="h-6 w-full" />
        <Skeleton className="h-6 w-full" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-28 w-full" />
        <Skeleton className="h-28 w-full" />
      </div>
    </main>
  );
}
