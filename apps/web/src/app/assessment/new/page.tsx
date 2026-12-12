import type { Metadata } from "next";

import { NewAssessmentPageClient } from "./newAssessmentPageClient";

export const metadata: Metadata = { title: "Nova avaliação" };

export default function NewAssessmentPage() {
  return <NewAssessmentPageClient />;
}
