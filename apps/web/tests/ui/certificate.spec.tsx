// The certificate block of a passed assessment (BR-008): issued only on request, and the name asked for when the
// server refuses for lack of one.
import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { CertificatePanel, SavedCertificate } from "@/components/results/certificatePanel";
import type { CertificateIssueOutcome } from "@/schemas/certificateIssue";

import { apiError, renderApp, type Script } from "./support/renderApp";

const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const HASH = "a".repeat(64);
const ORIGIN = "https://attest.example";
const ISSUED: CertificateIssueOutcome = {
  status: "issued",
  certificate: {
    certificateHash: HASH,
    certificate: {
      candidateName: "Synthetic Candidate",
      track: "data_engineer",
      issuedAt: "2026-12-13T12:00:00Z",
      technicalScore: 90,
      reasoningScore: 80,
      independenceScore: 70,
    },
  },
};

async function request(script: Script, origin: string | null = ORIGIN) {
  const app = renderApp(<CertificatePanel assessmentId={ID} origin={origin} />, script);
  expect(app.calls).toEqual([]);
  await app.user.click(screen.getByRole("button", { name: "Emitir certificado" }));
  return app;
}

describe("issuing a certificate (BR-008)", () => {
  it("issues only when asked, and links to its public page", async () => {
    const { sentTo } = await request({ "certificate.issueCertificate": () => ISSUED });
    expect(await screen.findByRole("heading", { name: "Certificado emitido" })).toBeTruthy();
    expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toContain(`${ORIGIN}/verify/${HASH}`);
    expect(sentTo("certificate.issueCertificate")).toEqual([{ assessmentId: ID }]);
  });

  it("prints the issued sheet without asking for another certificate", async () => {
    const print = vi.spyOn(window, "print").mockImplementation(() => {});
    try {
      const { user, sentTo } = await request({ "certificate.issueCertificate": () => ISSUED });
      const button = await screen.findByRole("button", { name: "Imprimir ou salvar em PDF" });
      await user.click(button);
      await user.click(button);
      expect(print).toHaveBeenCalledTimes(2);
      expect(sentTo("certificate.issueCertificate")).toEqual([{ assessmentId: ID }]);
    } finally {
      print.mockRestore();
    }
  });

  it("asks for the name when there is none, then asks for the certificate again", async () => {
    const outcomes: CertificateIssueOutcome[] = [{ status: "name_required" }, ISSUED];
    const { user, sentTo } = await request({
      "certificate.issueCertificate": () => outcomes.shift() ?? ISSUED,
      "account.getCandidateName": () => ({ name: null }),
      "account.saveCandidateName": ({ name }) => ({ status: "saved", name }),
    });
    await user.type(await screen.findByLabelText("Nome completo"), "Synthetic Candidate");
    await user.click(screen.getByRole("button", { name: "Salvar nome" }));
    expect(await screen.findByRole("heading", { name: "Certificado emitido" })).toBeTruthy();
    expect(sentTo("account.saveCandidateName")).toEqual([{ name: "Synthetic Candidate" }]);
    expect(sentTo("certificate.issueCertificate")).toHaveLength(2);
  });

  it("sends the name as typed and shows the rule the server refused it for, asking for no certificate", async () => {
    const { user, sentTo } = await request({
      "certificate.issueCertificate": () => ({ status: "name_required" }),
      "account.getCandidateName": () => ({ name: null }),
      "account.saveCandidateName": () => ({ status: "refused", rule: "spacing" }),
    });
    await user.type(await screen.findByLabelText("Nome completo"), " Synthetic  Candidate ");
    await user.click(screen.getByRole("button", { name: "Salvar nome" }));
    expect(await screen.findByText(/^Tire os espaços do começo e do fim do nome/)).toBeTruthy();
    expect(sentTo("account.saveCandidateName")).toEqual([{ name: " Synthetic  Candidate " }]);
    expect(sentTo("certificate.issueCertificate")).toHaveLength(1);
  });

  it("shows a failure as a failure, with no certificate, and can be asked again", async () => {
    await request({
      "certificate.issueCertificate": () => {
        throw apiError(503, "SERVICE_UNAVAILABLE");
      },
    });
    expect(await screen.findByText(/^Serviço indisponível no momento\./)).toBeTruthy();
    expect(screen.queryByRole("heading", { name: "Certificado emitido" })).toBeNull();
    await waitFor(() =>
      expect(screen.getByRole<HTMLButtonElement>("button", { name: "Emitir certificado" }).disabled).toBe(false),
    );
  });

  it("draws no link without the public origin", async () => {
    await request({ "certificate.issueCertificate": () => ISSUED }, null);
    expect(await screen.findByRole("alert")).toBeTruthy();
    expect(screen.queryAllByRole("link")).toEqual([]);
  });
});

it("hands LinkedIn only the public URL and credential metadata", async () => {
  await request({ "certificate.issueCertificate": () => ISSUED });
  const share = await screen.findByRole("link", { name: "Compartilhar no LinkedIn" });
  const profile = screen.getByRole("link", { name: /Adicionar a Licenças/ });
  const url = ORIGIN + "/verify/" + HASH;
  expect(share.getAttribute("href")).toBe("https://www.linkedin.com/sharing/share-offsite/?url=" + encodeURIComponent(url));
  const link = new URL(profile.getAttribute("href")!);
  expect(link.origin + link.pathname).toBe("https://www.linkedin.com/profile/add");
  expect(Object.fromEntries(link.searchParams)).toEqual({
    startTask: "CERTIFICATION_NAME", organizationName: "attest.ai", name: "Data Engineer",
    issueYear: "2026", issueMonth: "12", certId: HASH, certUrl: url,
  });
  for (const anchor of [share, profile]) expect(anchor.getAttribute("rel")).toContain("noreferrer");
});

it("opens an existing sheet without an issue request and recovers after a failed download", async () => {
  const { user, sentTo } = renderApp(<SavedCertificate origin={ORIGIN} assessmentId={ID} />, {
    "certificate.getMine": () => ISSUED.certificate,
  });
  const button = await screen.findByRole("button", { name: "Baixar PDF" });
  const fetchPdf = vi.spyOn(globalThis, "fetch").mockResolvedValue(new Response(null, { status: 503 }));
  try {
    await user.click(button);
    expect(await screen.findByText(/Não foi possível baixar o PDF/)).toBeTruthy();
    expect(fetchPdf).toHaveBeenCalledWith("/api/certificate-pdf", expect.objectContaining({
      method: "POST", body: JSON.stringify({ assessmentId: ID, certificateHash: HASH }),
    }));
    expect(button.hasAttribute("disabled")).toBe(false);
    expect(sentTo("certificate.issueCertificate")).toEqual([]);
  } finally {
    fetchPdf.mockRestore();
  }
});
