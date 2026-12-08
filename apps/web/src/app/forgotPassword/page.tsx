import type { Metadata } from "next";

import { ForgotPasswordPageClient } from "./forgotPasswordPageClient";

export const metadata: Metadata = { title: "Recuperar senha" };

export default function ForgotPasswordPage() {
  return <ForgotPasswordPageClient />;
}
