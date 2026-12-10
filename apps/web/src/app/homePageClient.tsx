"use client";

import { redirect } from "next/navigation";

import { AppHeader } from "@/components/header/appHeader";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ROUTES } from "@/constants/routes";
import { useSession } from "@/hooks/useSession";

export function HomePageClient() {
  const session = useSession();
  const account = session.data;

  // No session (also right after logout, which clears it): go to login.
  if (account === null) redirect(ROUTES.LOGIN);

  let content;
  if (session.isError) {
    // Fail closed: an unanswered session check never counts as logged in.
    content = (
      <div className="flex flex-col items-start gap-3">
        <p className="text-sm">Não foi possível verificar sua sessão. Tente de novo em alguns minutos.</p>
        <Button variant="outline" onClick={() => session.refetch()} className="h-11 sm:h-9">
          Tentar de novo
        </Button>
      </div>
    );
  } else if (account) {
    content = (
      <p className="text-sm">
        Você entrou como <strong className="font-medium wrap-anywhere">{account.email}</strong>
      </p>
    );
  } else {
    content = (
      <p role="status" className="text-sm text-muted-foreground">
        Carregando…
      </p>
    );
  }

  return (
    <>
      <AppHeader />
      <main className="flex flex-1 flex-col items-center px-4 py-10 sm:justify-center sm:py-16">
        <div className="flex w-full max-w-sm flex-col gap-6">
          <h1 className="text-center text-xl font-semibold tracking-tight">Painel</h1>
          <Card>
            <CardContent>{content}</CardContent>
          </Card>
        </div>
      </main>
    </>
  );
}
