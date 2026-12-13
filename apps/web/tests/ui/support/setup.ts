import { cleanup, configure } from "@testing-library/react";
import type * as NextNavigation from "next/navigation";
import { toast } from "sonner";
import { afterEach, beforeEach, expect, vi } from "vitest";

import { redirect, resetNavigation, router } from "./navigation";
import { takeUnscriptedCalls } from "./renderApp";

vi.mock("next/navigation", async (importOriginal) => ({
  ...(await importOriginal<typeof NextNavigation>()),
  redirect,
  useRouter: () => router,
  useSearchParams: () => new URLSearchParams(window.location.search),
}));

// How long `findBy` and `waitFor` wait: the 1 s default is tight on a busy CI runner.
configure({ asyncUtilTimeout: 5_000 });

// jsdom draws nothing, so it has no such method; the code input calls it to look for a password manager's badge.
document.elementFromPoint = () => null;

beforeEach(resetNavigation);

afterEach(() => {
  cleanup();
  toast.dismiss();
  window.localStorage.clear();
  window.sessionStorage.clear();
  vi.useRealTimers();
  // A call the test did not script would otherwise read as a server failure the component may hide.
  expect(takeUnscriptedCalls()).toEqual([]);
});
