import Link from "next/link";

import { TextLink } from "@/components/common/textLink";
import { AppHeader } from "@/components/header/appHeader";
import { PrivacyPolicyContent } from "@/components/privacy/privacyPolicyContent";
import { buttonVariants } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { cn } from "@/lib/utils";

/**
 * The public `/privacy` page. Like the landing page, it reads no session and calls no API, so anyone — candidate
 * or recruiter — can read it even when FastAPI or Redis is unavailable.
 */
export function PrivacyPolicyView() {
  return (
    <>
      <AppHeader
        actions={
          <nav aria-label="Conta" className="flex items-center gap-1 sm:gap-2">
            <Link href={ROUTES.LOGIN} className={cn(buttonVariants({ variant: "ghost" }), "h-11 px-3 sm:h-9")}>
              Entrar
            </Link>
            <Link href={ROUTES.SIGNUP} className={cn(buttonVariants({ variant: "outline" }), "h-11 px-3 sm:h-9")}>
              Criar conta
            </Link>
          </nav>
        }
      />
      <main aria-labelledby="privacy-page-title" className="mx-auto flex w-full max-w-180 flex-1 flex-col gap-8 px-4 py-10 sm:py-14">
        <h1 id="privacy-page-title" className="text-2xl font-semibold tracking-tight text-balance sm:text-3xl">
          Política de privacidade
        </h1>
        <PrivacyPolicyContent />
      </main>
      <footer className="border-t border-border">
        <div className="mx-auto flex w-full max-w-180 items-center justify-between gap-4 px-4 py-6 text-sm text-muted-foreground">
          <span>attest.ai</span>
          <TextLink href={ROUTES.HOME} className="inline-block py-2">
            Voltar ao início
          </TextLink>
        </div>
      </footer>
    </>
  );
}
