import { ERROR_CODES } from "@/constants/errorCodes";
import { CandidateNameRuleSchema } from "@/schemas/candidateName";
import {
  type CertificateIssueOutcome,
  IssueCertificateInputSchema,
  type IssuedCertificate,
  IssuedCertificateSchema,
  NotEligibleReasonSchema,
} from "@/schemas/certificateIssue";
import { callApiWithStatus } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";
import { ApiError, BAD_RESPONSE } from "@/server/utils/fastapi/errors";

import { protectedProcedure } from "../../trpc";

/**
 * Asks FastAPI for the logged-in candidate's certificate of one assessment (BR-008). Sends only the id.
 *
 * FastAPI's decisions come back as an outcome (issued, existing, not found, not eligible, a name to give or
 * fix). Everything else stays an error, never a refusal or a certificate: a lost session (401), the route
 * not wired yet or down (503), a crash (500), a timeout (504), and an answer outside the contract (502),
 * including a refusal whose reason or rule this web does not know.
 */
export const issueCertificate = protectedProcedure
  .input(IssueCertificateInputSchema)
  .mutation(async ({ ctx, input }): Promise<CertificateIssueOutcome> => {
    let answer: { status: number; data: IssuedCertificate };
    try {
      answer = await callApiWithStatus(ctx, {
        method: "POST",
        path: `${API_PREFIX}/certificate/generate`,
        body: { assessmentId: input.assessmentId },
        schema: IssuedCertificateSchema,
      });
    } catch (error) {
      const refusal = error instanceof ApiError ? refusalFrom(error) : null;
      if (refusal) return refusal;
      throw error;
    }
    if (answer.status === 201) return { status: "issued", certificate: answer.data };
    if (answer.status === 200) return { status: "existing", certificate: answer.data };
    console.error(`FastAPI answered an unexpected status for certificate issue (status ${answer.status}).`);
    throw BAD_RESPONSE();
  });

type Refusal = Exclude<CertificateIssueOutcome, { status: "issued" | "existing" }>;

/** FastAPI's documented refusals only; null for anything else, which the caller rethrows. */
function refusalFrom(error: ApiError): Refusal | null {
  if (error.status === 404 && error.code === ERROR_CODES.NOT_FOUND) return { status: "not_found" };
  if (error.status !== 409) return null;
  switch (error.code) {
    case ERROR_CODES.CERTIFICATE_NOT_ELIGIBLE: {
      const reason = NotEligibleReasonSchema.safeParse(error.details.reason);
      if (!reason.success) throw BAD_RESPONSE();
      return { status: "not_eligible", reason: reason.data };
    }
    case ERROR_CODES.CANDIDATE_NAME_REQUIRED:
      return { status: "name_required" };
    case ERROR_CODES.CANDIDATE_NAME_NOT_CERTIFIABLE: {
      const rule = CandidateNameRuleSchema.safeParse(error.details.rule);
      if (!rule.success) throw BAD_RESPONSE();
      return { status: "name_not_certifiable", rule: rule.data };
    }
    default:
      return null;
  }
}
