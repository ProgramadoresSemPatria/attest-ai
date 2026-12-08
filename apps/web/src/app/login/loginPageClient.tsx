"use client";

import { redirect } from "next/navigation";

import { AuthCard } from "@/components/auth/authCard";
import { LoginForm } from "@/components/auth/loginForm";
import { TextLink } from "@/components/common/textLink";
import { ROUTES } from "@/constants/routes";
import { useSession } from "@/hooks/useSession";

export function LoginPageClient() {
  // Already logged in, or just logged in by this form: go home.
  const { data: account } = useSession();
  if (account) redirect(ROUTES.HOME);

  return (
    <AuthCard
      title="Entrar"
      footer={
        <>
          Não tem conta? <TextLink href={ROUTES.SIGNUP}>Criar conta</TextLink>
        </>
      }
    >
      <LoginForm />
    </AuthCard>
  );
}
