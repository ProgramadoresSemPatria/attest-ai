import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { describe, it } from "node:test";

import { contentSecurityPolicy, securityHeaders } from "@/constants/securityHeaders";
import { TRACK_DOCUMENTATION } from "@/constants/tracks";

const directives = new Map(
  contentSecurityPolicy(false)
    .split("; ")
    .map((directive): [string, string[]] => {
      const [name = "", ...sources] = directive.split(" ");
      return [name, sources];
    }),
);

describe("the security headers of every page", () => {
  it("lets no other site frame this one, sniff a type or read the camera", () => {
    const headers = new Map(securityHeaders(false).map(({ key, value }) => [key, value]));
    assert.deepEqual(directives.get("frame-ancestors"), ["'none'"]);
    assert.equal(headers.get("X-Frame-Options"), "DENY");
    assert.equal(headers.get("X-Content-Type-Options"), "nosniff");
    assert.match(headers.get("Strict-Transport-Security") ?? "", /^max-age=\d{8,}$/);
    assert.match(headers.get("Permissions-Policy") ?? "", /camera=\(self\).*microphone=\(\)/);
  });

  it("sets no Referrer-Policy, which would replace the provider callback's no-referrer (BR-016)", () => {
    assert.ok(!securityHeaders(false).some(({ key }) => key === "Referrer-Policy"));
  });

  it("frames every track's documentation and nothing else (D-13)", () => {
    const origins = Object.values(TRACK_DOCUMENTATION).map(({ url }) => new URL(url).origin);
    assert.deepEqual([...(directives.get("frame-src") ?? [])].sort(), [...new Set(origins)].sort());
  });

  // A new @monaco-editor/react may load another version: the policy would then leave the candidate with no editor.
  it("allows the editor from the address the installed loader uses", () => {
    const react = createRequire(import.meta.url).resolve("@monaco-editor/react");
    const loader = createRequire(react).resolve("@monaco-editor/loader");
    const vs = /https:\/\/cdn\.jsdelivr\.net\/npm\/monaco-editor@[\d.]+\//;
    const used = vs.exec(readFileSync(new URL("config/index.js", `file:///${loader.replaceAll("\\", "/").replace(/^\//, "")}`), "utf8"));
    assert.ok(used);
    for (const name of ["script-src", "style-src", "font-src"]) assert.ok(directives.get(name)?.includes(used[0]), name);
  });

  it("allows eval only in `next dev`", () => {
    assert.doesNotMatch(contentSecurityPolicy(false), /unsafe-eval/);
    assert.match(contentSecurityPolicy(true), /'unsafe-eval'/);
  });
});
