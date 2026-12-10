"use client";

import { redirect } from "next/navigation";

import { AuthCard } from "@/components/auth/authCard";
import { ProviderButtons } from "@/components/auth/providerButtons";
import { SignupForm } from "@/components/auth/signupForm";
import { TextLink } from "@/components/common/textLink";
import { ROUTES } from "@/constants/routes";
import { useSession } from "@/hooks/useSession";

export function SignupPageClient() {
  const { data: account } = useSession();
  if (account) redirect(ROUTES.HOME);

  return (
    <AuthCard
      title="Criar conta"
      description="Depois de criar a conta, confirme o e-mail com o código de verificação que vamos enviar."
      footer={
        <>
          Já tem conta? <TextLink href={ROUTES.LOGIN}>Entrar</TextLink>
        </>
      }
    >
      <ProviderButtons />
      <SignupForm />
    </AuthCard>
  );
}
