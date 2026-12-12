"use client";

import { redirect } from "next/navigation";
import { toast } from "sonner";

import { DashboardView } from "@/components/dashboard/dashboardView";
import { AppHeader } from "@/components/header/appHeader";
import { Button } from "@/components/ui/button";
import { ROUTES } from "@/constants/routes";
import { useAbandonAssessment } from "@/hooks/useAbandonAssessment";
import { useAssessmentOverview } from "@/hooks/useAssessmentOverview";
import { useCandidateName } from "@/hooks/useCandidateName";
import { useSession } from "@/hooks/useSession";
import type { DashboardCertificateList, DashboardSection } from "@/schemas/dashboard";
import { greeting } from "@/utils/dashboard";
import { overviewSections } from "@/utils/overviewSections";

/**
 * The certificate list (`GET /api/v1/account/certificates`) has no BFF procedure on this branch yet
 * (`certificate.listMine`): until it does, the section says it is unavailable, never empty, never samples.
 */
const CERTIFICATES_UNAVAILABLE: DashboardSection<DashboardCertificateList> = { status: "unavailable" };

type HomePageClientProps = {
  /** `PUBLIC_ORIGIN`, read by the server page per request: certificate links never come from the request. */
  origin: string | null;
};

export function HomePageClient({ origin }: HomePageClientProps) {
  const session = useSession();
  const account = session.data;
  const name = useCandidateName();
  const abandon = useAbandonAssessment();
  const overview = useAssessmentOverview();
  const { assessments, tracks } = overviewSections(overview);

  // No session (an expired cookie, or right after logout): go to login.
  if (account === null) redirect(ROUTES.LOGIN);

  if (session.isError) {
    // Fail closed: an unanswered session check never counts as logged in.
    return (
      <>
        <AppHeader />
        <main className="flex flex-1 flex-col items-center justify-center gap-3 px-4 py-16 text-center">
          <p className="text-sm">Não foi possível verificar sua sessão. Tente de novo em alguns minutos.</p>
          <Button variant="outline" onClick={() => session.refetch()} className="h-11 sm:h-9">
            Tentar de novo
          </Button>
        </main>
      </>
    );
  }

  if (!account) {
    return (
      <>
        <AppHeader />
        <main className="flex flex-1 flex-col items-center justify-center px-4 py-16">
          <p role="status" className="text-sm text-muted-foreground">
            Carregando…
          </p>
        </main>
      </>
    );
  }

  async function copyLink(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      toast("Link copiado.");
    } catch {
      toast.error("Não foi possível copiar o link. Abra-o e copie da barra de endereço.");
    }
  }

  return (
    <>
      <AppHeader />
      <DashboardView
        // While the name loads or fails: no greeting by name rather than a guess.
        heading={greeting(name.data?.name)}
        assessments={assessments}
        certificates={CERTIFICATES_UNAVAILABLE}
        tracks={tracks}
        origin={origin}
        abandon={{
          pending: abandon.isPending,
          failed: abandon.isError,
          ended: abandon.data?.status === "conflict",
          onConfirm: (assessmentId) => abandon.mutate({ sessionId: assessmentId }),
        }}
        onCopyLink={copyLink}
      />
    </>
  );
}
