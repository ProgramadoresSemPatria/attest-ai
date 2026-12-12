import Link from "next/link";

import { buttonVariants } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { cn } from "@/lib/utils";

/** The header of the public landing: the wordmark, "Entrar" (from 640 px) and "Criar conta". */
export function PublicHeader() {
  return (
    <header className="border-b border-border">
      <div className="mx-auto flex h-14 w-full max-w-280 items-center gap-3 px-4">
        <Link
          href={ROUTES.HOME}
          className="mr-auto text-base font-semibold tracking-tight focus-visible:rounded-sm focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          attest<span className="text-link">.</span>ai
        </Link>
        <Link
          href={ROUTES.LOGIN}
          className={cn(buttonVariants({ variant: "outline" }), "hidden h-11 px-4 sm:inline-flex sm:h-9")}
        >
          Entrar
        </Link>
        <Link href={ROUTES.SIGNUP} className={cn(buttonVariants(), "h-11 px-4 sm:h-9")}>
          Criar conta
        </Link>
      </div>
    </header>
  );
}
