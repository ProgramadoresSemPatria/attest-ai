import assert from "node:assert/strict";

/** `items[index]`, failing the test when there is none (the project compiles with noUncheckedIndexedAccess). */
export function at<T>(items: readonly T[], index: number): T {
  const item = items[index];
  assert.ok(item !== undefined, `expected an item at index ${index} of ${items.length}`);
  return item;
}
