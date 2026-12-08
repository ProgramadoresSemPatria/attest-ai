"use client";

import { LogOut } from "lucide-react";
import { redirect } from "next/navigation";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { ROUTES } from "@/constants/routes";
import { useLogout } from "@/hooks/useLogout";
import { useSession } from "@/hooks/useSession";
import { getErrorMessage } from "@/utils/errorMessage";

export function HomePageClient() {
  const session = useSession();
  const logout = useLogout();
  const account = session.data;

  // No session (also right after logout, which clears it): go to login.
  if (account === null) redirect(ROUTES.LOGIN);

  function handleLogout() {
    logout.mutate(undefined, {
      onSuccess: () => toast("Você saiu da conta."),
      onError: (error) => toast.error(getErrorMessage(error)),
    });
  }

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
      <div className="flex flex-col gap-4">
        <p className="text-sm">
          Você entrou como <strong className="font-medium wrap-anywhere">{account.email}</strong>
        </p>
        <Button
          variant="outline"
          onClick={handleLogout}
          disabled={logout.isPending}
          aria-busy={logout.isPending || undefined}
          className="h-11 self-start sm:h-9"
        >
          <LogOut aria-hidden />
          Sair
        </Button>
      </div>
    );
  } else {
    content = (
      <p role="status" className="text-sm text-muted-foreground">
        Carregando…
      </p>
    );
  }

  return (
    <main className="flex flex-1 flex-col items-center px-4 py-10 sm:justify-center sm:py-16">
      <div className="flex w-full max-w-sm flex-col gap-6">
        <h1 className="text-center text-xl font-semibold tracking-tight">attest.ai</h1>
        <Card>
          <CardContent>{content}</CardContent>
        </Card>
      </div>
    </main>
  );
}
