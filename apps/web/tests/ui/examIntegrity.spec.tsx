// Camera, fullscreen, tab-switch guards and telemetry (BR-005, BR-021).
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import type { EditorProps } from "@monaco-editor/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ChallengePageClient } from "@/app/assessment/[sessionId]/challengePageClient";
import { InterviewPageClient } from "@/app/assessment/[sessionId]/interview/interviewPageClient";
import { NewAssessmentPageClient } from "@/app/assessment/new/newAssessmentPageClient";
import type { Challenge, Interview } from "@/schemas/assessment";
import type { AssessmentOverview } from "@/schemas/assessmentOverview";

import { router } from "./support/navigation";
import { renderApp, type Script } from "./support/renderApp";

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
const ACCOUNT = { id: ID, email: "candidate@example.com", emailVerified: true };
const OVERVIEW: AssessmentOverview = {
  current: null,
  history: [],
  tracks: [
    { track: "data_engineer", availability: "open" },
    { track: "ai_engineer", availability: "unavailable" },
    { track: "full_stack_engineer", availability: "unavailable" },
  ],
};
const TABLES = [{ name: "orders", columns: [{ name: "id", type: "INTEGER" }], previewRows: [["1"]] }];
const OPEN: Challenge = {
  status: "open",
  id: ID,
  track: "data_engineer",
  deadline: "2026-12-13T13:00:00Z",
  scenario: "Synthetic scenario.",
  parts: [
    { kind: "sql", number: 1, statement: "First statement.", starterCode: "-- part 1", tables: TABLES },
    { kind: "sql", number: 2, statement: "Second statement.", starterCode: "-- part 2", tables: TABLES },
  ],
};
const QUESTION: Interview = {
  status: "question",
  track: "data_engineer",
  question: { number: 1, total: 2, part: 1, quotedCode: "SELECT 1", text: "Why this query?" },
};

type FakeTrack = {
  kind: "video";
  readyState: "live" | "ended";
  enabled: boolean;
  stop: ReturnType<typeof vi.fn>;
  addEventListener: (event: string, listener: () => void) => void;
  removeEventListener: (event: string, listener: () => void) => void;
  end: () => void;
};

function makeFakeStream(): { stream: MediaStream; track: FakeTrack } {
  const listeners = new Set<() => void>();
  const track: FakeTrack = {
    kind: "video",
    readyState: "live",
    enabled: true,
    stop: vi.fn(() => {
      track.readyState = "ended";
    }),
    addEventListener: (event, listener) => {
      if (event === "ended") listeners.add(listener);
    },
    removeEventListener: (event, listener) => {
      if (event === "ended") listeners.delete(listener);
    },
    end: () => {
      track.readyState = "ended";
      for (const listener of [...listeners]) listener();
    },
  };
  const stream = {
    getTracks: () => [track],
    getVideoTracks: () => [track],
  } as unknown as MediaStream;
  return { stream, track };
}

function setupBrowserEnv(options: { fullscreen?: boolean } = {}) {
  const fullscreen = options.fullscreen ?? true;
  const streams: Array<{ stream: MediaStream; track: FakeTrack }> = [];
  const getUserMedia = vi.fn(async () => {
    const created = makeFakeStream();
    streams.push(created);
    return created.stream;
  });

  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    value: { getUserMedia },
  });

  let fsElement: Element | null = null;
  Object.defineProperty(document, "fullscreenEnabled", { configurable: true, value: fullscreen });
  Object.defineProperty(document, "fullscreenElement", {
    configurable: true,
    get: () => fsElement,
  });

  const requestFullscreen = vi.fn(async () => {
    fsElement = document.documentElement;
    document.dispatchEvent(new Event("fullscreenchange"));
  });
  const exitFullscreen = vi.fn(async () => {
    fsElement = null;
    document.dispatchEvent(new Event("fullscreenchange"));
  });

  Object.defineProperty(document.documentElement, "requestFullscreen", {
    configurable: true,
    value: fullscreen ? requestFullscreen : undefined,
  });
  Object.defineProperty(document, "exitFullscreen", {
    configurable: true,
    value: fullscreen ? exitFullscreen : undefined,
  });

  let visibility: DocumentVisibilityState = "visible";
  Object.defineProperty(document, "visibilityState", {
    configurable: true,
    get: () => visibility,
  });

  return {
    streams,
    getUserMedia,
    requestFullscreen,
    exitFullscreen,
    dropFullscreen: () => {
      fsElement = null;
      document.dispatchEvent(new Event("fullscreenchange"));
    },
    setVisibility: (next: DocumentVisibilityState) => {
      visibility = next;
      document.dispatchEvent(new Event("visibilitychange"));
    },
  };
}

afterEach(() => {
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: undefined });
  Object.defineProperty(document, "fullscreenEnabled", { configurable: true, value: false });
  Object.defineProperty(document, "fullscreenElement", { configurable: true, value: null });
  Object.defineProperty(document.documentElement, "requestFullscreen", { configurable: true, value: undefined });
  Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
});

describe("before starting camera check (BR-021)", () => {
  it("blocks Gerar desafio when camera permission is denied and unlocks after Tentar de novo succeeds", async () => {
    const env = setupBrowserEnv();
    env.getUserMedia.mockRejectedValueOnce(Object.assign(new Error("denied"), { name: "NotAllowedError" }));

    const { user } = renderApp(<NewAssessmentPageClient />, {
      "auth.getSession": () => ACCOUNT,
      "assessment.getOverview": () => OVERVIEW,
      "assessment.startAssessment": () => ({ status: "started", assessmentId: ID }),
    });

    await user.click(await screen.findByRole("button", { name: "Continuar" }));

    const generate = await screen.findByRole<HTMLButtonElement>("button", { name: "Gerar desafio" });
    await waitFor(() => expect(generate.disabled).toBe(true));
    expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeTruthy();
    expect(env.getUserMedia).toHaveBeenCalledWith({ video: true, audio: false });

    await user.click(screen.getByRole("button", { name: "Tentar de novo" }));
    await waitFor(() => expect(generate.disabled).toBe(false));
    // Test stream released once check succeeds.
    expect(env.streams[0]?.track.stop).toHaveBeenCalled();

    await user.click(generate);
    await waitFor(() => expect(router.push).toHaveBeenCalledWith(`/assessment/${ID}`));
  });

  it("blocks Gerar desafio when the browser has no camera device", async () => {
    const env = setupBrowserEnv();
    env.getUserMedia.mockRejectedValueOnce(Object.assign(new Error("none"), { name: "NotFoundError" }));

    const { user } = renderApp(<NewAssessmentPageClient />, {
      "auth.getSession": () => ACCOUNT,
      "assessment.getOverview": () => OVERVIEW,
    });

    await user.click(await screen.findByRole("button", { name: "Continuar" }));
    const generate = await screen.findByRole<HTMLButtonElement>("button", { name: "Gerar desafio" });
    await waitFor(() => expect(generate.disabled).toBe(true));
    expect(await screen.findByRole("button", { name: "Tentar de novo" })).toBeTruthy();
  });
});

describe("challenge integrity guard (BR-021)", () => {
  function openChallenge(script: Script = {}) {
    return renderApp(<ChallengePageClient sessionId={ID} />, {
      "auth.getSession": () => null,
      "assessment.getChallenge": () => OPEN,
      ...script,
    });
  }

  it("requires Entrar na prova, hides content inert behind it, enters camera+fullscreen in one click, and asks again on reload", async () => {
    const env = setupBrowserEnv();
    const { user, unmount } = openChallenge();

    const enter = await screen.findByRole("button", { name: "Entrar na prova" });
    const protectedArea = document.querySelector("[data-exam-content]");
    expect(protectedArea?.hasAttribute("inert")).toBe(true);
    expect(protectedArea?.getAttribute("aria-hidden")).toBe("true");

    await user.click(enter);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Entrar na prova" })).toBeNull());
    expect(env.getUserMedia).toHaveBeenCalledWith({ video: true, audio: false });
    expect(env.requestFullscreen).toHaveBeenCalledTimes(1);
    expect(protectedArea?.hasAttribute("inert")).toBe(false);
    expect(document.querySelector("video")).not.toBeNull();

    unmount();
    expect(env.streams[0]?.track.stop).toHaveBeenCalled();

    // Reloading shows Entrar na prova again.
    openChallenge();
    expect(await screen.findByRole("button", { name: "Entrar na prova" })).toBeTruthy();
  });

  it("covers the challenge when leaving fullscreen or camera stops, keeps code intact, and restores on Voltar para a prova", async () => {
    const env = setupBrowserEnv();
    const { user } = openChallenge();
    await user.click(await screen.findByRole("button", { name: "Entrar na prova" }));

    const editor = await screen.findByLabelText<HTMLTextAreaElement>("Editor SQL da parte 1");
    fireEvent.change(editor, { target: { value: "SELECT 99" } });

    act(() => env.dropFullscreen());
    expect(await screen.findByRole("button", { name: "Voltar para a prova" })).toBeTruthy();
    expect(document.querySelector("[data-exam-content]")?.hasAttribute("inert")).toBe(true);

    await user.click(screen.getByRole("button", { name: "Voltar para a prova" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Voltar para a prova" })).toBeNull());
    expect(editor.value).toBe("SELECT 99");

    // Camera track ends unexpectedly -> overlay returns.
    act(() => env.streams[0]?.track.end());
    expect(await screen.findByRole("button", { name: "Voltar para a prova" })).toBeTruthy();
  });

  it("counts one switch when visibilitychange and blur fire together, and ignores clicks inside documentation iframe", async () => {
    const env = setupBrowserEnv();
    const { user, sentTo } = openChallenge({
      "assessment.submitSolution": () => ({ status: "submitted" }),
    });
    await user.click(await screen.findByRole("button", { name: "Entrar na prova" }));

    // Open documentation panel and focus inside iframe -> blur must NOT count as leaving or show overlay.
    await user.click(screen.getByRole("button", { name: /^Documentação de / }));
    const iframe = document.querySelector<HTMLIFrameElement>('iframe[data-documentation-frame="true"]');
    expect(iframe).not.toBeNull();
    Object.defineProperty(document, "activeElement", { configurable: true, get: () => iframe });
    act(() => {
      window.dispatchEvent(new Event("blur"));
    });
    expect(screen.queryByRole("button", { name: "Voltar para a prova" })).toBeNull();

    // Reset activeElement to body and simulate switching tab (both blur and visibilitychange fire together).
    Object.defineProperty(document, "activeElement", { configurable: true, get: () => document.body });
    act(() => {
      window.dispatchEvent(new Event("blur"));
      env.setVisibility("hidden");
    });
    act(() => {
      env.setVisibility("visible");
      window.dispatchEvent(new Event("focus"));
    });

    expect(await screen.findByRole("button", { name: "Voltar para a prova" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Voltar para a prova" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Voltar para a prova" })).toBeNull());

    // Paste in editor and submit to inspect telemetry (BR-005).
    const editor = screen.getByLabelText<HTMLTextAreaElement>("Editor SQL da parte 1");
    fireEvent.paste(editor, {
      clipboardData: { getData: () => "SELECT id FROM orders" },
    });
    fireEvent.change(editor, { target: { value: "SELECT id FROM orders" } });

    await user.click(screen.getByRole("button", { name: "Enviar solução" }));
    const dialog = await screen.findByRole("alertdialog");
    await user.click(within(dialog).getByRole("button", { name: "Enviar solução" }));

    await waitFor(() => expect(sentTo("assessment.submitSolution")).toHaveLength(1));
    const payload = sentTo("assessment.submitSolution")[0] as {
      telemetry?: { paste_count: number; pasted_snippets: string[]; tab_switches: number; time_spent_seconds: number };
    };
    expect(payload.telemetry?.tab_switches).toBe(1);
    expect(payload.telemetry?.paste_count).toBe(1);
    expect(payload.telemetry?.pasted_snippets).toEqual(["SELECT id FROM orders"]);
    expect(typeof payload.telemetry?.time_spent_seconds).toBe("number");
  });

  it("allows entering with camera only when fullscreen is unsupported (iPhone)", async () => {
    const env = setupBrowserEnv({ fullscreen: false });
    const { user } = openChallenge();

    await user.click(await screen.findByRole("button", { name: "Entrar na prova" }));
    await waitFor(() => expect(screen.queryByRole("button", { name: "Entrar na prova" })).toBeNull());
    expect(env.getUserMedia).toHaveBeenCalledWith({ video: true, audio: false });
    expect(env.requestFullscreen).not.toHaveBeenCalled();
    expect(document.querySelector("[data-exam-content]")?.hasAttribute("inert")).toBe(false);
  });
});

describe("interview integrity guard (BR-021)", () => {
  it("requires Entrar na prova, blocks behind overlay when fullscreen drops, and stops camera on unmount", async () => {
    const env = setupBrowserEnv();
    const { user, unmount } = renderApp(<InterviewPageClient sessionId={ID} />, {
      "auth.getSession": () => null,
      "assessment.getInterview": () => QUESTION,
    });

    const enter = await screen.findByRole("button", { name: "Entrar na prova" });
    expect(document.querySelector("[data-exam-content]")?.hasAttribute("inert")).toBe(true);

    await user.click(enter);
    await waitFor(() => expect(screen.queryByRole("button", { name: "Entrar na prova" })).toBeNull());
    expect(document.querySelector("[data-exam-content]")?.hasAttribute("inert")).toBe(false);

    act(() => env.dropFullscreen());
    expect(await screen.findByRole("button", { name: "Voltar para a prova" })).toBeTruthy();

    unmount();
    expect(env.streams[0]?.track.stop).toHaveBeenCalled();
  });
});
