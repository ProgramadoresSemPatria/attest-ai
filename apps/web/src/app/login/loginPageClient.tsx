"use client";

import { redirect } from "next/navigation";
import { Suspense } from "react";

import { AuthCard } from "@/components/auth/authCard";
import { LoginForm } from "@/components/auth/loginForm";
import { ProviderButtons } from "@/components/auth/providerButtons";
import { ProviderLoginError } from "@/components/auth/providerLoginError";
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
      {/* The error query is read in the browser only: the rest of the page stays prerendered. */}
      <Suspense fallback={null}>
        <ProviderLoginError />
      </Suspense>
      <ProviderButtons />
      <LoginForm />
    </AuthCard>
  );
}
