// `certificate.listMine` against a real FastAPI over HTTP. Driven by
// `apps/api/tests/test_certificate_list_bff.py`, which starts the production app on a disposable PostgreSQL
// built by the migrations, issues the owner's certificates through `POST /certificate/generate` (the passes
// seeded by SQL: D-03 is open), tampers with one stored row, and passes the two logged-in sessions and the
// list FastAPI must answer, in order, as JSON in `ATTEST_CERTIFICATE_LIST_INTEGRATION`; skipped when that
// variable is unset, as in a plain `pnpm test`.
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { TRPCError } from "@trpc/server";

import type { CertificateListInput, ListedCertificate } from "@/schemas/certificateList";
import { appRouter } from "@/server/api/root";
import { ApiError } from "@/server/utils/fastapi/errors";

interface Fixture {
  origin: string;
  ownerCookie: string;
  otherCookie: string;
  /** The owner's certificates as FastAPI must list them: newest first, then by hash, descending. */
  expected: ListedCertificate[];
  tamperedHash: string;
  /** The same app with no database configured. */
  unwiredApiUrl: string;
}

const raw = process.env.ATTEST_CERTIFICATE_LIST_INTEGRATION;
const fixture: Fixture | null = raw ? (JSON.parse(raw) as Fixture) : null;

function list(cookie: string | null, input: CertificateListInput = {}) {
  if (!fixture) throw new Error("no fixture");
  const forwardHeaders = new Headers({ origin: fixture.origin });
  if (cookie) forwardHeaders.set("cookie", cookie);
  return appRouter.createCaller({ forwardHeaders, setCookies: [] as string[] }).certificate.listMine(input);
}

async function rejection(work: Promise<unknown>): Promise<TRPCError> {
  try {
    await work;
  } catch (error) {
    assert.ok(error instanceof TRPCError, `expected a TRPCError, got ${String(error)}`);
    return error;
  }
  assert.fail("expected the call to fail");
}

describe(
  "certificate.listMine against a running FastAPI",
  { skip: fixture ? false : "ATTEST_CERTIFICATE_LIST_INTEGRATION is not set" },
  () => {
    const owner = fixture?.ownerCookie ?? "";
    const other = fixture?.otherCookie ?? "";
    const expected = fixture?.expected ?? [];

    it("lists the owner's certificates in FastAPI's order on one page, with no next page", async () => {
      assert.equal(expected.length, 3);
      assert.deepEqual(await list(owner), { items: expected, nextCursor: null });
    });

    it("pages through them with the cursor FastAPI gave, each once, in the same order", async () => {
      const first = await list(owner, { limit: 2 });
      assert.equal(first.items.length, 2);
      assert.ok(first.nextCursor);
      const second = await list(owner, { limit: 2, cursor: first.nextCursor });
      assert.equal(second.nextCursor, null);
      assert.deepEqual([...first.items, ...second.items], expected);
    });

    it("walks the list one at a time to the end", async () => {
      const seen: ListedCertificate[] = [];
      let cursor: string | null = null;
      do {
        const page: Awaited<ReturnType<typeof list>> = await list(owner, { limit: 1, cursor });
        assert.ok(page.items.length <= 1);
        seen.push(...page.items);
        cursor = page.nextCursor;
      } while (cursor && seen.length <= expected.length);
      assert.deepEqual(seen, expected);
    });

    it("lists the tampered certificate as invalid, with its hash and assessment id only", async () => {
      const { items } = await list(owner);
      const tampered = items.find((item) => item.certificateHash === fixture?.tamperedHash);
      assert.ok(tampered);
      assert.deepEqual(Object.keys(tampered).sort(), ["assessmentId", "certificateHash", "integrity"]);
      assert.equal(tampered.integrity, "invalid");
      assert.equal(items.filter((item) => item.integrity === "valid").length, 2);
    });

    it("gives another account an empty list, never the owner's certificates", async () => {
      assert.deepEqual(await list(other), { items: [], nextCursor: null });
    });

    it("refuses the owner's cursor to another account as a kept error, not a page", async () => {
      const first = await list(owner, { limit: 1 });
      assert.ok(first.nextCursor);
      const error = await rejection(list(other, { limit: 1, cursor: first.nextCursor }));
      assert.equal(error.code, "UNPROCESSABLE_CONTENT");
      assert.ok(error.cause instanceof ApiError);
      assert.equal(error.cause.code, "VALIDATION_ERROR");
    });

    it("refuses a cursor FastAPI never gave", async () => {
      const error = await rejection(list(owner, { cursor: "not-a-cursor" }));
      assert.equal(error.code, "UNPROCESSABLE_CONTENT");
    });

    it("refuses a request without a session", async () => {
      assert.equal((await rejection(list(null))).code, "UNAUTHORIZED");
    });

    it("answers unavailable, never an empty list, when FastAPI has no database", async () => {
      const wired = process.env.API_URL;
      process.env.API_URL = fixture?.unwiredApiUrl ?? "";
      try {
        const error = await rejection(list(owner));
        assert.equal(error.code, "SERVICE_UNAVAILABLE");
      } finally {
        process.env.API_URL = wired;
      }
    });
  },
);
