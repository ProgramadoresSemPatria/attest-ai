import type { ReactNode } from "react";

import { AccountMenu } from "@/components/header/accountMenu";
import { Wordmark } from "@/components/header/wordmark";

type AppHeaderProps = {
  /** The centre: the track, the timer and the stepper on the assessment pages. */
  children?: ReactNode;
  /** The right side: the account menu, or the landing's "Entrar" and "Criar conta". */
  actions?: ReactNode;
};

/** The header of the landing and of every logged-in page: the wordmark, an optional centre and the actions. */
export function AppHeader({ children, actions = <AccountMenu /> }: AppHeaderProps) {
  return (
    <header className="border-b border-border">
      <div className="mx-auto flex h-14 w-full max-w-280 items-center gap-4 px-4">
        <Wordmark className="text-base" />
        <div className="flex min-w-0 flex-1 items-center justify-center gap-3">{children}</div>
        {actions}
      </div>
    </header>
  );
}