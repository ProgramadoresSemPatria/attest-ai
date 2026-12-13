import { CertificateVerificationView } from "@/components/certificate/certificateVerificationView";
import { ROUTES } from "@/constants/routes";
import type { CertificateVerificationResult } from "@/schemas/certificateVerification";
import { toViewResult } from "@/utils/certificateSummary";
import { isCertificateId } from "@/utils/certificateVerification";

/**
 * Verifies one certificate id: the BFF's `verifyCertificate` in production (`@/server/services/
 * certificateVerification`, never cached), a fixture in tests.
 */
export type VerifyCertificate = (certificateId: string) => Promise<CertificateVerificationResult>;

const NOT_FOUND = { status: "not_found" } as const satisfies CertificateVerificationResult;

type CertificateVerificationResultProps = {
  /** The route param exactly as received: never trimmed, lower-cased or decoded again. */
  certificateId: string;
  verify: VerifyCertificate;
  /** Configured `PUBLIC_ORIGIN` read on the server, never from the request. */
  origin?: string | null;
};

/**
 * Asks `verify` about one certificate and renders the answer. Async server component: render it inside
 * `<Suspense fallback={<CertificateVerificationSkeleton />}>`, at request time (the route reads its
 * params; never inside `"use cache"`).
 *
 * Fails closed: a malformed id is not found without a call (the proxy already answers it 404); a `verify`
 * that throws, or answers anything other than one of the four agreed results with a well-formed summary,
 * shows "unavailable", never a certificate. Nothing about the failure reaches the page.
 */
export async function CertificateVerificationResult({
  certificateId,
  verify,
  origin = null,
}: CertificateVerificationResultProps) {
  if (!isCertificateId(certificateId)) return <CertificateVerificationView result={NOT_FOUND} />;

  // `unknown`: `toViewResult` re-checks the answer whatever `verify`'s type promises.
  let answer: unknown;
  try {
    answer = await verify(certificateId);
  } catch {
    answer = { status: "unavailable" };
  }
  return (
    <CertificateVerificationView
      result={toViewResult(answer)}
      certificateId={certificateId}
      origin={origin}
      retryHref={`${ROUTES.VERIFY_CERTIFICATE}/${certificateId}`}
    />
  );
}
