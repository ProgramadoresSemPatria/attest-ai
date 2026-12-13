import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { describe, it } from "node:test";

// The Arabic-script fallback for the candidate's name (src/app/layout.tsx). next/font needs literal
// arguments, so its unicode-range is read from the source here rather than imported.
const read = (path: string) => readFileSync(new URL(path, import.meta.url));
const layout = read("../src/app/layout.tsx").toString("utf8");
const css = read("../src/app/globals.css").toString("utf8");

const [, range = ""] = /prop: "unicode-range",\s*value: "([^"]+)"/.exec(layout) ?? [];
const intervals = range.split(",").map((part) => {
  const [start = "", end = start] = part.trim().replace(/^U\+/, "").split("-");
  return [Number.parseInt(start, 16), Number.parseInt(end, 16)] as const;
});
const covers = (char: string) => intervals.some(([start, end]) => char.codePointAt(0)! >= start && char.codePointAt(0)! <= end);

describe("Arabic-script font for names", () => {
  it("is first in the serif stack, so no local metric fallback takes Arabic before it", () => {
    assert.match(css, /--font-serif: var\(--font-plex-arabic\), var\(--font-plex-serif\);/);
  });

  it("covers Arabic and Persian letters, presentation forms and ZWNJ", () => {
    assert.ok(intervals.length > 0, "a unicode-range in layout.tsx");
    for (const char of "مريم الحسيني پچژگکی" .replace(/ /g, "") + "‌ﻻﮊ") assert.ok(covers(char), char);
  });

  it("never covers Latin text, digits, spaces, hyphens, ZWJ or direction marks", () => {
    const outside = "AZaz09 -.,'ÀÿĀžÑñŁłẞ ‐‑‍‎‏";
    for (const char of outside) assert.ok(!covers(char), `U+${char.codePointAt(0)!.toString(16)}`);
  });

  it("is self-hosted, unchanged from the file the README records, with its licence", () => {
    assert.match(layout, /src: "\.\.\/fonts\/ibm-plex-sans-arabic\/IBMPlexSansArabic-Medium-arabic\.woff2"/);
    const font = read("../src/fonts/ibm-plex-sans-arabic/IBMPlexSansArabic-Medium-arabic.woff2");
    assert.equal(font.subarray(0, 4).toString("latin1"), "wOF2");
    assert.equal(createHash("sha256").update(font).digest("hex"), "90aef64fea9794f232332e907d45810ab268d1a11721340025eba2a2cdb36d5c");
    assert.match(read("../src/fonts/ibm-plex-sans-arabic/LICENSE.txt").toString("utf8"), /SIL OPEN FONT LICENSE Version 1\.1/);
  });

  it("has no Latin metric fallback of its own, which would sit ahead of Plex Serif", () => {
    assert.match(layout, /adjustFontFallback: false/);
  });
});
