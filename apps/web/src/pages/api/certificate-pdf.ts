import type { NextApiRequest, NextApiResponse } from "next";
import { TRPCError } from "@trpc/server";

import { IssueCertificateInputSchema, IssuedCertificateSchema } from "@/schemas/certificateIssue";
import { certificateRouter } from "@/server/api/routers/certificate";
import { certificatePdf } from "@/server/services/certificatePdf";
import { forwardedHeaders } from "@/server/utils/fastapi/config";
import { publicOrigin } from "@/server/utils/publicOrigin";

export const config = { api: { bodyParser: { sizeLimit: "1kb" } } };
const input = IssueCertificateInputSchema.extend({ certificateHash: IssuedCertificateSchema.shape.certificateHash }).strict();

// The Pages Node runtime supports React's static HTML renderer. Reuse the
// protected tRPC read, including refresh cookie rotation, before launching Chromium.
export default async function download(req: NextApiRequest, res: NextApiResponse) {
  res.setHeader("Cache-Control", "private, no-store");
  res.setHeader("X-Content-Type-Options", "nosniff");
  if (req.method !== "POST") return res.status(405).end();
  if (req.headers["sec-fetch-site"] && req.headers["sec-fetch-site"] !== "same-origin") return res.status(403).end();
  const parsed = input.safeParse(req.body);
  if (req.headers["content-type"] !== "application/json" || !parsed.success) return res.status(400).end();
  const origin = publicOrigin();
  if (!origin) return res.status(503).end();
  const { assessmentId, certificateHash } = parsed.data;
  const setCookies: string[] = [];
  const forwardHeaders = forwardedHeaders({ get(name) {
    const value = req.headers[name.toLowerCase()];
    return typeof value === "string" ? value : null;
  } });
  try {
    const document = await certificateRouter.createCaller({ forwardHeaders, setCookies }).getMine({ assessmentId }).finally(() => {
      if (setCookies.length) res.setHeader("Set-Cookie", [...new Set(setCookies)]);
    });
    if (document.certificateHash !== certificateHash) return res.status(404).end();
    const bytes = await certificatePdf(document, origin);
    res.setHeader("Content-Type", "application/pdf");
    res.setHeader("Content-Disposition", `attachment; filename="attest-ai-${certificateHash}.pdf"`);
    res.status(200).send(bytes);
  } catch (error) {
    const code = error instanceof TRPCError ? error.code : null;
    res.status(code === "UNAUTHORIZED" ? 401 : code === "NOT_FOUND" ? 404 : 503).end();
  }
}
