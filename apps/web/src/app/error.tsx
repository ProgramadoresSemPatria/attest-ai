"use client";

import { AuthCard } from "@/components/auth/authCard";
import { Button } from "@/components/ui/button";

/** Any unexpected failure while rendering a page. The error is not shown: it may carry details. */
export default function ErrorPage({ retry }: { error: unknown; retry: () => void }) {
  return (
    <AuthCard title="Algo deu errado" description="Não foi possível mostrar esta página. Nada foi alterado.">
      <Button variant="outline" onClick={() => retry()} className="h-11 self-start sm:h-9">
        Tentar de novo
      </Button>
    </AuthCard>
  );
}
