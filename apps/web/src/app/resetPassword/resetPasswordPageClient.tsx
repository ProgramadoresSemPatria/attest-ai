"use client";

import { redirect } from "next/navigation";

import { AuthCard } from "@/components/auth/authCard";
import { ResetPasswordForm } from "@/components/auth/resetPasswordForm";
import { SentCodeNotice } from "@/components/auth/sentCodeNotice";
import { ROUTES } from "@/constants/routes";
import { usePendingEmail } from "@/hooks/usePendingEmail";
import { useSession } from "@/hooks/useSession";

export function ResetPasswordPageClient() {
  const pendingEmail = usePendingEmail();
  const { data: account } = useSession();
  if (account) redirect(ROUTES.HOME);

  return (
    <AuthCard
      title="Criar nova senha"
      description={
        <SentCodeNotice
          pendingEmail={pendingEmail}
          flow="reset"
          withoutEmail="Informe o e-mail da conta, o código que enviamos e a nova senha."
        />
      }
    >
      <ResetPasswordForm pendingEmail={pendingEmail} />
    </AuthCard>
  );
}
