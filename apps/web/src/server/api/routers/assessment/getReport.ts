import { z } from "zod";

import { ReportSchema } from "@/schemas/assessment";
import { publicOrigin } from "@/server/utils/publicOrigin";
import { certificateVerificationUrl } from "@/utils/certificateVerification";

import { protectedProcedure } from "../../trpc";
import { sampleReport } from "./sampleReport";

/** The certificate's public link, from PUBLIC_ORIGIN only (never the request); null when it is not set. */
function verificationUrl(certificateId: string): string | null {
  const origin = publicOrigin();
  return origin === null ? null : certificateVerificationUrl(origin, certificateId);
}

/** The assessment's report. Sample data for now: only the sampleReport call changes for the API. */
export const getReport = protectedProcedure
  .input(z.object({ sessionId: z.uuid() }))
  .output(ReportSchema)
  .query(({ input }) => {
    const report = sampleReport(input.sessionId);
    if (report.status !== "passed" || report.certificate === null) return report;
    const { id } = report.certificate;
    return { ...report, certificate: { id, verificationUrl: verificationUrl(id) } };
  });
