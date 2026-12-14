// The dashboard and the start screen, rendered to static markup from synthetic fixtures. No
// FastAPI, query client or browser. The fixtures exist only here: the production dashboard has no source for
// its lists yet and renders them as unavailable (asserted below).
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { renderToStaticMarkup } from "react-dom/server";

import { NewAssessmentView, type NewAssessmentViewProps } from "@/components/assessment/newAssessmentView";
import { DashboardView, type DashboardViewProps } from "@/components/dashboard/dashboardView";
import { ERROR_CODES } from "@/constants/errorCodes";
import {
  DashboardCertificateSchema,
  DashboardOverviewSchema,
  type DashboardCertificate,
  type DashboardCurrentAssessment,
  type DashboardOverview,
  type TrackAvailability,
  type WaitDays,
} from "@/schemas/dashboard";
import { abandonWait } from "@/utils/waitDays";
import { TRACKS } from "@/constants/tracks";
import { doneStages, formatTimeLeft, greeting, resumePath } from "@/utils/dashboard";
import { describeStartFailure } from "@/utils/startAssessment";
import type { AssessmentOverview } from "@/schemas/assessmentOverview";
import { certificatesSection, overviewSections } from "@/utils/overviewSections";

const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const OTHER = "9a8b7c6d-5e4f-4a3b-8c2d-1e0f9a8b7c6d";
const HASH = "9f2c4e7a1b3d5f60718293a4b5c6d7e8f9012345678abcdef0123456789abcd0";
const ORIGIN = "https://attest.example";

const CURRENT: DashboardCurrentAssessment = {
  assessmentId: ID,
  track: "data_engineer",
  status: "in_progress",
  startedAt: "2026-12-10T13:00:00Z",
  deadline: "2026-12-10T14:00:00Z",
};
const PASSED: DashboardOverview["history"][number] = {
  assessmentId: OTHER,
  track: "data_engineer",
  status: "passed",
  startedAt: "2026-12-08T10:00:00Z",
  endedAt: "2026-12-08T11:00:00Z",
  hasReport: true,
};
const WAIT_DAYS: WaitDays = { sameTrack: 7, otherTracks: 7 };
const ALL_OPEN: TrackAvailability[] = TRACKS.map((track) => ({ track, availability: "open" }));
const CERTIFICATE: DashboardCertificate = {
  integrity: "valid",
  certificateHash: HASH,
  assessmentId: OTHER,
  track: "data_engineer",
  issuedAt: "2026-12-08T11:05:00Z",
};
const INVALID: DashboardCertificate = { integrity: "invalid", certificateHash: HASH.replace("9f", "0f"), assessmentId: ID };

function certificateList(items: DashboardCertificate[], more: { pending: boolean; load: () => void } | null = null) {
  return { status: "ready" as const, data: { items, more } };
}

function dashboard(overrides: Partial<DashboardViewProps> = {}): string {
  return renderToStaticMarkup(
    <DashboardView
      heading="Olá, Ana"
      assessments={{ status: "ready", data: { current: null, history: [], waitDays: WAIT_DAYS } }}
      certificates={certificateList([])}
      tracks={{ status: "unavailable" }}
      origin={ORIGIN}
      abandon={{ pending: false, failed: false, ended: false, onConfirm: () => {} }}
      onCopyLink={() => {}}
      {...overrides}
    />,
  );
}

function newAssessment(overrides: Partial<NewAssessmentViewProps> = {}): string {
  const noop = () => {};
  return renderToStaticMarkup(
    <NewAssessmentView
      step={1}
      tracks={[
        { track: "data_engineer", availability: "open" },
        { track: "ai_engineer", availability: "unavailable" },
        { track: "full_stack_engineer", availability: "unavailable" },
      ]}
      waitDays={WAIT_DAYS}
      track="data_engineer"
      generating={false}
      notice={null}
      onSelectTrack={noop}
      onContinue={noop}
      onBack={noop}
      onGenerate={noop}
      {...overrides}
    />,
  );
}

describe("dashboard sections", () => {
  it("never shows an empty history or certificate list when their data is unavailable", () => {
    const html = dashboard({ assessments: { status: "unavailable" }, certificates: { status: "unavailable" } });
    assert.match(html, /A lista das suas avaliações ainda não está disponível no painel\./);
    assert.match(html, /A lista dos seus certificados ainda não está disponível no painel\./);
    assert.doesNotMatch(html, /Você ainda não fez nenhuma avaliação|As avaliações concluídas aparecem aqui/);
    // The start stays open: FastAPI decides at the start, not this page.
    assert.match(html, /href="\/assessment\/new"[^>]*>Iniciar avaliação/);
  });

  it("says there is no assessment only when FastAPI's list is known to be empty", () => {
    const html = dashboard();
    assert.match(html, /Você ainda não fez nenhuma avaliação\./);
    assert.doesNotMatch(html, /Certificados/, "no certificate: no section");
  });

  it("shows a failed load with a retry, never as empty", () => {
    const html = dashboard({ assessments: { status: "failed", retry: () => {} } });
    assert.match(html, /Não foi possível carregar suas avaliações\./);
    assert.match(html, /Tentar de novo/);
    assert.doesNotMatch(html, /Você ainda não fez nenhuma avaliação/);
  });

  it("shows skeletons while loading", () => {
    const html = dashboard({ assessments: { status: "loading" }, certificates: { status: "loading" } });
    assert.equal(html.match(/aria-busy="true"/g)?.length, 2);
  });
});

describe("dashboard with an assessment in progress", () => {
  const html = dashboard({ assessments: { status: "ready", data: { current: CURRENT, history: [], waitDays: WAIT_DAYS } } });

  it("turns 'Iniciar avaliação' off and makes 'Retomar' the way back to the stored status", () => {
    assert.match(html, /<button[^>]*disabled=""[^>]*>Iniciar avaliação/);
    assert.match(html, /Termine ou abandone a avaliação em andamento\./);
    assert.match(html, new RegExp(`href="/assessment/${ID}"[^>]*>Retomar`));
    assert.match(html, />Abandonar</);
  });

  it("shows the stored status and the empty history line for finished ones", () => {
    assert.match(html, /aria-current="step"/);
    assert.match(html, /Iniciada em 10\/12\/2026\. O desafio está aberto\./);
    assert.match(html, /As avaliações concluídas aparecem aqui\./);
  });

  it("renders no countdown on the server: it starts in the browser, from the server's deadline only", () => {
    assert.doesNotMatch(html, /restantes|menos de 10 min|Tempo esgotado/);
    assert.equal(formatTimeLeft(42 * 60 + 10), "42:10");
    assert.equal(formatTimeLeft(59), "00:59");
    assert.equal(formatTimeLeft(3723), "1:02:03");
    assert.equal(formatTimeLeft(-5), "00:00");
  });

  it("resumes each of main's open statuses on the page that serves it", () => {
    const at = (status: DashboardCurrentAssessment["status"]) => resumePath({ ...CURRENT, status });
    assert.equal(at("in_progress"), `/assessment/${ID}`);
    assert.equal(at("submitted"), `/assessment/${ID}/interview`);
    assert.equal(at("interviewing"), `/assessment/${ID}/interview`);
    assert.equal(at("pending"), `/results/${ID}`, "opening the result retries the grading");
    assert.deepEqual(
      (["in_progress", "submitted", "interviewing", "pending"] as const).map(doneStages),
      [1, 2, 2, 3],
    );
  });

  it("says a challenge being prepared, which the list never shows, blocks a start without a broken link", () => {
    const tracks: TrackAvailability[] = TRACKS.map((track) => ({ track, availability: "in_progress" }));
    const html = dashboard({
      assessments: { status: "ready", data: { current: null, history: [], waitDays: WAIT_DAYS } },
      tracks: { status: "ready", data: tracks },
    });
    assert.match(html, /Seu desafio está sendo preparado\. Atualize a página/);
    assert.doesNotMatch(html, /href="\/assessment\/new"/);
    assert.doesNotMatch(html, />Retomar</);
    const unknownTracks = dashboard({ assessments: { status: "ready", data: { current: null, history: [], waitDays: WAIT_DAYS } } });
    assert.doesNotMatch(unknownTracks, /sendo preparado/, "said only when the server's tracks say so");
  });

  it("says a pending assessment is being validated and still lets it be abandoned", () => {
    const pending = dashboard({
      assessments: { status: "ready", data: { current: { ...CURRENT, status: "pending" }, history: [], waitDays: WAIT_DAYS } },
    });
    assert.match(pending, /Sua avaliação está sendo validada\./);
    assert.match(pending, new RegExp(`href="/results/${ID}"[^>]*>Retomar`));
    assert.match(pending, />Abandonar</);
  });

  it("says an abandon that found the assessment already ended abandoned nothing", () => {
    const ended = dashboard({
      assessments: { status: "ready", data: { current: CURRENT, history: [], waitDays: WAIT_DAYS } },
      abandon: { pending: false, failed: false, ended: true, onConfirm: () => {} },
    });
    assert.match(ended, /Essa avaliação já terminou: nada foi abandonado\./);
  });
});

describe("dashboard track availability", () => {
  it("shows the day each waiting track reopens, as the server says, and nothing for open ones", () => {
    const html = dashboard({
      tracks: {
        status: "ready",
        data: [
          { track: "data_engineer", availability: "waiting", opensAt: "2027-01-07T15:00:00Z" },
          { track: "ai_engineer", availability: "open" },
          { track: "full_stack_engineer", availability: "unavailable" },
        ],
      },
    });
    assert.match(html, /Data Engineer reabre em 07\/01\/2027/);
    assert.doesNotMatch(html, /AI Engineer reabre|Full Stack Engineer reabre/);
  });
});

describe("dashboard with history and certificates", () => {
  const html = dashboard({
    assessments: {
      status: "ready",
      data: {
        current: null,
        history: [
          PASSED,
          { ...PASSED, assessmentId: ID, status: "abandoned", hasReport: false },
          { ...PASSED, assessmentId: "11111111-2222-4333-8444-555555555555", status: "not_passed" },
        ],
        waitDays: WAIT_DAYS,
      },
    },
    certificates: certificateList([CERTIFICATE]),
  });

  it("offers to issue the certificate of a pass that has none yet, linking to its results page", () => {
    const html = dashboard({
      assessments: { status: "ready", data: { current: null, history: [PASSED], waitDays: WAIT_DAYS } },
      certificates: certificateList([INVALID]),
    });
    assert.match(html, /Certificado ainda não emitido/);
    assert.match(html, new RegExp(`href="/results/${OTHER}"[^>]*>Emitir certificado`));
    assert.doesNotMatch(html, />Ver relatório</);
  });

  it("claims no missing certificate until every certificate page is loaded", () => {
    const history = { status: "ready" as const, data: { current: null, history: [PASSED], waitDays: WAIT_DAYS } };
    for (const certificates of [
      certificateList([INVALID], { pending: false, load: () => {} }),
      { status: "unavailable" as const },
      { status: "loading" as const },
    ]) {
      const html = dashboard({ assessments: history, certificates });
      assert.doesNotMatch(html, /Certificado ainda não emitido|Emitir certificado/);
      assert.match(html, new RegExp(`href="/results/${OTHER}"[^>]*>Ver resultado`));
    }
  });

  it("links the report of a pass whose certificate is listed", () => {
    const html = dashboard({
      assessments: { status: "ready", data: { current: null, history: [PASSED], waitDays: WAIT_DAYS } },
      certificates: certificateList([CERTIFICATE], { pending: false, load: () => {} }),
    });
    assert.match(html, new RegExp(`href="/results/${OTHER}"[^>]*>Ver relatório`));
    assert.doesNotMatch(html, /Emitir certificado|Ver resultado/);
  });

  it("labels each stored status with text and an icon, and links only stored reports", () => {
    assert.match(html, /Aprovado/);
    assert.match(html, /Abandonada/);
    assert.match(html, /Não aprovado/);
    assert.equal(html.match(new RegExp(`href="/results/${OTHER}"`, "g"))?.length, 2, "table and list");
    assert.doesNotMatch(html, new RegExp(`href="/results/${ID}"`));
  });

  it("shows the certificate with its verification link, QR Code and issue date in UTC", () => {
    assert.match(html, /Válido/);
    assert.match(html, /Emitido em 08\/12\/2026/);
    assert.match(html, new RegExp(`href="${ORIGIN}/verify/${HASH}"`));
    assert.match(html, new RegExp(`attest\\.example/verify/${HASH.slice(0, 8)}…${HASH.slice(-7)}`));
    assert.match(html, /<svg[^>]*role="img"/);
    assert.match(html, /Copiar link/);
    assert.doesNotMatch(html, /Remover/, "removal is not decided (BR-008, BR-009)");
  });

  it("shows no link or QR Code without an origin", () => {
    const html = dashboard({ certificates: certificateList([CERTIFICATE]), origin: null });
    assert.match(html, /Válido/);
    assert.doesNotMatch(html, /\/verify\/|<svg[^>]*role="img"|Copiar link/);
  });

  it("shows an invalid certificate with nothing from its untrusted record and nothing to share", () => {
    const html = dashboard({ certificates: certificateList([INVALID]) });
    assert.match(html, /Certificado não confirmado/);
    assert.doesNotMatch(html, /Válido|Emitido em|Data Engineer|\/verify\/|<svg[^>]*role="img"|Copiar link/);
    assert.match(html, new RegExp(`href="/results/${ID}"[^>]*>Ver relatório da avaliação`));
  });

  it("offers the next page while the route has one, and never cuts the list off silently", () => {
    assert.match(dashboard({ certificates: certificateList([CERTIFICATE], { pending: false, load: () => {} }) }), />Mostrar mais certificados</);
    assert.match(dashboard({ certificates: certificateList([CERTIFICATE], { pending: true, load: () => {} }) }), /disabled=""[^>]*>Carregando…/);
    assert.doesNotMatch(dashboard({ certificates: certificateList([CERTIFICATE]) }), /Mostrar mais/);
  });
});

describe("dashboard view types", () => {
  it("accept main's statuses and Agent 1's final shape, and refuse anything else", () => {
    assert.ok(DashboardOverviewSchema.safeParse({ current: CURRENT, history: [PASSED], waitDays: WAIT_DAYS }).success);
    assert.ok(DashboardCertificateSchema.safeParse(CERTIFICATE).success);
    assert.ok(DashboardCertificateSchema.safeParse(INVALID).success);
    assert.ok(!DashboardOverviewSchema.safeParse({ current: { ...CURRENT, status: "passed" }, history: [], waitDays: WAIT_DAYS }).success);
    assert.ok(!DashboardOverviewSchema.safeParse({ current: null, history: [{ ...PASSED, status: "pending" }], waitDays: WAIT_DAYS }).success);
    assert.ok(!DashboardCertificateSchema.safeParse({ ...CERTIFICATE, certificateHash: HASH.toUpperCase() }).success);
    assert.ok(!DashboardCertificateSchema.safeParse({ ...CERTIFICATE, issuedAt: "2026-12-08T11:05:00.123Z" }).success);
    assert.ok(!DashboardCertificateSchema.safeParse({ ...CERTIFICATE, issuedAt: "2026-12-08T08:05:00-03:00" }).success);
    // Agent 1's final contract: a valid item always carries its track and issue time.
    assert.ok(!DashboardCertificateSchema.safeParse({ integrity: "valid", certificateHash: HASH, assessmentId: ID }).success);
  });

  it("greets by the stored name's first word, and by nothing without one", () => {
    assert.equal(greeting("Ana Souza"), "Olá, Ana");
    assert.equal(greeting("  محمد علی "), "Olá, محمد");
    assert.equal(greeting(null), "Seu painel");
    assert.equal(greeting("   "), "Seu painel");
  });
});

describe("start an assessment", () => {
  it("offers only the open track; the others are disabled and 'Em breve'", () => {
    const html = newAssessment();
    assert.equal(html.match(/type="radio"/g)?.length, 3);
    assert.equal(html.match(/disabled=""/g)?.length, 2);
    assert.equal(html.match(/Em breve/g)?.length, 2);
    assert.match(html, /value="data_engineer" checked=""|checked=""[^>]*value="data_engineer"/);
  });

  it("keeps 'Continuar' off until a track is chosen", () => {
    assert.match(newAssessment({ track: null }), /<button[^>]*disabled=""[^>]*>Continuar/);
  });

  it("states BR-005's rule, what the browser records and the challenge time rule before generating", () => {
    const html = newAssessment({ step: 2 });
    assert.match(
      html,
      /Resolva sem assistentes de IA, sem busca na web e sem abrir outras abas\. A única consulta permitida\s+é a documentação que a própria prova oferecer\./,
    );
    assert.doesNotMatch(html, /buscar na web é permitido/);
    assert.match(html, /O tempo começa quando o desafio aparece na tela, não enquanto ele é gerado/);
    assert.match(html, /Se o tempo acabar sem envio, a avaliação termina como não aprovada\./);
    assert.match(html, /O que registramos/);
    assert.match(html, /registra quando você cola texto no editor \(e o trecho colado\), quando\s+sai da página do desafio e o tempo gasto/);
    assert.match(html, /Isso não reprova ninguém/);
    assert.doesNotMatch(html, /\d+ minutos|Usar IA/, "the time comes from the challenge's deadline");
    assert.match(html, />Gerar desafio</);
  });

  it("follows the server's availability: open tracks selectable, the others say why", () => {
    const html = newAssessment({
      track: null,
      tracks: [
        { track: "data_engineer", availability: "waiting", opensAt: "2027-01-07T15:00:00Z" },
        { track: "ai_engineer", availability: "open" },
        { track: "full_stack_engineer", availability: "in_progress" },
      ],
    });
    assert.equal(html.match(/\sdisabled=""/g)?.length, 3, "two closed radios and Continuar");
    assert.match(html, /Reabre em 07\/01\/2027/);
    assert.match(html, /Avaliação em andamento/);
    assert.match(html, /Desafio em Python/);
    assert.doesNotMatch(html, /Em breve/);
    assert.equal(newAssessment({ tracks: ALL_OPEN }).match(/\sdisabled=""/g), null);
  });

  it("states BR-014's waits on both steps, as the server is configured, and nothing once they are off", () => {
    for (const step of [1, 2] as const) {
      const html = newAssessment({ step, waitDays: { sameTrack: 7, otherTracks: 1 } });
      assert.match(html, /Você só pode refazer a mesma trilha 7 dias depois de terminar, passando ou não\./);
      assert.match(html, /Se não passar, as outras trilhas só abrem depois de 1 dia\./);
      const off = newAssessment({ step, waitDays: { sameTrack: 0, otherTracks: 0 } });
      assert.doesNotMatch(off, /Prazo para|refazer|outras trilhas| dias/);
    }
  });

  it("says what abandoning closes, by the same waits", () => {
    assert.equal(abandonWait(WAIT_DAYS), "Esta trilha e as outras só abrem de novo depois de 7 dias.");
    assert.equal(
      abandonWait({ sameTrack: 7, otherTracks: 3 }),
      "Esta trilha só abre de novo depois de 7 dias. As outras trilhas só abrem depois de 3 dias.",
    );
    assert.equal(abandonWait({ sameTrack: 0, otherTracks: 0 }), null);
  });

  it("shows the pending generation and locks both buttons", () => {
    const html = newAssessment({ step: 2, generating: true });
    assert.match(html, /Gerando seu desafio\. Isso leva alguns segundos\./);
    assert.match(html, /<button[^>]*disabled=""[^>]*>Voltar/);
    assert.match(html, /aria-busy="true"/);
  });

  it("names the assessment in progress and links to it", () => {
    const html = newAssessment({ step: 2, notice: { kind: "in_progress", assessmentId: ID } });
    assert.match(html, /Você já tem uma avaliação em andamento\./);
    assert.match(html, new RegExp(`href="/assessment/${ID}"[^>]*>Retomar`));
  });

  it("says when the waiting period ends and that nothing started", () => {
    const html = newAssessment({
      step: 2,
      notice: { kind: "waiting_period", track: "data_engineer", opensAt: "2026-12-15T17:00:00Z" },
    });
    assert.match(html, /Uma nova avaliação de Data Engineer abre em 15\/12\/2026/);
    assert.match(html, /Nada foi iniciado\./);
  });
});

describe("start failures", () => {
  const apiError = (apiCode: string, httpStatus: number) => ({ data: { apiCode, httpStatus } });

  it("tells the candidate nothing started on BR-010's limit, an unavailable AI and an unavailable track", () => {
    for (const [code, status] of [
      [ERROR_CODES.TOO_MANY_ATTEMPTS, 429],
      [ERROR_CODES.SERVICE_UNAVAILABLE, 503],
      [ERROR_CODES.CHALLENGE_TRACK_UNAVAILABLE, 409],
    ] as const) {
      assert.match(describeStartFailure(apiError(code, status)).body, /Nada foi iniciado\./, code);
    }
    assert.match(describeStartFailure(apiError(ERROR_CODES.TOO_MANY_ATTEMPTS, 429)).title, /na última hora/);
    assert.match(describeStartFailure(apiError(ERROR_CODES.SERVICE_UNAVAILABLE, 503)).title, /gerar o desafio agora/);
  });

  it("never says nothing started when the BFF stopped waiting: FastAPI may have stored it", () => {
    const failure = describeStartFailure(apiError(ERROR_CODES.UPSTREAM_TIMEOUT, 504));
    assert.doesNotMatch(failure.body, /Nada foi iniciado/);
    assert.match(failure.body, /se ele já tiver sido gerado, você vai direto para ele/);
  });

  it("falls back to a generic message for anything else", () => {
    assert.equal(describeStartFailure(new Error("x")).title, "Não foi possível gerar o desafio.");
  });
});

describe("the overview read as the dashboard's sections", () => {
  const OVERVIEW: AssessmentOverview = { current: CURRENT, history: [PASSED], waitDays: WAIT_DAYS, tracks: ALL_OPEN };

  it("splits a read overview into the assessments and the tracks", () => {
    const sections = overviewSections({ data: OVERVIEW, isError: false, refetch: () => {} });
    assert.deepEqual(sections.assessments, { status: "ready", data: { current: CURRENT, history: [PASSED], waitDays: WAIT_DAYS } });
    assert.deepEqual(sections.tracks, { status: "ready", data: ALL_OPEN });
  });

  it("shows a failed read as failed with a retry, never as an empty history or closed tracks", () => {
    let retried = 0;
    const sections = overviewSections({ data: undefined, isError: true, refetch: () => retried++ });
    assert.equal(sections.assessments.status, "failed");
    assert.equal(sections.tracks.status, "failed");
    if (sections.assessments.status === "failed") sections.assessments.retry();
    assert.equal(retried, 1);
  });

  it("shows loading before the first answer", () => {
    const sections = overviewSections({ data: undefined, isError: false, refetch: () => {} });
    assert.equal(sections.assessments.status, "loading");
    assert.equal(sections.tracks.status, "loading");
  });
});

describe("the certificate list read as the dashboard's section", () => {
  const base = { isError: false, hasNextPage: false, isFetchingNextPage: false, fetchNextPage: () => {}, refetch: () => {} };
  const pages = { pages: [{ items: [CERTIFICATE], nextCursor: "c1" }, { items: [INVALID], nextCursor: null }] };

  it("joins the loaded pages, valid and invalid, in order, with no more on the last page", () => {
    assert.deepEqual(certificatesSection({ ...base, data: pages }), {
      status: "ready",
      data: { items: [CERTIFICATE, INVALID], more: null },
    });
  });

  it("offers the next page while FastAPI says there is one, pending while it loads", () => {
    let loads = 0;
    const section = certificatesSection({
      ...base,
      data: { pages: [pages.pages[0]!] },
      hasNextPage: true,
      isFetchingNextPage: true,
      fetchNextPage: () => loads++,
    });
    assert.equal(section.status, "ready");
    if (section.status !== "ready") return;
    assert.equal(section.data.more?.pending, true);
    section.data.more?.load();
    assert.equal(loads, 1);
  });

  it("shows a failed first read as failed with a retry, never as no certificates", () => {
    let retried = 0;
    const section = certificatesSection({ ...base, data: undefined, isError: true, refetch: () => retried++ });
    assert.equal(section.status, "failed");
    if (section.status === "failed") section.retry();
    assert.equal(retried, 1);
    assert.equal(certificatesSection({ ...base, data: undefined }).status, "loading");
  });

  it("accepts exactly listMine's items as the dashboard's certificates", () => {
    assert.ok(DashboardCertificateSchema.safeParse(CERTIFICATE).success);
    assert.ok(DashboardCertificateSchema.safeParse(INVALID).success);
    assert.ok(!DashboardCertificateSchema.safeParse({ ...INVALID, track: "data_engineer" }).success, "strict: an invalid one carries no record field");
  });
});
