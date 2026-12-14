import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { homeView } from "@/utils/homeView";

const ACCOUNT = { id: "account-1", email: "ana@example.com", emailVerified: true, hasPassword: true };

describe("homeView", () => {
  it("shows the dashboard to an account, whatever the cookie said (a login just now has no cookie hint)", () => {
    assert.equal(homeView(ACCOUNT, false), "dashboard");
    assert.equal(homeView(ACCOUNT, true), "dashboard");
  });

  it("shows the landing without a session, even with a leftover cookie (expired session, logout)", () => {
    assert.equal(homeView(null, true), "landing");
    assert.equal(homeView(null, false), "landing");
  });

  it("follows the cookie while the session check has no answer: the landing needs no API", () => {
    assert.equal(homeView(undefined, false), "landing");
    assert.equal(homeView(undefined, true), "dashboard");
  });
});
