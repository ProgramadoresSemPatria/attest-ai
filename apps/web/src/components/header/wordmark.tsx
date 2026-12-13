import Link from "next/link";

import { ROUTES } from "@/constants/routes";
import { cn } from "@/lib/utils";

/** The product's name, linking home. The size comes from where it is used. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <Link
      href={ROUTES.HOME}
      className={cn(
        "font-semibold tracking-tight focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        className,
      )}
    >
      attest<span className="text-link">.</span>ai
    </Link>
  );
}
