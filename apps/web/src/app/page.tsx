import type { Metadata } from "next";
import { cookies } from "next/headers";
import { Suspense } from "react";

import { LandingPage } from "@/components/landing/landingPage";
import { isSessionCookie } from "@/server/utils/fastapi/config";
import { publicOrigin } from "@/server/utils/publicOrigin";

import { HomePageClient } from "./homePageClient";

export const metadata: Metadata = { title: "Início" };

/**
 * `/`: the public landing without a session cookie, the dashboard with one. The cookie only picks the page
 * (optimistic): the dashboard still asks FastAPI for the session, and an expired one goes to `/login`.
 */
export default function HomePage() {
  return (
    <Suspense fallback={null}>
      <HomeForVisitor />
    </Suspense>
  );
}

async function HomeForVisitor() {
  const loggedIn = (await cookies()).getAll().some(({ name }) => isSessionCookie(name));
  // The configured origin only, never the request's host: certificate links and QR Codes are built from it.
  return loggedIn ? <HomePageClient origin={publicOrigin()} /> : <LandingPage />;
}
