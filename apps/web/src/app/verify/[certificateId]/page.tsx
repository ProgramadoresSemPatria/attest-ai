import type { Metadata } from "next";
import { connection } from "next/server";
import { Suspense } from "react";

import { CertificateVerificationResult } from "@/components/certificate/certificateVerificationResult";
import { CertificateVerificationSkeleton } from "@/components/certificate/certificateVerificationSkeleton";
import { verifyCertificate } from "@/server/services/certificateVerification";
import { publicOrigin } from "@/server/utils/publicOrigin";

// Every state, valid included, stays out of search results: a certificate link is shared on purpose, not
// published (BR-009). The proxy also sends `X-Robots-Tag: noindex` on this route.
export const metadata: Metadata = {
  title: "Verificação de certificado",
  robots: { index: false, follow: false },
};

/**
 * The public verification page (BR-009): no login. A malformed id never gets here: the proxy answers it 404
 * before rendering. The static shell holds only the skeleton; the answer is rendered per request, never
 * cached (the BFF fetches with `no-store`).
 *
 * PROVISIONAL, not a decision: a well-formed but unknown or removed id renders "Certificado não encontrado"
 * with status 200 and `noindex` (a soft 404), because with streaming the status is sent before the answer
 * is known. Whether it must be a real 404 is the open PRD decision on unknown or removed ids; a real 404
 * would have to be answered by the proxy before rendering, and this page would not change.
 */
export default function CertificateVerificationPage({ params }: PageProps<"/verify/[certificateId]">) {
  return (
    <Suspense fallback={<CertificateVerificationSkeleton />}>
      <VerifiedCertificate params={params} />
    </Suspense>
  );
}

async function VerifiedCertificate({ params }: Pick<PageProps<"/verify/[certificateId]">, "params">) {
  await connection();
  const { certificateId } = await params;
  return (
    <CertificateVerificationResult
      certificateId={certificateId}
      verify={verifyCertificate}
      origin={publicOrigin()}
    />
  );
}
