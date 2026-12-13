"use client";

import type { ReactNode } from "react";
import { toast } from "sonner";

import { DashboardView } from "@/components/dashboard/dashboardView";
import { AppHeader } from "@/components/header/appHeader";
import { Button } from "@/components/ui/button";
import { useAbandonAssessment } from "@/hooks/useAbandonAssessment";
import { useAssessmentOverview } from "@/hooks/useAssessmentOverview";
import { useCandidateName } from "@/hooks/useCandidateName";
import { useMyCertificates } from "@/hooks/useMyCertificates";
import { useSession } from "@/hooks/useSession";
import { greeting } from "@/utils/dashboard";
import { homeView } from "@/utils/homeView";
import { certificatesSection, overviewSections } from "@/utils/overviewSections";

type DashboardProps = {
  /** `PUBLIC_ORIGIN`, read by the server page per request: certificate links never come from the request. */
  origin: string | null;
};

type HomePageClientProps = DashboardProps & {
  landing: ReactNode;
  hasSessionCookie: boolean;
};

/** `/`: the dashboard for a logged-in candidate, the landing for everyone else. */
export function HomePageClient({ landing, hasSessionCookie, origin }: HomePageClientProps) {
  const session = useSession();
  // Right after logout too: it sets the session to null.
  return homeView(session.data, hasSessionCookie) === "landing" ? landing : <Dashboard origin={origin} />;
}

/** Apart from the page, so the landing never asks for the candidate's name, assessments or certificates. */
function Dashboard({ origin }: DashboardProps) {
  const session = useSession();
  const account = session.data;
  const name = useCandidateName();
  const abandon = useAbandonAssessment();
  const overview = useAssessmentOverview();
  const { assessments, tracks } = overviewSections(overview);
  const certificates = certificatesSection(useMyCertificates());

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
        certificates={certificates}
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
