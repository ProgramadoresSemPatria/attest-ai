// What the browser records during the challenge (BR-005), and what it sends: within FastAPI's limits, so the
// server never drops it for its size.
import assert from "node:assert/strict";
import { afterEach, describe, it } from "node:test";

import { ChallengeTelemetrySchema } from "@/schemas/assessment";
import {
  readTelemetry,
  type TelemetryRecord,
  toTelemetry,
  withPaste,
  withTabSwitch,
} from "@/utils/challengeTelemetry";

const START = Date.UTC(2026, 11, 13, 12, 0, 0);
const empty = (): TelemetryRecord => ({ startedAt: START, pasteCount: 0, pastedSnippets: [], tabSwitches: 0 });

describe("withPaste", () => {
  it("counts every paste and keeps its text", () => {
    const record = withPaste(withPaste(empty(), "SELECT 1;"), "FROM orders");
    assert.equal(record.pasteCount, 2);
    assert.deepEqual(record.pastedSnippets, ["SELECT 1;", "FROM orders"]);
  });

  it("counts a blank paste but keeps no snippet for it", () => {
    const record = withPaste(empty(), "  \n\t");
    assert.equal(record.pasteCount, 1);
    assert.deepEqual(record.pastedSnippets, []);
  });

  it("cuts a long paste to 2000 characters", () => {
    const [snippet] = withPaste(empty(), "x".repeat(5000)).pastedSnippets;
    assert.equal(snippet?.length, 2000);
  });

  it("keeps at most 20 snippets, and a run of small pastes cannot push a large one out", () => {
    let record = withPaste(empty(), "a large pasted solution ".repeat(20));
    for (let index = 0; index < 30; index++) record = withPaste(record, `x${index}`);
    assert.equal(record.pasteCount, 31);
    assert.equal(record.pastedSnippets.length, 20);
    assert.ok(record.pastedSnippets.some((snippet) => snippet.startsWith("a large pasted solution")));
  });

  it("never changes the record it was given", () => {
    const before = empty();
    withPaste(before, "SELECT 1;");
    assert.deepEqual(before, empty());
  });
});

describe("withTabSwitch", () => {
  it("counts each time the page is left", () => {
    assert.equal(withTabSwitch(withTabSwitch(empty())).tabSwitches, 2);
  });
});

describe("toTelemetry", () => {
  it("gives the counts, the snippets and the whole seconds since the challenge was first opened", () => {
    const record = withTabSwitch(withPaste(empty(), "SELECT 1;"));
    assert.deepEqual(toTelemetry(record, START + 125_400), {
      pasteCount: 1,
      pastedSnippets: ["SELECT 1;"],
      tabSwitches: 1,
      timeSpentSeconds: 125,
    });
  });

  it("stays within FastAPI's limits whatever the stored record holds", () => {
    const record: TelemetryRecord = {
      startedAt: START - 30 * 24 * 3600 * 1000,
      pasteCount: 10_000_000,
      pastedSnippets: Array.from({ length: 50 }, () => "y".repeat(3000)),
      tabSwitches: 10_000_000,
    };
    const telemetry = toTelemetry(record, START);
    assert.ok(ChallengeTelemetrySchema.safeParse(telemetry).success);
    assert.equal(telemetry.timeSpentSeconds, 7 * 24 * 3600);
  });

  it("never sends a negative time when the clock went back", () => {
    assert.equal(toTelemetry(empty(), START - 5000).timeSpentSeconds, 0);
  });
});

describe("readTelemetry", () => {
  const stored = new Map<string, string>();
  const key = "@attest:challenge-telemetry:3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
  const id = "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c";
  Object.defineProperty(globalThis, "window", {
    configurable: true,
    value: {
      localStorage: {
        getItem: (name: string) => stored.get(name) ?? null,
        setItem: (name: string, value: string) => stored.set(name, value),
        removeItem: (name: string) => stored.delete(name),
      },
    },
  });
  afterEach(() => stored.clear());

  it("starts a new record at the first opening and stores it, so the time counts from there", () => {
    assert.deepEqual(readTelemetry(id, START), empty());
    assert.deepEqual(readTelemetry(id, START + 60_000), empty());
    assert.ok(stored.has(key));
  });

  it("starts again from a broken stored value", () => {
    stored.set(key, "{broken");
    assert.deepEqual(readTelemetry(id, START), empty());
    stored.set(key, JSON.stringify({ startedAt: "yesterday", pasteCount: -1 }));
    assert.deepEqual(readTelemetry(id, START), empty());
  });
});
