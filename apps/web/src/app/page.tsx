import type { Metadata } from "next";

import { HomePageClient } from "./homePageClient";

export const metadata: Metadata = { title: "Início" };

export default function HomePage() {
  return <HomePageClient />;
}
