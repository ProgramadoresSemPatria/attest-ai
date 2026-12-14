import type { Metadata } from "next";

import { ChangePasswordPageClient } from "./changePasswordPageClient";

export const metadata: Metadata = { title: "Trocar senha" };

export default function ChangePasswordPage() {
  return <ChangePasswordPageClient />;
}
