import assert from "node:assert/strict";

import jsQR from "jsqr";

const PIXELS_PER_MODULE = 4;

/** Rasterizes the SVG the component drew (viewBox + path) and decodes it with jsQR, as a phone would. */
export function decodeSvg(markup: string): string | null {
  const size = Number(/viewBox="0 0 (\d+) \1"/.exec(markup)?.[1]);
  const path = /<path d="([^"]+)"/.exec(markup)?.[1];
  assert.ok(size > 0 && path, "the markup has a viewBox and a path");
  const dark = new Set<string>();
  for (const [, x, y, run] of path.matchAll(/M(\d+) (\d+)h(\d+)v1h-\3z/g)) {
    for (let i = 0; i < Number(run); i += 1) dark.add(`${Number(x) + i},${y}`);
  }
  assert.equal(path.replace(/M\d+ \d+h(\d+)v1h-\1z/g, ""), "", "the path holds only module rectangles");

  const width = size * PIXELS_PER_MODULE;
  const rgba = new Uint8ClampedArray(width * width * 4);
  for (let py = 0; py < width; py += 1) {
    for (let px = 0; px < width; px += 1) {
      const on = dark.has(`${Math.floor(px / PIXELS_PER_MODULE)},${Math.floor(py / PIXELS_PER_MODULE)}`);
      rgba.fill(on ? 0 : 255, (py * width + px) * 4, (py * width + px) * 4 + 3);
      rgba[(py * width + px) * 4 + 3] = 255;
    }
  }
  return jsQR(rgba, width, width)?.data ?? null;
}
