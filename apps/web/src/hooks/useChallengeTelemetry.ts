"use client";

import { useEffect, useRef } from "react";

import type { ChallengeTelemetry } from "@/schemas/assessment";
import {
  clearTelemetry,
  readTelemetry,
  type TelemetryRecord,
  toTelemetry,
  withPaste,
  withTabSwitch,
  writeTelemetry,
} from "@/utils/challengeTelemetry";

/**
 * Records, while the challenge is open, each paste into an editor and each time the page is left, and gives
 * what goes with the submission (BR-005). The time counts from when this browser first opened the challenge.
 * Only `visibilitychange` counts as leaving: the documentation is inside the page (D-13), and clicking into it
 * moves the focus away from the window without leaving. A reload or a close hides the page too, after
 * `pagehide`: that is not counted.
 *
 * The functions it returns read the record through a ref, so one taken at an earlier render stays correct.
 */
export function useChallengeTelemetry(sessionId: string) {
  const record = useRef<TelemetryRecord | null>(null);

  useEffect(() => {
    record.current ??= readTelemetry(sessionId, Date.now());
    let unloading = false;
    function handlePageHide() {
      unloading = true;
    }
    // Back from the browser's page cache: leaving counts again.
    function handlePageShow() {
      unloading = false;
    }
    function handleVisibility() {
      if (unloading || document.visibilityState !== "hidden" || !record.current) return;
      record.current = withTabSwitch(record.current);
      writeTelemetry(sessionId, record.current);
    }
    window.addEventListener("pagehide", handlePageHide);
    window.addEventListener("pageshow", handlePageShow);
    document.addEventListener("visibilitychange", handleVisibility);
    return () => {
      window.removeEventListener("pagehide", handlePageHide);
      window.removeEventListener("pageshow", handlePageShow);
      document.removeEventListener("visibilitychange", handleVisibility);
    };
  }, [sessionId]);

  function current(): TelemetryRecord {
    record.current ??= readTelemetry(sessionId, Date.now());
    return record.current;
  }

  return {
    recordPaste(text: string) {
      record.current = withPaste(current(), text);
      writeTelemetry(sessionId, record.current);
    },
    snapshot(): ChallengeTelemetry {
      return toTelemetry(current(), Date.now());
    },
    clear() {
      record.current = null;
      clearTelemetry(sessionId);
    },
  };
}
