// The challenge screen with two SQL parts: drafts, runs, the confirmation and the one submission. Monaco does not
// run in jsdom, so its place is taken by a textarea; the real editor is covered in Chrome
// (`tests/assessmentChallenge.e2e.test.ts`).
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { EditorProps } from "@monaco-editor/react";
import { describe, expect, it, vi } from "vitest";

import { ChallengePageClient } from "@/app/assessment/[sessionId]/challengePageClient";
import type { Challenge, SubmitOutcome } from "@/schemas/assessment";

import { redirect, router } from "./support/navigation";
import { mockExamBrowser } from "./support/examBrowser";
import { apiError, held, renderApp, type Script } from "./support/renderApp";

vi.mock("@monaco-editor/react", () => ({
  default: ({ value, onChange, options }: EditorProps) => (
    <textarea
      aria-label={options?.ariaLabel}
      readOnly={options?.readOnly}
      value={value}
      onChange={(event) => onChange?.(event.target.value, {} as never)}
    />
  ),
}));

const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
const TABLES = [{ name: "orders", columns: [{ name: "id", type: "INTEGER" }], previewRows: [["1"]] }];
const OPEN: Challenge = {
  status: "open",
  id: ID,
  track: "data_engineer",
  deadline: null,
  scenario: "Synthetic scenario.",
  parts: [
    { kind: "sql", number: 1, statement: "First statement.", starterCode: "-- part 1", tables: TABLES },
    { kind: "sql", number: 2, statement: "Second statement.", starterCode: "-- part 2", tables: TABLES },
  ],
};

async function openChallenge(script: Script = {}) {
  mockExamBrowser();
  const app = renderApp(<ChallengePageClient sessionId={ID} />, {
    "auth.getSession": () => null,
    "assessment.getChallenge": () => OPEN,
    ...script,
  });
  await app.user.click(await screen.findByRole("button", { name: "Entrar na prova" }));
  await waitFor(() => expect(screen.queryByRole("button", { name: "Entrar na prova" })).toBeNull());
  await screen.findByLabelText("Editor SQL da parte 1");
  return app;
}

// Every part stays mounted: the one not shown is found by its label all the same.
const editor = (part: number) => screen.getByLabelText<HTMLTextAreaElement>(`Editor SQL da parte ${part}`);
const write = (part: number, code: string) => fireEvent.change(editor(part), { target: { value: code } });

async function submit(user: Awaited<ReturnType<typeof openChallenge>>["user"]) {
  await user.click(screen.getByRole("button", { name: "Enviar solução" }));
  const dialog = await screen.findByRole("alertdialog");
  await user.click(within(dialog).getByRole("button", { name: "Enviar solução" }));
}

describe("drafts (BR-020)", () => {
  it("seeds each editor with its part's starter code", async () => {
    await openChallenge();
    expect([editor(1).value, editor(2).value]).toEqual(["-- part 1", "-- part 2"]);
  });

  it("keeps each part's code while moving between parts and after a reload", async () => {
    const { user, unmount } = await openChallenge();
    write(1, "SELECT 1");
    await user.click(screen.getByRole("tab", { name: "Parte 2" }));
    write(2, "SELECT 2");
    await user.click(screen.getByRole("tab", { name: "Parte 1" }));
    expect(editor(1).value).toBe("SELECT 1");

    unmount();
    await openChallenge();
    expect([editor(1).value, editor(2).value]).toEqual(["SELECT 1", "SELECT 2"]);
  });

  it("starts from the starter code when the stored drafts are broken", async () => {
    window.localStorage.setItem(`@attest:challenge-drafts:${ID}`, "{broken");
    await openChallenge();
    expect(editor(1).value).toBe("-- part 1");
  });
});

describe("running a part (BR-019)", () => {
  it("runs the code in that part's editor, shows its rows and submits nothing", async () => {
    const { user, sentTo } = await openChallenge({
      "assessment.runPart": () => ({ visiblePass: true, error: null, rows: [["paid", null]], truncated: false }),
    });
    write(1, "SELECT 1");
    await user.click(screen.getByRole("button", { name: "Executar" }));
    expect(await screen.findByText("Passou nas verificações visíveis.")).toBeTruthy();
    expect(screen.getByRole("cell", { name: "paid" })).toBeTruthy();
    expect(screen.getByRole("cell", { name: "NULL" })).toBeTruthy();
    expect(sentTo("assessment.runPart")).toEqual([{ sessionId: ID, part: 1, code: "SELECT 1" }]);
    expect(sentTo("assessment.submitSolution")).toEqual([]);
  });

  it("says when the run limit is reached (BR-010)", async () => {
    const { user } = await openChallenge({
      "assessment.runPart": () => {
        throw apiError(429, "TOO_MANY_ATTEMPTS");
      },
    });
    await user.click(screen.getByRole("button", { name: "Executar" }));
    expect(await screen.findByText(/^Muitas tentativas\./)).toBeTruthy();
  });
});

describe("submission (BR-004, BR-020)", () => {
  it("sends nothing until it is confirmed, and names the unanswered part without blocking it", async () => {
    const { user, sentTo } = await openChallenge();
    write(1, "SELECT 1");
    write(2, "   ");
    expect(screen.getByRole("tab", { name: /^Parte 2\s*· vazia$/ })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Enviar solução" }));
    const dialog = await screen.findByRole("alertdialog");
    expect(within(dialog).getByText(/^A parte 2 está sem resposta/)).toBeTruthy();
    await user.click(within(dialog).getByRole("button", { name: "Continuar editando" }));
    await waitFor(() => expect(screen.queryByRole("alertdialog")).toBeNull());
    expect(sentTo("assessment.submitSolution")).toEqual([]);
  });

  it("sends every part once, locks the editors meanwhile, then clears the drafts and opens the interview", async () => {
    const { answer, release } = held<SubmitOutcome>();
    const { user, sentTo } = await openChallenge({ "assessment.submitSolution": () => answer });
    write(1, "SELECT 1");
    write(2, "SELECT 2");
    await submit(user);
    const sending = await screen.findByRole<HTMLButtonElement>("button", { name: "Enviando…" });
    expect(sending.disabled).toBe(true);
    expect(editor(1).readOnly).toBe(true);

    release({ status: "submitted" });
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/assessment/${ID}/interview`));
    // The telemetry goes too, with the time spent (whatever it was).
    expect(sentTo("assessment.submitSolution")).toMatchObject([
      { sessionId: ID, solutions: ["SELECT 1", "SELECT 2"], telemetry: { pasteCount: 0, pastedSnippets: [], tabSwitches: 0 } },
    ]);
    // The drafts and the telemetry are gone.
    expect(window.localStorage.length).toBe(0);
  });

  it("goes to the results when no part had an answer", async () => {
    const { user } = await openChallenge({ "assessment.submitSolution": () => ({ status: "finished" }) });
    await submit(user);
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/results/${ID}`));
  });

  it("keeps the code in the editor and in the browser when the send fails", async () => {
    const { user } = await openChallenge({
      "assessment.submitSolution": () => {
        throw apiError(503, "SERVICE_UNAVAILABLE");
      },
    });
    write(1, "SELECT 1");
    await submit(user);
    expect(await screen.findByText("Sua solução não foi enviada.")).toBeTruthy();
    expect(editor(1).value).toBe("SELECT 1");
    expect(editor(1).readOnly).toBe(false);
    expect(window.localStorage.getItem(`@attest:challenge-drafts:${ID}`)).not.toBeNull();
    expect(window.localStorage.getItem(`@attest:challenge-telemetry:${ID}`)).not.toBeNull();
    expect(router.push).not.toHaveBeenCalled();
  });

  it("sends the same solutions again while another request runs them, and follows its result", async () => {
    const outcomes: SubmitOutcome[] = [{ status: "running" }, { status: "already_submitted" }];
    const { user, sentTo } = await openChallenge({
      "assessment.submitSolution": () => outcomes.shift() ?? { status: "running" },
    });
    write(1, "SELECT 1");
    await submit(user);
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/assessment/${ID}/interview`), { timeout: 4000 });
    const [first, second, ...more] = sentTo("assessment.submitSolution");
    expect(second).toEqual(first);
    expect(more).toEqual([]);
  });
});

describe("where the page goes", () => {
  it.each([
    ["a submitted assessment", "submitted", `/assessment/${ID}/interview`],
    ["an ended assessment", "ended", `/results/${ID}`],
  ] as const)("sends %s to its own page", async (_name, status, url) => {
    renderApp(<ChallengePageClient sessionId={ID} />, {
      "auth.getSession": () => null,
      "assessment.getChallenge": () => ({ status, id: ID, track: "data_engineer" }),
    });
    await waitFor(() => expect(redirect).toHaveBeenCalledWith(url));
  });

  it("sends a lost session to the login", async () => {
    renderApp(<ChallengePageClient sessionId={ID} />, {
      "auth.getSession": () => null,
      "assessment.getChallenge": () => {
        throw apiError(401, "UNAUTHENTICATED");
      },
    });
    await waitFor(() => expect(redirect).toHaveBeenCalledWith("/login"));
  });

  it("says when the assessment is not the candidate's, with no retry", async () => {
    renderApp(<ChallengePageClient sessionId={ID} />, {
      "auth.getSession": () => null,
      "assessment.getChallenge": () => {
        throw apiError(404, "NOT_FOUND");
      },
    });
    expect(await screen.findByText("Avaliação não encontrada.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Tentar de novo" })).toBeNull();
  });
});

describe("timer (BR-017)", () => {
  it("counts down to the server's deadline and still lets the candidate send after it", async () => {
    mockExamBrowser();
    vi.useFakeTimers({ now: new Date("2026-12-13T12:00:00Z") });
    renderApp(<ChallengePageClient sessionId={ID} />, {
      "auth.getSession": () => null,
      "assessment.getChallenge": () => ({ ...OPEN, deadline: "2026-12-13T12:01:05Z" }),
    });
    await act(() => vi.advanceTimersByTimeAsync(0));
    fireEvent.click(screen.getByRole("button", { name: "Entrar na prova" }));
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(screen.getByRole("timer").textContent).toBe("01:05");
    await act(() => vi.advanceTimersByTimeAsync(5_000));
    expect(screen.getByRole("timer").textContent).toBe("01:00");
    await act(() => vi.advanceTimersByTimeAsync(61_000));
    expect(screen.getByRole("timer").textContent).toBe("Tempo esgotado: envie agora");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Enviar solução" }).disabled).toBe(false);
  });
});

describe("documentation (BR-005, D-13)", () => {
  const frame = () => screen.queryByTitle<HTMLIFrameElement>("Documentação oficial de DuckDB SQL");

  it("loads the track's documentation only once asked for, beside the editors, and keeps it when closed", async () => {
    const { user } = await openChallenge();
    expect(frame()).toBeNull();

    const toggle = screen.getByRole("button", { name: "Documentação de DuckDB SQL" });
    await user.click(toggle);
    const opened = frame();
    expect(opened?.getAttribute("src")).toBe("https://duckdb.org/docs/stable/sql/introduction");
    expect(toggle.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByLabelText("Editor SQL da parte 1")).toBeTruthy();

    // The frame cannot open a window or navigate the challenge away.
    const sandbox = opened?.getAttribute("sandbox") ?? "";
    expect(sandbox).not.toMatch(/allow-popups|allow-top-navigation/);

    await user.click(screen.getByRole("button", { name: "Fechar documentação" }));
    expect(screen.getByRole("button", { name: "Documentação de DuckDB SQL" }).getAttribute("aria-pressed")).toBe("false");
    expect(frame()).toBe(opened);
  });

  it("is one more view on a phone, and goes back to its first page on request", async () => {
    const { user } = await openChallenge();
    const views = screen.getByRole("group", { name: "O que mostrar da parte" });
    await user.click(within(views).getByRole("button", { name: "Docs" }));
    expect(within(views).getByRole("button", { name: "Docs" }).getAttribute("aria-pressed")).toBe("true");
    const first = frame();
    expect(first).not.toBeNull();

    await user.click(screen.getByRole("button", { name: "Voltar ao início" }));
    expect(frame()).not.toBe(first);
    expect(frame()?.getAttribute("src")).toBe("https://duckdb.org/docs/stable/sql/introduction");
  });
});

describe("telemetry (BR-005)", () => {
  function setVisibility(state: DocumentVisibilityState) {
    Object.defineProperty(document, "visibilityState", { configurable: true, get: () => state });
    document.dispatchEvent(new Event("visibilitychange"));
  }

  it("counts each time the page is left, keeps it in the browser, and sends it with the solutions", async () => {
    const { user, sentTo } = await openChallenge({ "assessment.submitSolution": () => ({ status: "submitted" }) });
    try {
      setVisibility("hidden");
      setVisibility("visible");
      setVisibility("hidden");
      setVisibility("visible");
    } finally {
      Reflect.deleteProperty(document, "visibilityState");
    }
    const stored = window.localStorage.getItem(`@attest:challenge-telemetry:${ID}`) ?? "";
    expect(stored).toContain('"tabSwitches":2');

    await submit(user);
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/assessment/${ID}/interview`));
    expect(sentTo("assessment.submitSolution")).toMatchObject([
      { telemetry: { pasteCount: 0, pastedSnippets: [], tabSwitches: 2 } },
    ]);
  });

  it("does not count the page hidden by a reload or a close, and counts again once it is back", async () => {
    await openChallenge();
    try {
      window.dispatchEvent(new Event("pagehide"));
      setVisibility("hidden");
      window.dispatchEvent(new Event("pageshow"));
      setVisibility("visible");
      setVisibility("hidden");
    } finally {
      Reflect.deleteProperty(document, "visibilityState");
    }
    expect(window.localStorage.getItem(`@attest:challenge-telemetry:${ID}`)).toContain('"tabSwitches":1');
  });

  it("goes on from what this browser recorded before a reload", async () => {
    const startedAt = Date.now() - 90_000;
    window.localStorage.setItem(
      `@attest:challenge-telemetry:${ID}`,
      JSON.stringify({ startedAt, pasteCount: 1, pastedSnippets: ["SELECT 42"], tabSwitches: 3 }),
    );
    const { user, sentTo } = await openChallenge({ "assessment.submitSolution": () => ({ status: "submitted" }) });
    await submit(user);
    await waitFor(() => expect(sentTo("assessment.submitSolution")).toHaveLength(1));
    const [sent] = sentTo("assessment.submitSolution");
    expect(sent).toMatchObject({ telemetry: { pasteCount: 1, pastedSnippets: ["SELECT 42"], tabSwitches: 3 } });
    expect((sent as { telemetry: { timeSpentSeconds: number } }).telemetry.timeSpentSeconds).toBeGreaterThanOrEqual(90);
  });
});
