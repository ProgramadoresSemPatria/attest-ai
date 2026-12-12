import { CircleCheck } from "lucide-react";
import Link from "next/link";

import { TextLink } from "@/components/common/textLink";
import { PublicHeader } from "@/components/landing/publicHeader";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { LANDING_OPEN_TRACKS, TRACK_CHALLENGE_KIND, TRACK_LABELS, TRACKS } from "@/constants/tracks";
import { cn } from "@/lib/utils";

const STEPS = [
  { title: "Escolha uma trilha", body: "Hoje: Data Engineer, com desafio em SQL." },
  { title: "Resolva o desafio", body: "Gerado só para você e escrito no editor do navegador." },
  { title: "Explique suas decisões", body: "Duas ou três perguntas sobre o seu próprio código." },
  { title: "Receba o relatório e o certificado", body: "Notas calculadas pelo servidor, com QR Code para verificação." },
] as const;

/**
 * The public landing for a visitor without a session (`/`). Static: no request, no number, customer or
 * testimonial (none exist). The tracks marked "Em breve" follow D-01; the server still decides at the start.
 */
export function LandingPage() {
  return (
    <>
      <PublicHeader />
      <main className="mx-auto flex w-full max-w-280 flex-1 flex-col px-4">
        <section
          aria-labelledby="landing-title"
          className="grid gap-10 py-10 sm:py-16 lg:grid-cols-[minmax(0,1fr)_minmax(0,28rem)] lg:items-start lg:gap-16"
        >
          <div className="flex flex-col gap-6">
            <h1
              id="landing-title"
              className="text-4xl font-bold tracking-tight text-balance sm:text-5xl lg:text-6xl lg:leading-[1.05]"
            >
              Certificação técnica baseada em evidências.
            </h1>
            <p className="max-w-xl text-base text-pretty text-muted-foreground sm:text-lg">
              Resolva um desafio inédito, execute sua solução no servidor e explique suas decisões numa entrevista
              conduzida por IA. O recrutador confere seu certificado por um link público.
            </p>
            <div className="flex flex-col items-stretch gap-4 sm:flex-row sm:items-center">
              <Link href={ROUTES.SIGNUP} className={cn(buttonVariants(), "h-11 px-5")}>
                Criar conta
              </Link>
              <p className="text-center text-sm text-muted-foreground sm:text-left">
                Já tem conta? <TextLink href={ROUTES.LOGIN}>Entrar</TextLink>
              </p>
            </div>
          </div>

          <section aria-labelledby="how-title" className="rounded-xl bg-card p-6 text-card-foreground">
            <h2 id="how-title" className="text-sm font-medium text-muted-foreground">
              Como funciona
            </h2>
            <ol className="mt-5 flex flex-col">
              {STEPS.map((step, index) => (
                <li key={step.title} className="relative flex gap-4 pb-6 last:pb-0">
                  {index < STEPS.length - 1 && (
                    <span aria-hidden="true" className="absolute top-7 bottom-0 left-3 w-px bg-border" />
                  )}
                  <span
                    aria-hidden="true"
                    className="flex size-6 shrink-0 items-center justify-center rounded-full border border-input font-mono text-xs text-muted-foreground"
                  >
                    {index + 1}
                  </span>
                  <div className="flex flex-col gap-1">
                    <h3 className="text-base font-semibold">{step.title}</h3>
                    <p className="text-sm text-muted-foreground">{step.body}</p>
                  </div>
                </li>
              ))}
            </ol>
          </section>
        </section>

        <section
          aria-labelledby="tracks-title"
          className="grid gap-6 border-t border-border py-10 sm:py-16 lg:grid-cols-[minmax(0,1fr)_minmax(0,34rem)] lg:gap-16"
        >
          <div className="flex flex-col gap-2">
            <h2 id="tracks-title" className="text-2xl font-semibold tracking-tight">
              Trilhas
            </h2>
            <p className="text-sm text-muted-foreground">Uma trilha por avaliação.</p>
          </div>
          <ul className="flex flex-col">
            {TRACKS.map((track) => {
              const open = LANDING_OPEN_TRACKS.has(track);
              return (
                <li key={track} className="flex items-center gap-4 border-b border-border py-4 first:pt-0">
                  <div className="mr-auto flex flex-col gap-0.5">
                    <h3 className={cn("text-lg font-semibold", !open && "text-muted-foreground")}>
                      {TRACK_LABELS[track]}
                    </h3>
                    {open && <p className="text-sm text-muted-foreground">{TRACK_CHALLENGE_KIND[track]}</p>}
                  </div>
                  {open ? (
                    <Link
                      href={ROUTES.SIGNUP}
                      aria-label={`Começar: ${TRACK_LABELS[track]}`}
                      className={cn(buttonVariants({ variant: "outline" }), "h-11 px-4 sm:h-9")}
                    >
                      Começar
                    </Link>
                  ) : (
                    <Badge variant="outline" className="text-muted-foreground">
                      Em breve
                    </Badge>
                  )}
                </li>
              );
            })}
          </ul>
        </section>

        <section
          aria-labelledby="recruiters-title"
          className="grid gap-6 border-t border-border py-10 sm:py-16 lg:grid-cols-[minmax(0,1fr)_minmax(0,34rem)] lg:gap-16"
        >
          <h2 id="recruiters-title" className="text-2xl font-semibold tracking-tight">
            Para recrutadores
          </h2>
          <div className="flex flex-col gap-6 sm:flex-row sm:items-center">
            <p className="text-base text-pretty text-muted-foreground">
              Confira um certificado pelo link ou QR Code que o candidato compartilhou. Não precisa de conta.
            </p>
            {/* An illustration of the verification page's verdict, not a certificate. */}
            <p
              aria-hidden="true"
              className="flex shrink-0 items-center gap-2 rounded-lg bg-card px-4 py-3 text-sm font-medium"
            >
              <CircleCheck className="size-5 text-success" />
              Certificado válido
            </p>
          </div>
        </section>
      </main>
    </>
  );
}
