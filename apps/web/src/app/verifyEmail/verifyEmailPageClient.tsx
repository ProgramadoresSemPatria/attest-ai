"use client";

import { redirect } from "next/navigation";

import { AuthCard } from "@/components/auth/authCard";
import { SentCodeNotice } from "@/components/auth/sentCodeNotice";
import { VerifyEmailForm } from "@/components/auth/verifyEmailForm";
import { ROUTES } from "@/constants/routes";
import { usePendingEmail } from "@/hooks/usePendingEmail";
import { useSession } from "@/hooks/useSession";

export function VerifyEmailPageClient() {
  const pendingEmail = usePendingEmail();
  // Already logged in, or just confirmed by this form (which opens a session): go home.
  const { data: account } = useSession();
  if (account) redirect(ROUTES.HOME);

  return (
    <AuthCard
      title="Confirme seu e-mail"
      description={
        <SentCodeNotice
          pendingEmail={pendingEmail}
          flow="verify"
          withoutEmail="Informe o e-mail da conta e o código de verificação que enviamos."
        />
      }
    >
      <VerifyEmailForm pendingEmail={pendingEmail} />
    </AuthCard>
  );
}
