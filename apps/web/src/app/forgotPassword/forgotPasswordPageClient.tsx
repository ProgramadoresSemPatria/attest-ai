"use client";

import { redirect } from "next/navigation";

import { AuthCard } from "@/components/auth/authCard";
import { ForgotPasswordForm } from "@/components/auth/forgotPasswordForm";
import { TextLink } from "@/components/common/textLink";
import { ROUTES } from "@/constants/routes";
import { useSession } from "@/hooks/useSession";

export function ForgotPasswordPageClient() {
  const { data: account } = useSession();
  if (account) redirect(ROUTES.HOME);

  return (
    <AuthCard
      title="Recuperar senha"
      description="Informe o e-mail da sua conta. Enviaremos um código para você criar uma nova senha."
      footer={<TextLink href={ROUTES.LOGIN}>Voltar para entrar</TextLink>}
    >
      <ForgotPasswordForm />
    </AuthCard>
  );
}
