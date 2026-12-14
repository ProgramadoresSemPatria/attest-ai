"use client";

import { redirect } from "next/navigation";

import { AuthCard } from "@/components/auth/authCard";
import { ChangePasswordForm } from "@/components/auth/changePasswordForm";
import { TextLink } from "@/components/common/textLink";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { useSession } from "@/hooks/useSession";

const BACK = <TextLink href={ROUTES.HOME}>Voltar ao painel</TextLink>;

export function ChangePasswordPageClient() {
  const session = useSession();
  if (session.data === null) redirect(ROUTES.LOGIN);

  if (session.isError) {
    return (
      <AuthCard
        title="Trocar senha"
        description="Não foi possível verificar sua sessão. Tente de novo em alguns minutos."
        footer={BACK}
      >
        <Button variant="outline" onClick={() => session.refetch()} className="h-11 sm:h-9">
          Tentar de novo
        </Button>
      </AuthCard>
    );
  }

  if (!session.data) {
    return (
      <AuthCard title="Trocar senha">
        <p role="status" className="text-sm text-muted-foreground">
          Carregando…
        </p>
      </AuthCard>
    );
  }

  // Created through Google or GitHub: there is no current password to ask for (BR-022).
  if (!session.data.hasPassword) {
    return (
      <AuthCard
        title="Sua conta ainda não tem senha"
        description="Você entra com Google ou GitHub. Para criar uma senha, saia da conta e use “Esqueci a senha” na tela de entrada, com o e-mail desta conta."
        footer={BACK}
      />
    );
  }

  return (
    <AuthCard
      title="Trocar senha"
      description="Confirme a senha atual e escolha a nova."
      footer={BACK}
    >
      <ChangePasswordForm />
    </AuthCard>
  );
}
