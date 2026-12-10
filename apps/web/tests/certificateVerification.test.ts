import assert from "node:assert/strict";
import { describe, it } from "node:test";

import {
  certificateVerificationUrl,
  isCertificateId,
  parsePublicOrigin,
} from "@/utils/certificateVerification";

const ID = "0123456789abcdef".repeat(4);
const ORIGIN = "https://attest.example";

describe("isCertificateId", () => {
  it("accepts exactly 64 lowercase hex characters", () => {
    assert.equal(isCertificateId(ID), true);
    assert.equal(isCertificateId("f".repeat(64)), true);
  });

  for (const [name, value] of [
    ["63 characters", ID.slice(1)],
    ["65 characters", `${ID}0`],
    ["upper case", ID.toUpperCase()],
    ["one upper-case letter", `A${ID.slice(1)}`],
    ["a non-hex letter", `g${ID.slice(1)}`],
    ["leading space", ` ${ID.slice(1)}`],
    ["trailing newline", `${ID}\n`],
    ["surrounding whitespace", ` ${ID} `],
    ["a path segment", `${ID.slice(0, 60)}/../`],
    ["a query", `${ID.slice(0, 62)}?x`],
    ["full-width digit", `${String.fromCharCode(0xff10)}${ID.slice(1)}`],
    ["empty string", ""],
  ] as const) {
    it(`refuses ${name} without normalizing it`, () => {
      assert.equal(isCertificateId(value), false);
      assert.throws(() => certificateVerificationUrl(ORIGIN, value), /64 lowercase hex/);
    });
  }

  it("refuses non-strings", () => {
    for (const value of [undefined, null, 1, {}, [ID]]) assert.equal(isCertificateId(value), false);
  });
});

describe("parsePublicOrigin", () => {
  it("accepts a bare https origin, with or without one trailing slash", () => {
    assert.equal(parsePublicOrigin("https://attest.example"), ORIGIN);
    assert.equal(parsePublicOrigin("https://attest.example/"), ORIGIN);
    assert.equal(parsePublicOrigin("https://attest.example:8443"), "https://attest.example:8443");
  });

  it("accepts http only on loopback", () => {
    assert.equal(parsePublicOrigin("http://localhost:3000"), "http://localhost:3000");
    assert.equal(parsePublicOrigin("http://127.0.0.1:3000"), "http://127.0.0.1:3000");
    assert.equal(parsePublicOrigin("http://[::1]:3000"), "http://[::1]:3000");
    assert.equal(parsePublicOrigin("http://attest.example"), null);
    assert.equal(parsePublicOrigin("http://localhost.attest.example"), null);
  });

  for (const value of [
    undefined,
    "",
    "attest.example",
    "//attest.example",
    "not a url",
    "ftp://attest.example",
    "javascript:alert(1)",
    "data:text/html,x",
    "https://attest.example/verify",
    "https://attest.example//",
    "https://attest.example/?x=1",
    "https://attest.example/#x",
    "https://user:pass@attest.example",
    "https://ATTEST.example",
    "https://attest.example:443",
    " https://attest.example",
    "https://attest.example ",
  ]) {
    it(`refuses ${JSON.stringify(value)}`, () => {
      assert.equal(parsePublicOrigin(value), null);
    });
  }
});

describe("certificateVerificationUrl", () => {
  it("is the origin, the verify route and the id, nothing else", () => {
    assert.equal(certificateVerificationUrl(ORIGIN, ID), `https://attest.example/verify/${ID}`);
    assert.equal(
      certificateVerificationUrl("http://localhost:3000", ID),
      `http://localhost:3000/verify/${ID}`,
    );
  });

  it("refuses an origin that parsePublicOrigin would not return as is", () => {
    for (const origin of ["https://attest.example/", "https://attest.example/x", "http://attest.example", ""]) {
      assert.throws(() => certificateVerificationUrl(origin, ID), /public origin/);
    }
  });

  it("never puts the refused id in the error message", () => {
    const secret = `${ID.slice(0, 63)}Z`;
    assert.throws(
      () => certificateVerificationUrl(ORIGIN, secret),
      (error: Error) => !error.message.includes(secret),
    );
  });
});
