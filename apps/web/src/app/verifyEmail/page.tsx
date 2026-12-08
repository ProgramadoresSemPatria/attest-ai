import type { Metadata } from "next";

import { VerifyEmailPageClient } from "./verifyEmailPageClient";

export const metadata: Metadata = { title: "Confirmar e-mail" };

export default function VerifyEmailPage() {
  return <VerifyEmailPageClient />;
}
