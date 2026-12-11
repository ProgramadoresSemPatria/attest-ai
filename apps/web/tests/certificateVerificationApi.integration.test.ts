// The BFF against a real FastAPI over HTTP. Driven by `apps/api/tests/test_certificate_verification_bff.py`,
// which seeds a disposable PostgreSQL database, starts uvicorn and passes the cases as JSON in
// `ATTEST_BFF_INTEGRATION`; skipped when that variable is unset, as in a plain `pnpm test`.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { describe, it } from "node:test";

import type { CertificateVerificationResult } from "@/schemas/certificateVerification";
import { verifyCertificate } from "@/server/services/certificateVerification";

interface Case {
  /** Printed as the test name: never the identifier, which is a bearer link. */
  label: string;
  id: string;
  expected: CertificateVerificationResult;
  /** Whether FastAPI answers at all, and so must send `Cache-Control: no-store`. */
  answers: boolean;
}

/** Storage changes between two reads in this process: the second read must see it. */
interface Change {
  id: string;
  before: CertificateVerificationResult;
  after: CertificateVerificationResult;
  /** The command that changes storage (argv), run by this process between the two reads. */
  command: [string, ...string[]];
}

interface Fixture {
  cases: Case[];
  change?: Change;
}

const raw = process.env.ATTEST_BFF_INTEGRATION;
const fixture: Fixture = raw ? (JSON.parse(raw) as Fixture) : { cases: [] };

describe("verifyCertificate against a running FastAPI", { skip: raw ? false : "ATTEST_BFF_INTEGRATION is not set" }, () => {
  for (const testCase of fixture.cases) {
    it(testCase.label, async () => {
      assert.deepEqual(await verifyCertificate(testCase.id), testCase.expected);
    });

    if (testCase.answers) {
      it(`${testCase.label}: FastAPI answers no-store`, async () => {
        const response = await fetch(`${process.env.API_URL}/api/v1/certificate/${testCase.id}`, { cache: "no-store" });
        assert.equal(response.headers.get("cache-control"), "no-store");
      });
    }
  }

  const change = fixture.change;
  if (change) {
    it("sees a storage change at once: nothing kept between reads", async () => {
      assert.deepEqual(await verifyCertificate(change.id), change.before);
      const [command, ...args] = change.command;
      execFileSync(command, args, { stdio: "inherit" });
      assert.deepEqual(await verifyCertificate(change.id), change.after);
    });
  }
});
