import Link from "next/link";
import type { ComponentProps } from "react";

import { cn } from "@/lib/utils";

/** An inline link inside running text: underlined, so it never depends on colour alone. */
export function TextLink({ className, ...props }: ComponentProps<typeof Link>) {
  return (
    <Link
      {...props}
      className={cn(
        "font-medium text-foreground underline underline-offset-4 hover:no-underline focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
        className,
      )}
    />
  );
}
