import {
  ArrowRight,
  Database,
  FileCheck,
  ListChecks,
  type LucideIcon,
  MessageSquareText,
  QrCode,
  SquareTerminal,
} from "lucide-react";
import Link from "next/link";

import { TextLink } from "@/components/common/textLink";
import { AppHeader } from "@/components/header/appHeader";
import { CodeQuestion } from "@/components/landing/codeQuestion";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { TRACK_LABELS } from "@/constants/tracks";
import { cn } from "@/lib/utils";

/** The 60 minutes are the default of BR-017 (`CHALLENGE_MINUTES` in the API): change them together. */
const STEPS: ReadonlyArray<{ icon: LucideIcon; title: string; text: string }> = [
  {
    icon: ListChecks,
    title: "Escolha uma trilha",
    text: "Cada avaliação certifica uma trilha e tem um desafio novo.",
  },
  {
    icon: SquareTerminal,
    title: "Resolva o desafio",
    text: "São 60 minutos. Sem assistentes de IA, busca na web ou outras abas; só a documentação aberta dentro da prova.",
  },
  {
    icon: MessageSquareText,
    title: "Explique suas decisões",
    text: "A entrevista tem 2 ou 3 perguntas e fica fora do tempo do desafio.",
  },
  {
    icon: FileCheck,
    title: "Receba o relatório e o certificado",
    text: "O relatório traz três notas e o feedback. O certificado sai para quem é aprovado.",
  },
];

/** Closed until the API's configuration opens them (BR-001). */
const TRACKS_COMING_SOON = [TRACK_LABELS.ai_engineer, TRACK_LABELS.full_stack_engineer];

/** The logged-out `/`. It asks nothing of the session or the API, so it opens even when they are down. */
export function LandingPage() {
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
      <main className="flex-1">
        <section className="mx-auto grid w-full max-w-280 items-center gap-12 px-4 py-14 sm:py-20 lg:grid-cols-[minmax(0,1fr)_minmax(0,30rem)] lg:gap-16 lg:py-24">
          <div>
            <h1 className="max-w-xl text-3xl leading-tight font-semibold tracking-tight text-balance sm:text-4xl">
              Certificação técnica baseada em evidências.
            </h1>
            <p className="mt-5 max-w-xl text-base leading-relaxed text-pretty text-muted-foreground sm:text-lg">
              Resolva um desafio inédito, execute sua solução no servidor e explique suas decisões numa entrevista
              conduzida por IA. O recrutador confere seu certificado por um link público.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-x-5 gap-y-3">
              <Link href={ROUTES.SIGNUP} className={cn(buttonVariants(), "h-12 px-5 text-base")}>
                Criar conta
                <ArrowRight aria-hidden />
              </Link>
              <p className="text-sm text-muted-foreground">
                Já tem conta?{" "}
                <TextLink href={ROUTES.LOGIN} className="inline-block py-3">
                  Entrar
                </TextLink>
              </p>
            </div>
          </div>
          <CodeQuestion />
        </section>

        <section aria-labelledby="steps-title" className="border-y border-border bg-card/50">
          <div className="mx-auto w-full max-w-280 px-4 py-14">
            <h2 id="steps-title" className="text-xl font-semibold tracking-tight">
              Como funciona
            </h2>
            <ol className="mt-8 grid gap-8 sm:grid-cols-2 lg:grid-cols-4">
              {STEPS.map(({ icon: Icon, title, text }, index) => (
                <li key={title} className="flex items-start gap-3">
                  <Icon aria-hidden className="mt-0.5 size-5 shrink-0 text-link" />
                  <div>
                    <h3 className="font-medium text-balance">
                      {index + 1}. {title}
                    </h3>
                    <p className="mt-1.5 text-sm leading-relaxed text-pretty text-muted-foreground">{text}</p>
                  </div>
                </li>
              ))}
            </ol>
          </div>
        </section>

        <section aria-labelledby="tracks-title" className="mx-auto w-full max-w-280 px-4 py-16">
          <h2 id="tracks-title" className="text-xl font-semibold tracking-tight">
            Trilhas
          </h2>
          <div className="mt-6 grid items-stretch gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:gap-12">
            <div className="flex items-start gap-4 rounded-xl border border-border bg-card p-6">
              <Database aria-hidden className="mt-0.5 size-6 shrink-0 text-link" />
              <div>
                <h3 className="text-lg font-medium">{TRACK_LABELS.data_engineer}</h3>
                <p className="mt-1.5 leading-relaxed text-pretty text-muted-foreground">
                  Desafio em SQL: um cenário em duas partes, com tabelas e dados próprios, resolvido no editor do
                  navegador.
                </p>
              </div>
            </div>
            <ul className="flex flex-col justify-center divide-y divide-border">
              {TRACKS_COMING_SOON.map((label) => (
                <li key={label} className="flex items-center justify-between gap-4 py-4">
                  <span className="text-muted-foreground">{label}</span>
                  <Badge variant="secondary">Em breve</Badge>
                </li>
              ))}
            </ul>
          </div>
        </section>

        <section aria-labelledby="recruiters-title" className="border-t border-border">
          <div className="mx-auto flex w-full max-w-280 items-start gap-4 px-4 py-14">
            <QrCode aria-hidden className="mt-0.5 size-6 shrink-0 text-link" />
            <div>
              <h2 id="recruiters-title" className="text-xl font-semibold tracking-tight">
                Para recrutadores
              </h2>
              <p className="mt-2 max-w-2xl leading-relaxed text-pretty text-muted-foreground">
                Confira um certificado pelo link ou QR Code que o candidato compartilhou, sem criar conta. A página
                mostra o certificado com nome, trilha, data de emissão, identificador, QR Code e se o certificado é
                válido. As notas ficam apenas no relatório do candidato.
              </p>
            </div>
          </div>
        </section>
      </main>
      <footer className="border-t border-border">
        <div className="mx-auto flex w-full max-w-280 items-center px-4 py-6 text-sm">
          <TextLink href={ROUTES.PRIVACY} className="inline-block py-2">
            Política de privacidade
          </TextLink>
        </div>
      </footer>
    </>
  );
}
