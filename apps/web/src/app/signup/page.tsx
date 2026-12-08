import type { Metadata } from "next";

import { SignupPageClient } from "./signupPageClient";

export const metadata: Metadata = { title: "Criar conta" };

export default function SignupPage() {
  return <SignupPageClient />;
}
