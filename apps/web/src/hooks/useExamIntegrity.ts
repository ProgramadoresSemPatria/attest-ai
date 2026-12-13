"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { TELEMETRY_COUNT_MAX } from "@/schemas/assessment";

export type ExamBlockReason = "initial" | "fullscreen" | "camera" | "focus" | null;

function isFullscreenSupported(): boolean {
  if (typeof document === "undefined") return false;
  return Boolean(document.fullscreenEnabled) && typeof document.documentElement?.requestFullscreen === "function";
}

function isDocumentationFrame(element: Element | null): boolean {
  return element instanceof HTMLIFrameElement && element.dataset.documentationFrame === "true";
}

function hasLiveVideo(stream: MediaStream | null): boolean {
  if (!stream) return false;
  return stream.getVideoTracks().some((track) => track.readyState === "live" && track.enabled);
}

function stopStream(stream: MediaStream | null) {
  if (!stream) return;
  for (const track of stream.getTracks()) track.stop();
}

function cameraErrorMessage(error: unknown): string {
  const name = error instanceof Error ? error.name : "";
  if (
    name === "NotFoundError" ||
    name === "DevicesNotFoundError" ||
    name === "OverconstrainedError" ||
    name === "NotReadableError"
  ) {
    return "Nenhuma câmera disponível foi encontrada. Conecte ou libere uma câmera para entrar na prova.";
  }
  return "Permita o acesso à câmera (somente vídeo) para entrar na prova.";
}

function computeBlockReason(state: {
  active: boolean;
  entered: boolean;
  cameraActive: boolean;
  fullscreenSupported: boolean;
  inFullscreen: boolean;
  needsReturn: boolean;
}): ExamBlockReason {
  if (!state.active) return null;
  if (!state.entered) return "initial";
  if (!state.cameraActive) return "camera";
  if (state.fullscreenSupported && !state.inFullscreen) return "fullscreen";
  if (state.needsReturn) return "focus";
  return null;
}

type AcquireOutcome = {
  stream: MediaStream | null;
  cameraOk: boolean;
  fullscreenOk: boolean;
  error: string | null;
};

/** Requests camera (video only) and fullscreen in the same user click so both preserve user activation. */
async function acquireExamAccess(currentStream: MediaStream | null): Promise<AcquireOutcome> {
  const fsSupported = isFullscreenSupported();
  const fsPromise = fsSupported && !document.fullscreenElement ? document.documentElement.requestFullscreen() : Promise.resolve();
  const needsCamera = !hasLiveVideo(currentStream);
  const cameraPromise = needsCamera
    ? typeof navigator !== "undefined" && navigator.mediaDevices?.getUserMedia
      ? navigator.mediaDevices.getUserMedia({ video: true, audio: false })
      : Promise.reject(Object.assign(new Error("no mediaDevices"), { name: "NotFoundError" }))
    : Promise.resolve(currentStream);

  const [cameraResult, fsResult] = await Promise.allSettled([cameraPromise, fsPromise]);

  let stream = currentStream;
  let cameraOk = false;
  let error: string | null = null;

  if (cameraResult.status === "fulfilled" && cameraResult.value) {
    stream = cameraResult.value;
    cameraOk = hasLiveVideo(stream);
    if (!cameraOk) error = "A câmera foi desligada. Libere a câmera para continuar na prova.";
  } else if (cameraResult.status === "rejected") {
    error = cameraErrorMessage(cameraResult.reason);
  }

  const fullscreenOk = !fsSupported || Boolean(document.fullscreenElement);
  if (fsResult.status === "rejected" || !fullscreenOk) {
    error ??= "Ative a tela cheia para continuar na prova.";
  }

  return { stream, cameraOk, fullscreenOk, error };
}

function subscribeVideoEnded(stream: MediaStream, onEnded: () => void): () => void {
  const tracks = stream.getVideoTracks();
  for (const track of tracks) track.addEventListener("ended", onEnded);
  return () => {
    for (const track of tracks) track.removeEventListener("ended", onEnded);
  };
}

/**
 * Guards the challenge and interview screens with local-only camera, fullscreen (when supported) and
 * tab/window switch detection (BR-005, BR-021).
 */
export function useExamIntegrity(active: boolean) {
  const [entered, setEntered] = useState(false);
  const [cameraStream, setCameraStream] = useState<MediaStream | null>(null);
  const [cameraActive, setCameraActive] = useState(false);
  const [inFullscreen, setInFullscreen] = useState(false);
  const [needsReturn, setNeedsReturn] = useState(false);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [tabSwitches, setTabSwitches] = useState(0);

  const streamRef = useRef<MediaStream | null>(null);
  const enteredRef = useRef(false);
  const isAwayRef = useRef(false);
  const tabSwitchesRef = useRef(0);
  const mountedRef = useRef(true);

  const fullscreenSupported = active ? isFullscreenSupported() : false;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      stopStream(streamRef.current);
      streamRef.current = null;
      if (typeof document !== "undefined" && document.fullscreenElement && typeof document.exitFullscreen === "function") {
        void document.exitFullscreen().catch(() => {});
      }
    };
  }, []);

  useEffect(() => {
    if (!cameraStream) return;
    return subscribeVideoEnded(cameraStream, () => {
      if (!hasLiveVideo(cameraStream)) setCameraActive(false);
    });
  }, [cameraStream]);

  useEffect(() => {
    if (!active) return;

    const recordDeparture = () => {
      if (!enteredRef.current || isAwayRef.current) return;
      isAwayRef.current = true;
      tabSwitchesRef.current = Math.min(TELEMETRY_COUNT_MAX, tabSwitchesRef.current + 1);
      setTabSwitches(tabSwitchesRef.current);
      setNeedsReturn(true);
    };

    const handleFullscreenChange = () => setInFullscreen(Boolean(document.fullscreenElement));
    const handleVisibilityChange = () => {
      if (document.visibilityState === "hidden") recordDeparture();
      else isAwayRef.current = false;
    };
    const handleBlur = () => {
      if (!isDocumentationFrame(document.activeElement)) recordDeparture();
    };
    const handleFocus = () => {
      if (document.visibilityState === "visible") isAwayRef.current = false;
    };

    document.addEventListener("fullscreenchange", handleFullscreenChange);
    document.addEventListener("visibilitychange", handleVisibilityChange);
    window.addEventListener("blur", handleBlur);
    window.addEventListener("focus", handleFocus);

    return () => {
      document.removeEventListener("fullscreenchange", handleFullscreenChange);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      window.removeEventListener("blur", handleBlur);
      window.removeEventListener("focus", handleFocus);
    };
  }, [active]);

  const enter = useCallback(async () => {
    setPending(true);
    setError(null);
    try {
      const outcome = await acquireExamAccess(streamRef.current);
      if (!mountedRef.current) {
        if (outcome.stream && outcome.stream !== streamRef.current) stopStream(outcome.stream);
        return;
      }

      if (outcome.stream && outcome.stream !== streamRef.current) {
        stopStream(streamRef.current);
        streamRef.current = outcome.stream;
        setCameraStream(outcome.stream);
      }

      setCameraActive(outcome.cameraOk);
      setInFullscreen(Boolean(document.fullscreenElement));

      if (outcome.cameraOk && outcome.fullscreenOk) {
        enteredRef.current = true;
        isAwayRef.current = false;
        setEntered(true);
        setNeedsReturn(false);
        setError(null);
      } else {
        setError(outcome.error);
      }
    } finally {
      if (mountedRef.current) setPending(false);
    }
  }, []);

  const reason = computeBlockReason({
    active,
    entered,
    cameraActive,
    fullscreenSupported,
    inFullscreen,
    needsReturn,
  });

  const getTabSwitches = useCallback(() => tabSwitchesRef.current, []);

  return {
    entered,
    blocked: reason !== null,
    reason,
    fullscreenSupported,
    cameraStream,
    pending,
    error,
    tabSwitches,
    getTabSwitches,
    enter,
  };
}
