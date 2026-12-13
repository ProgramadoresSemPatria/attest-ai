import type { Metadata } from "next";

import { PrivacyPolicyView } from "@/components/privacy/privacyPolicyView";

export const metadata: Metadata = {
  title: "Política de privacidade",
  description: "Quais dados o attest.ai coleta, para que servem e o que aparece na verificação pública do certificado.",
};

export default function PrivacyPage() {
  return <PrivacyPolicyView />;
}
