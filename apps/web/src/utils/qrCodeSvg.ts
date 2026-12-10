import { correction, generate } from "lean-qr";

/** Light modules around the code, as ISO/IEC 18004 requires for scanners to find it. */
export const QR_QUIET_ZONE = 4;

export type QrCodeSvg = {
  /** Width and height in modules, quiet zone included: the SVG viewBox is `0 0 size size`. */
  size: number;
  /** One path drawing every dark module, each horizontal run as a rectangle. */
  path: string;
};

/**
 * Encodes `text` as a QR Code, locally (no external service), and returns its dark modules as an SVG
 * path. Correction level M (about 15% of the code can be lost) keeps a printed code readable when
 * scuffed while the code stays small.
 */
export function qrCodeSvg(text: string): QrCodeSvg {
  const code = generate(text, { minCorrectionLevel: correction.M });
  const commands: string[] = [];
  for (let y = 0; y < code.size; y += 1) {
    let x = 0;
    while (x < code.size) {
      if (!code.get(x, y)) {
        x += 1;
        continue;
      }
      const start = x;
      while (x < code.size && code.get(x, y)) x += 1;
      const run = x - start;
      commands.push(`M${start + QR_QUIET_ZONE} ${y + QR_QUIET_ZONE}h${run}v1h-${run}z`);
    }
  }
  return { size: code.size + 2 * QR_QUIET_ZONE, path: commands.join("") };
}
