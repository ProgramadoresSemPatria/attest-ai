import type { Metadata } from "next";

import { AuthCard } from "@/components/auth/authCard";
import { TextLink } from "@/components/common/textLink";
import { ROUTES } from "@/constants/routes";

export const metadata: Metadata = { title: "Página não encontrada" };

export default function NotFound() {
  return (
    <AuthCard title="Página não encontrada" description="O endereço não existe ou mudou de lugar.">
      <TextLink href={ROUTES.HOME} className="self-start">
        Voltar ao início
      </TextLink>
    </AuthCard>
  );
}
