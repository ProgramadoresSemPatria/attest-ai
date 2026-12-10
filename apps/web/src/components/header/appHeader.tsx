import Link from "next/link";
import type { ReactNode } from "react";

import { AccountMenu } from "@/components/header/accountMenu";
import { ROUTES } from "@/constants/routes";

type AppHeaderProps = {
  /** The centre: the track, the timer and the stepper on the assessment pages. */
  children?: ReactNode;
};

/** The header of every logged-in page: the wordmark, an optional centre and the account menu. */
export function AppHeader({ children }: AppHeaderProps) {
  return (
    <header className="border-b border-border">
      <div className="mx-auto flex h-14 w-full max-w-280 items-center gap-4 px-4">
        <Link
          href={ROUTES.HOME}
          className="text-base font-semibold tracking-tight focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          attest<span className="text-link">.</span>ai
        </Link>
        <div className="flex flex-1 items-center justify-center gap-3">{children}</div>
        <AccountMenu />
      </div>
    </header>
  );
}