import type { Metadata } from "next";
import { headers } from "next/headers";
import { Suspense } from "react";

import { AppHeader } from "@/components/header/appHeader";
import { LandingPage } from "@/components/landing/landingPage";
import { hasSessionCookie } from "@/server/utils/fastapi/config";
import { publicOrigin } from "@/server/utils/publicOrigin";

import { HomePageClient } from "./homePageClient";

export const metadata: Metadata = {
  title: { absolute: "attest.ai · Certificação técnica baseada em evidências" },
  description:
    "Resolva um desafio inédito, explique suas decisões numa entrevista conduzida por IA e receba um certificado que o recrutador confere por um link público.",
};

export default function HomePage() {
  return (
    <Suspense fallback={<AppHeader actions={null} />}>
      <Home />
    </Suspense>
  );
}

async function Home() {
  const cookie = (await headers()).get("cookie") ?? "";
  // The configured origin only, never the request's host: certificate links and QR Codes are built from it.
  return (
    <HomePageClient landing={<LandingPage />} hasSessionCookie={hasSessionCookie(cookie)} origin={publicOrigin()} />
  );
}
