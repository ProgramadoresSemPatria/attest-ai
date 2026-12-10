import assert from "node:assert/strict";
import { afterEach, beforeEach, describe, it } from "node:test";

import jsQR from "jsqr";
import { correction, generate } from "lean-qr";
import { renderToStaticMarkup } from "react-dom/server";

import { CERTIFICATE_QR_CODE_LABEL, CertificateQrCode } from "@/components/certificate/certificateQrCode";
import { QR_QUIET_ZONE, qrCodeSvg } from "@/utils/qrCodeSvg";

const ID = "0123456789abcdef".repeat(4);
const ORIGIN = "https://attest.example";
const URL_FOR_ID = `${ORIGIN}/verify/${ID}`;
const PIXELS_PER_MODULE = 4;

/** Rasterizes the SVG the component drew (viewBox + path) and decodes it with jsQR, as a phone would. */
function decodeSvg(markup: string): string | null {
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

function render(certificateId: string): string {
  return renderToStaticMarkup(<CertificateQrCode certificateId={certificateId} />);
}

describe("qrCodeSvg", () => {
  it("decodes back to the exact text it encoded", () => {
    const { size, path } = qrCodeSvg(URL_FOR_ID);
    const markup = `<svg viewBox="0 0 ${size} ${size}"><path d="${path}"/></svg>`;
    assert.equal(decodeSvg(markup), URL_FOR_ID);
  });

  it("draws exactly the encoder's modules, so error correction cannot hide a drawing bug", () => {
    const code = generate(URL_FOR_ID, { minCorrectionLevel: correction.M });
    const { size, path } = qrCodeSvg(URL_FOR_ID);
    assert.equal(size, code.size + 2 * QR_QUIET_ZONE);
    const drawn = new Set<string>();
    for (const [, x, y, run] of path.matchAll(/M(\d+) (\d+)h(\d+)/g)) {
      for (let i = 0; i < Number(run); i += 1) drawn.add(`${Number(x) + i - QR_QUIET_ZONE},${Number(y) - QR_QUIET_ZONE}`);
    }
    for (let y = 0; y < code.size; y += 1) {
      for (let x = 0; x < code.size; x += 1) assert.equal(drawn.has(`${x},${y}`), code.get(x, y), `module ${x},${y}`);
    }
  });

  it("leaves a quiet zone of 4 modules on every side", () => {
    const { size, path } = qrCodeSvg(URL_FOR_ID);
    for (const [, x, y, run] of path.matchAll(/M(\d+) (\d+)h(\d+)/g)) {
      assert.ok(Number(x) >= QR_QUIET_ZONE && Number(y) >= QR_QUIET_ZONE);
      assert.ok(Number(x) + Number(run) <= size - QR_QUIET_ZONE && Number(y) < size - QR_QUIET_ZONE);
    }
  });

  it("is deterministic", () => {
    assert.deepEqual(qrCodeSvg(URL_FOR_ID), qrCodeSvg(URL_FOR_ID));
  });
});

describe("CertificateQrCode", () => {
  const saved = process.env.PUBLIC_ORIGIN;
  beforeEach(() => {
    process.env.PUBLIC_ORIGIN = ORIGIN;
  });
  afterEach(() => {
    if (saved === undefined) delete process.env.PUBLIC_ORIGIN;
    else process.env.PUBLIC_ORIGIN = saved;
  });

  it("draws a QR Code that decodes to exactly the verification URL", () => {
    assert.equal(decodeSvg(render(ID)), URL_FOR_ID);
  });

  it("builds the URL from PUBLIC_ORIGIN, trailing slash included", () => {
    process.env.PUBLIC_ORIGIN = "http://localhost:3000/";
    assert.equal(decodeSvg(render(ID)), `http://localhost:3000/verify/${ID}`);
  });

  it("labels the image and offers the same URL as an ordinary link", () => {
    const markup = render(ID);
    assert.match(markup, new RegExp(`<svg role="img" aria-label="${CERTIFICATE_QR_CODE_LABEL}"`));
    assert.match(markup, new RegExp(`<title>${CERTIFICATE_QR_CODE_LABEL}</title>`));
    assert.match(markup, new RegExp(`<figcaption[^>]*><a href="${URL_FOR_ID}"[^>]*>${URL_FOR_ID}</a></figcaption>`));
  });

  it("draws black on white as SVG content, so print and dark mode keep the contrast", () => {
    const markup = render(ID);
    assert.match(markup, /<rect width="(\d+)" height="\1" fill="#ffffff"><\/rect><path d="[^"]+" fill="#000000">/);
    assert.match(markup, /shape-rendering="crispEdges"/);
  });

  it("carries no text but the label and the URL", () => {
    const text = render(ID)
      .replace(/<[^>]+>/g, " ")
      .split(/\s+/)
      .filter(Boolean)
      .join(" ");
    assert.equal(text, `${CERTIFICATE_QR_CODE_LABEL} ${URL_FOR_ID}`);
  });

  it("refuses a malformed id instead of drawing a code", () => {
    for (const id of [ID.toUpperCase(), ID.slice(1), ` ${ID}`, `${ID}/x`, ""]) {
      assert.throws(() => render(id), /64 lowercase hex/);
    }
  });

  for (const value of [undefined, "", "http://attest.example", "https://attest.example/verify", "nonsense"]) {
    it(`refuses PUBLIC_ORIGIN=${JSON.stringify(value)} instead of drawing a code`, () => {
      if (value === undefined) delete process.env.PUBLIC_ORIGIN;
      else process.env.PUBLIC_ORIGIN = value;
      assert.throws(() => render(ID), /PUBLIC_ORIGIN is missing or invalid/);
    });
  }
});
