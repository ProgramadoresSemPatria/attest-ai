// Shared browser API stubs (camera + fullscreen) for Vitest jsdom interaction tests (BR-021).
import { vi } from "vitest";

export function mockExamBrowser() {
  const tracks: Array<{ stop: ReturnType<typeof vi.fn> }> = [];
  const getUserMedia = vi.fn(async () => {
    const track = {
      kind: "video",
      readyState: "live",
      enabled: true,
      stop: vi.fn(),
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    };
    tracks.push(track);
    return { getTracks: () => [track], getVideoTracks: () => [track] } as unknown as MediaStream;
  });

  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: { getUserMedia } });

  let fsElement: Element | null = null;
  Object.defineProperty(document, "fullscreenEnabled", { configurable: true, value: true });
  Object.defineProperty(document, "fullscreenElement", { configurable: true, get: () => fsElement });
  Object.defineProperty(document.documentElement, "requestFullscreen", {
    configurable: true,
    value: vi.fn(async () => {
      fsElement = document.documentElement;
      document.dispatchEvent(new Event("fullscreenchange"));
    }),
  });
  Object.defineProperty(document, "exitFullscreen", {
    configurable: true,
    value: vi.fn(async () => {
      fsElement = null;
      document.dispatchEvent(new Event("fullscreenchange"));
    }),
  });

  return { getUserMedia, tracks };
}
