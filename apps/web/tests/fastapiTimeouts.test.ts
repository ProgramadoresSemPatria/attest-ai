import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { API_PREFIX, REQUEST_TIMEOUT_MS, requestTimeoutMs } from "@/server/utils/fastapi/config";

const ID = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";

// The values themselves are checked against FastAPI's own in `apps/api/tests/test_ai_route_deadline.py`.
describe("how long the web waits for FastAPI", () => {
  it("waits longer for the grade and the feedback, whatever the assessment's id (BR-018)", () => {
    for (const step of ["report", "feedback"]) {
      assert.equal(requestTimeoutMs("POST", `${API_PREFIX}/assessment/${ID}/${step}`), 70_000);
      assert.equal(requestTimeoutMs("post", `/assessment/${ID}/${step}`), 70_000);
    }
  });

  it("keeps the longer waits of generation and submission", () => {
    assert.equal(requestTimeoutMs("POST", `${API_PREFIX}/challenge/generate`), 150_000);
    assert.equal(requestTimeoutMs("POST", `${API_PREFIX}/challenge/submit`), 60_000);
  });

  it("waits for a run of one part as long as for a submission: both open a sandbox (BR-019)", () => {
    assert.equal(requestTimeoutMs("POST", `${API_PREFIX}/challenge/execute`), 60_000);
  });

  it("keeps the default for every other call on an assessment", () => {
    assert.equal(requestTimeoutMs("GET", `${API_PREFIX}/assessment/${ID}`), REQUEST_TIMEOUT_MS);
    assert.equal(requestTimeoutMs("GET", `${API_PREFIX}/assessment/${ID}/report`), REQUEST_TIMEOUT_MS);
    assert.equal(requestTimeoutMs("POST", `${API_PREFIX}/assessment/${ID}/abandon`), REQUEST_TIMEOUT_MS);
    assert.equal(requestTimeoutMs("POST", `${API_PREFIX}/interview/respond`), REQUEST_TIMEOUT_MS);
  });
});
