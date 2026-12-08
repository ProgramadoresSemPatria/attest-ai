import type { Metadata } from "next";

import { LoginPageClient } from "./loginPageClient";

export const metadata: Metadata = { title: "Entrar" };

export default function LoginPage() {
  return <LoginPageClient />;
}
