import { TRPCError } from "@trpc/server";

import { IssueCertificateInputSchema } from "@/schemas/certificateIssue";
import { CERTIFICATE_PAGE_MAX } from "@/schemas/certificateList";
import { verifyCertificate } from "@/server/services/certificateVerification";

import { type Context, protectedProcedure } from "../../trpc";
import { readPage } from "./listMine";

// Owner list binds the assessment to the hash. Anonymous verification
// supplies the immutable issued name. Never call issuance on read.
async function ownedDocument(ctx: Context, assessmentId: string) {
  let cursor: string | null = null;
  const seen = new Set<string>();
  do {
    const page = await readPage(ctx, { limit: CERTIFICATE_PAGE_MAX, cursor });
    const row = page.items.find(item => item.assessmentId === assessmentId);
    if (row) {
      if (row.integrity !== "valid") break;
      const verified = await verifyCertificate(row.certificateHash);
      if (verified.status === "unavailable") throw new TRPCError({ code: "SERVICE_UNAVAILABLE" });
      if (verified.status !== "valid" || verified.certificate.track !== row.track ||
          verified.certificate.issuedAt !== row.issuedAt) break;
      return { certificateHash: row.certificateHash, certificate: verified.certificate };
    }
    cursor = page.nextCursor;
    if (cursor && seen.has(cursor)) throw new TRPCError({ code: "BAD_GATEWAY" });
    if (cursor) seen.add(cursor);
  } while (cursor);
  throw new TRPCError({ code: "NOT_FOUND" });
}

export const getMine = protectedProcedure.input(IssueCertificateInputSchema)
  .query(({ ctx, input }) => ownedDocument(ctx, input.assessmentId));
