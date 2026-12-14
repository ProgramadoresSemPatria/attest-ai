import { CertificateListInputSchema, CertificatePageSchema } from "@/schemas/certificateList";
import { callApi } from "@/server/utils/fastapi/client";
import { API_PREFIX } from "@/server/utils/fastapi/config";

import { type Context, protectedProcedure } from "../../trpc";

/**
 * One page of the logged-in candidate's own certificates, newest first (ADR 0004, BR-008). FastAPI reads
 * only the session's account and marks each certificate valid or invalid by recomputing its hash; this
 * passes the page on as parsed, and decides nothing.
 *
 * An empty list is an empty page. Every failure stays an error, never an empty list: a lost session (401),
 * a cursor FastAPI refuses (422), the route not wired or down (503), a database failure (500), a timeout
 * (504), and an answer outside the contract (502).
 */
export const listMine = protectedProcedure.input(CertificateListInputSchema).query(({ ctx, input }) => {
  return readPage(ctx, input);
});

export function readPage(ctx: Context, input: { limit?: number; cursor?: string | null }) {
  const query = new URLSearchParams();
  if (input.limit !== undefined) query.set("limit", String(input.limit));
  if (input.cursor) query.set("cursor", input.cursor);
  const search = query.size > 0 ? `?${query.toString()}` : "";
  return callApi(ctx, {
    method: "GET",
    path: `${API_PREFIX}/account/certificates${search}`,
    schema: CertificatePageSchema,
  });
}
