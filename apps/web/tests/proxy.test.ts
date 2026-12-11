import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it, mock } from "node:test";

import { unstable_doesMiddlewareMatch } from "next/experimental/testing/server";
import { NextRequest } from "next/server";

import { config, proxy } from "@/proxy";

const ORIGIN = "https://attest.example";
const ID = "0123456789abcdef".repeat(4);
const SESSION = "attest_access=x; attest_refresh=y";

function request(path: string, cookie?: string): NextRequest {
  return new NextRequest(`${ORIGIN}${path}`, { headers: cookie ? { cookie } : {} });
}

function matches(url: string, headers: Record<string, string> = {}): boolean {
  return unstable_doesMiddlewareMatch({ config, nextConfig: {}, url, headers });
}

/** NextResponse.next() answers 200 with this header; a redirect sets location; a rewrite sets this one. */
function passesThrough(response: Response): boolean {
  return response.headers.get("x-middleware-next") === "1";
}

const MALFORMED = [
  ["upper case", ID.toUpperCase()],
  ["63 characters", ID.slice(1)],
  ["65 characters", `${ID}0`],
  ["a non-hex letter", `g${ID.slice(1)}`],
  ["percent-encoded upper case", `%41${ID.slice(1)}`],
  ["percent-encoded space", `%20${ID.slice(1)}`],
  ["a script", "%3Cscript%3E"],
  ["one character", "a"],
  ["an extra segment", `${ID}/extra`],
] as const;

describe("proxy matcher", () => {
  it("runs on every /verify path, session or not, RSC request or not", () => {
    for (const path of [`/verify/${ID}`, "/verify/x", `/verify/${ID}/extra`]) {
      assert.equal(matches(path), true, path);
      assert.equal(matches(path, { rsc: "1" }), true, `${path} (rsc)`);
    }
  });

  it("still runs on / for page requests, and not on other routes", () => {
    assert.equal(matches("/"), true);
    for (const path of ["/login", "/signup", "/verifyEmail", "/api/trpc/x", "/_next/static/a.js", "/verifyx"]) {
      assert.equal(matches(path), false, path);
    }
  });
});

describe("proxy on /verify/<id>", () => {
  const logs: string[] = [];
  beforeEach(() => {
    logs.length = 0;
    for (const method of ["log", "info", "warn", "error", "debug"] as const) {
      mock.method(console, method, (...args: unknown[]) => logs.push(args.map(String).join(" ")));
    }
  });
  afterEach(() => mock.restoreAll());

  for (const [name, id] of MALFORMED) {
    it(`answers 404 for ${name}, with or without a session`, () => {
      for (const cookie of [undefined, SESSION]) {
        const response = proxy(request(`/verify/${id}`, cookie));
        assert.equal(response.status, 404);
        assert.equal(passesThrough(response), false);
        assert.equal(response.headers.get("location"), null);
        assert.equal(response.headers.get("cache-control"), "no-store");
        assert.equal(response.headers.get("x-robots-tag"), "noindex");
      }
    });
  }

  it("answers a fixed pt-BR page that never echoes the requested path", async () => {
    for (const [, id] of MALFORMED) {
      const response = proxy(request(`/verify/${id}`));
      assert.match(response.headers.get("content-type") ?? "", /^text\/html/);
      const body = await response.text();
      assert.match(body, /Certificado não encontrado/);
      if (id.length > 8) assert.equal(body.includes(id), false, id); // "a" appears in any text
      assert.equal(body.includes("script"), false);
    }
  });

  it("lets a well-formed id through without a session and with one (the page decides what it shows)", () => {
    for (const cookie of [undefined, SESSION]) {
      const response = proxy(request(`/verify/${ID}`, cookie));
      assert.equal(passesThrough(response), true);
      assert.equal(response.headers.get("location"), null);
      assert.equal(response.headers.get("x-robots-tag"), "noindex, nofollow");
    }
  });

  it("never logs the id, valid or not", () => {
    for (const path of [`/verify/${ID}`, `/verify/${ID.toUpperCase()}`]) proxy(request(path));
    assert.deepEqual(logs, []);
  });
});

describe("proxy on /", () => {
  it("still redirects to /login without a session", () => {
    const response = proxy(request("/"));
    assert.equal(response.status, 307);
    assert.equal(response.headers.get("location"), `${ORIGIN}/login`);
  });

  it("still lets a session through", () => {
    assert.equal(passesThrough(proxy(request("/", SESSION))), true);
  });
});
