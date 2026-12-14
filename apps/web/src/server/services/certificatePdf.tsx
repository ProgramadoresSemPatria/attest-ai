import { readFile, readdir } from "node:fs/promises";
import { join } from "node:path";
import { chromium } from "playwright-core";
import { renderToStaticMarkup } from "react-dom/server";

import { plexClasses } from "@/app/plex";
import { CertificateDocumentView } from "@/components/certificate/certificateDocumentView";
import type { IssuedCertificate } from "@/schemas/certificateIssue";

// One browser at a time per worker. No request HTML, cookies or inherited secrets.
let rendering = false;

export async function certificatePdf({ certificateHash, certificate }: IssuedCertificate, origin: string) {
  if (rendering) throw new Error("Renderer busy");
  rendering = true;
  try {
    const root = join(process.cwd(), ".next", "static");
    const chunks = join(root, "chunks");
    const styles = (await readdir(chunks)).filter(file => /^[\w.-]+\.css$/.test(file)).sort();
    const html = renderToStaticMarkup(
      <html lang="pt-BR" className={`dark ${plexClasses} h-full antialiased`}>
        <body>
          <style>{styles.map(file => `@import url(/_next/static/chunks/${file});`).join("\n")}</style>
          <title>Certificado · attest.ai</title>
          <CertificateDocumentView certificateId={certificateHash} certificate={certificate} origin={origin} />
        </body>
      </html>
    );
    const browser = await chromium.launch({
      executablePath: process.env.CERTIFICATE_CHROMIUM_PATH || undefined,
      chromiumSandbox: true, env: { PATH: "/usr/bin:/bin", LANG: "C.UTF-8" }, timeout: 10000,
    });
    const deadline = setTimeout(() => void browser.close().catch(() => undefined), 20000);
    try {
      const page = await browser.newPage({ viewport: { width: 1054, height: 725 }, javaScriptEnabled: false, serviceWorkers: "block" });
      page.setDefaultTimeout(10000);
      const local = "https://certificate.invalid";
      await page.route("**/*", async route => {
        const url = new URL(route.request().url());
        if (url.origin !== local) return route.abort();
        if (url.pathname === "/") return route.fulfill({ contentType: "text/html; charset=utf-8", body: "<!doctype html>" + html });
        const asset = /^\/_next\/static\/(chunks\/[\w.-]+\.css|media\/[\w.-]+\.woff2?)$/.exec(url.pathname);
        if (!asset?.[1]) return route.abort();
        const body = await readFile(join(root, asset[1])).catch(() => null);
        if (!body) return route.abort();
        return route.fulfill({ body, contentType: asset[1].endsWith(".css") ? "text/css" : "font/woff2" });
      });
      await page.emulateMedia({ media: "print" });
      await page.goto(local);
      await page.evaluate(async () => {
        await document.fonts.ready;
        const sheet = document.querySelector(".certificate-sheet");
        // next/font also declares local metric fallbacks (e.g. Arial) absent on Linux.
        const faces = Array.from(document.fonts).filter(font => !font.family.endsWith(" Fallback"));
        if (!sheet || getComputedStyle(sheet).display !== "flex" ||
            !["IBM Plex Sans", "IBM Plex Mono"].every(family => faces.some(font => font.family === family && font.status === "loaded")) ||
            faces.some(font => font.status === "error") ||
            sheet.clientHeight > 192 * 96 / 25.4) throw new Error("Incomplete print layout");
      });
      return await page.pdf({ format: "A4", landscape: true, printBackground: true, tagged: true });
    } finally {
      clearTimeout(deadline);
      await browser.close();
    }
  } finally {
    rendering = false;
  }
}
