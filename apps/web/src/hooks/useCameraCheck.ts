"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type CameraCheckStatus = "checking" | "granted" | "denied" | "unavailable";

function classifyCameraError(error: unknown): "denied" | "unavailable" {
  const name = error instanceof Error ? error.name : "";
  if (
    name === "NotFoundError" ||
    name === "DevicesNotFoundError" ||
    name === "OverconstrainedError" ||
    name === "NotReadableError"
  ) {
    return "unavailable";
  }
  return "denied";
}

function stopStream(stream: MediaStream) {
  for (const track of stream.getTracks()) track.stop();
}

/**
 * Verifies video-only camera access on the "Antes de começar" step before generating a challenge (BR-021).
 * Releases the test stream as soon as access is confirmed; never records, captures or transmits video.
 */
export function useCameraCheck(active: boolean) {
  const [status, setStatus] = useState<CameraCheckStatus>("checking");
  const [attempt, setAttempt] = useState(0);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  useEffect(() => {
    if (!active) return;
    let cancelled = false;

    async function check() {
      await Promise.resolve();
      if (typeof navigator === "undefined" || !navigator.mediaDevices?.getUserMedia) {
        if (!cancelled && mountedRef.current) setStatus("unavailable");
        return;
      }
      try {
        const stream = await navigator.mediaDevices.getUserMedia({ video: true, audio: false });
        stopStream(stream);
        if (!cancelled && mountedRef.current) setStatus("granted");
      } catch (error) {
        if (!cancelled && mountedRef.current) setStatus(classifyCameraError(error));
      }
    }

    void check();
    return () => {
      cancelled = true;
    };
  }, [active, attempt]);

  const retry = useCallback(() => {
    setStatus("checking");
    setAttempt((count) => count + 1);
  }, []);

  return { status, retry };
}
