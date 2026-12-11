import { CertificateVerificationView } from "@/components/certificate/certificateVerificationView";
import { ROUTES } from "@/constants/routes";
import { type CertificateVerificationViewResult, toViewResult } from "@/utils/certificateSummary";
import { isCertificateId } from "@/utils/certificateVerification";

/**
 * Verifies one certificate id. In production this is the BFF's `verifyCertificate` (not built here: owned
 * by the BFF); tests pass a fixture. It must not cache: every call asks the API again.
 */
export type VerifyCertificate = (certificateId: string) => Promise<unknown>;

const NOT_FOUND = { status: "not_found" } as const satisfies CertificateVerificationViewResult;

type CertificateVerificationResultProps = {
  /** The route param exactly as received: never trimmed, lower-cased or decoded again. */
  certificateId: string;
  verify: VerifyCertificate;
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
export async function CertificateVerificationResult({ certificateId, verify }: CertificateVerificationResultProps) {
  if (!isCertificateId(certificateId)) return <CertificateVerificationView result={NOT_FOUND} />;

  let answer: unknown;
  try {
    answer = await verify(certificateId);
  } catch {
    answer = { status: "unavailable" };
  }
  return (
    <CertificateVerificationView
      result={toViewResult(answer)}
      retryHref={`${ROUTES.VERIFY_CERTIFICATE}/${certificateId}`}
    />
  );
}
