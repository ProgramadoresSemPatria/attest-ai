import { VerificationFrame } from "@/components/certificate/certificateVerificationView";
import { VERIFICATION_TITLE_ID } from "@/constants/certificateVerification";
import { Skeleton } from "@/components/ui/skeleton";

/**
 * The Suspense fallback while a certificate is verified. Carries no status, name or score: the static
 * shell must not hint at an answer before the server has one.
 */
export function CertificateVerificationSkeleton() {
  return (
    <VerificationFrame>
      <h1 id={VERIFICATION_TITLE_ID} className="sr-only">
        Verificando certificado
      </h1>
      <div role="status" aria-live="polite" className="flex flex-col gap-6">
        <span className="sr-only">Verificando certificado…</span>
        <Skeleton className="h-7 w-48" />
        <Skeleton className="h-8 w-64 max-w-full" />
        <div className="flex flex-col gap-2">
          <Skeleton className="h-4 w-40" />
          <Skeleton className="h-4 w-32" />
        </div>
        <div className="flex flex-col gap-3">
          <Skeleton className="h-6 w-full" />
          <Skeleton className="h-6 w-full" />
          <Skeleton className="h-6 w-full" />
        </div>
      </div>
    </VerificationFrame>
  );
}
