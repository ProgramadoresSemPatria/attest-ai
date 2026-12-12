import { Skeleton } from "@/components/ui/skeleton";

/** Holds the challenge layout while it loads, so nothing jumps when it arrives. */
export function ChallengeSkeleton() {
  return (
    <div aria-busy="true" className="grid flex-1 gap-6 p-4 lg:grid-cols-2 lg:p-6">
      <div className="flex flex-col gap-3">
        <Skeleton className="h-4 w-24" />
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-4 w-24" />
        <Skeleton className="h-48 w-full" />
      </div>
      <Skeleton className="min-h-80 w-full" />
    </div>
  );
}