import { vi } from "vitest";

/** What `redirect()` throws here, as Next's own does: rendering stops and `renderApp`'s boundary takes it. */
export class RedirectError extends Error {
  constructor(readonly url: string) {
    super(`redirect to ${url}`);
  }
}

/** Where the page under test sent the candidate. `setup.ts` puts these behind `next/navigation`. */
export const router = { push: vi.fn<(url: string) => void>(), replace: vi.fn<(url: string) => void>() };
export const redirect = vi.fn<(url: string) => never>();

export function resetNavigation() {
  router.push.mockReset();
  router.replace.mockReset();
  redirect.mockReset().mockImplementation((url) => {
    throw new RedirectError(url);
  });
}
