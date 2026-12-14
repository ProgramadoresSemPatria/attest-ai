import Link from "next/link";

import { ROUTES } from "@/constants/routes";
import { cn } from "@/lib/utils";

/** The product's name, linking home. The size comes from where it is used. */
export function Wordmark({ className }: { className?: string }) {
  return (
    <Link
      href={ROUTES.HOME}
      className={cn(
        "focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        className,
      )}
    >
      <WordmarkText />
    </Link>
  );
}

/** The same mark on paper, without a second link to the private results site's origin. */
export function WordmarkText() {
  return (
    <span className="font-semibold tracking-tight" translate="no">
      attest<span className="text-link">.</span>ai
    </span>
  );
}
