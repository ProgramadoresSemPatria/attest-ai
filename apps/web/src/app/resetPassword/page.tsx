import type { Metadata } from "next";

import { ResetPasswordPageClient } from "./resetPasswordPageClient";

export const metadata: Metadata = { title: "Criar nova senha" };

export default function ResetPasswordPage() {
  return <ResetPasswordPageClient />;
}
