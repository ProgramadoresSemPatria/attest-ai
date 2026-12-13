import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it, mock } from "node:test";

import { GET, POST } from "@/app/api/v1/[...path]/route";

import { at } from "./support/at";

const API = "http://api.internal:8000";
const ID = "0123456789abcdef".repeat(4);
const SESSION = "__Host-attest_access=access-token; __Secure-attest_refresh=refresh-token; other=1";

let sent: Array<{ url: string; headers: Headers }>;
let upstreamSetCookie: string | null;

function context(path: string[]): RouteContext<"/api/v1/[...path]"> {
  return { params: Promise.resolve({ path }) } as RouteContext<"/api/v1/[...path]">;
}

function browserRequest(method: string, path: string, body?: string): Request {
  return new Request(`https://attest.example/api/v1/${path}`, {
    method,
    body,
    headers: {
      cookie: SESSION,
      origin: "https://attest.example",
      "content-type": "application/json",
      "user-agent": "test-browser",
      authorization: "Bearer injected",
    },
  });
}

beforeEach(() => {
  process.env.API_URL = API;
  sent = [];
  upstreamSetCookie = null;
  mock.method(globalThis, "fetch", async (url: string | URL, init?: RequestInit) => {
    sent.push({ url: String(url), headers: new Headers(init?.headers) });
    const headers = new Headers({ "content-type": "application/json", "cache-control": "no-store" });
    if (upstreamSetCookie) headers.append("set-cookie", upstreamSetCookie);
    return new Response(JSON.stringify({ status: "invalid" }), { status: 200, headers });
  });
});

afterEach(() => {
  mock.restoreAll();
  delete process.env.API_URL;
});

describe("/api/v1 proxy: the public certificate read is anonymous", () => {
  it("sends no cookie to GET /certificate/{id}", async () => {
    const response = await GET(browserRequest("GET", `certificate/${ID}`), context(["certificate", ID]));

    assert.equal(response.status, 200);
    assert.equal(sent.length, 1);
    assert.equal(at(sent, 0).url, `${API}/api/v1/certificate/${ID}`);
    assert.equal(at(sent, 0).headers.get("cookie"), null);
    assert.equal(at(sent, 0).headers.get("authorization"), null);
  });

  it("copies no Set-Cookie back from it", async () => {
    upstreamSetCookie = "__Host-attest_access=planted; Path=/; Secure; HttpOnly";

    const response = await GET(browserRequest("GET", `certificate/${ID}`), context(["certificate", ID]));

    assert.deepEqual(response.headers.getSetCookie(), []);
    assert.equal(response.headers.get("cache-control"), "private, no-store");
  });
});

describe("/api/v1 proxy: every other route keeps the session", () => {
  const cases: Array<[string, string, string[]]> = [
    ["GET /auth/me", "GET", ["auth", "me"]],
    ["POST /auth/refresh", "POST", ["auth", "refresh"]],
    ["POST /certificate/generate", "POST", ["certificate", "generate"]],
    ["POST /certificate/{id}", "POST", ["certificate", ID]],
    ["GET /certificate (no id)", "GET", ["certificate"]],
    ["GET /certificate/{malformed}", "GET", ["certificate", ID.toUpperCase()]],
    ["GET /certificate/{id}/more", "GET", ["certificate", ID, "more"]],
  ];

  for (const [name, method, path] of cases) {
    it(`forwards the cookie on ${name}`, async () => {
      const handler = method === "GET" ? GET : POST;
      upstreamSetCookie = "__Host-attest_access=renewed; Path=/; Secure; HttpOnly";

      const response = await handler(
        browserRequest(method, path.join("/"), method === "GET" ? undefined : "{}"),
        context(path),
      );

      assert.equal(sent.length, 1);
      assert.equal(at(sent, 0).headers.get("cookie"), SESSION);
      assert.equal(at(sent, 0).headers.get("authorization"), null);
      assert.deepEqual(response.headers.getSetCookie(), ["__Host-attest_access=renewed; Path=/; Secure; HttpOnly"]);
    });
  }
});
