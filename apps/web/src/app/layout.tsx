import type { Metadata } from "next";
import { IBM_Plex_Mono, IBM_Plex_Sans, IBM_Plex_Serif } from "next/font/google";
import localFont from "next/font/local";

import { Providers } from "@/components/providers/Providers";

import "./globals.css";

// IBM Plex is not a variable font: each weight is a file, so load only the ones in use.
const plexSans = IBM_Plex_Sans({
  variable: "--font-plex-sans",
  subsets: ["latin"],
  weight: ["400", "500", "600"],
});

// Code, hashes and the timer.
const plexMono = IBM_Plex_Mono({
  variable: "--font-plex-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
});

// Only the candidate's name on the report and the verification page: not preloaded on every page.
const plexSerif = IBM_Plex_Serif({
  variable: "--font-plex-serif",
  subsets: ["latin"],
  weight: ["500"],
  preload: false,
});

// Arabic-script names (Arabic, Persian, Urdu): Plex Serif has no Arabic glyphs, so the name falls back to
// IBM Plex Sans Arabic, the family's own Arabic design. Self-hosted (src/fonts/ibm-plex-sans-arabic, OFL 1.1)
// rather than through next/font/google, which would also ship its Latin face: scoped by unicode-range to the
// Arabic blocks and ZWNJ, it never touches Latin text, and it is first in the serif stack so no local
// metric fallback (Times New Roman has Arabic on Windows and macOS) takes Arabic before it.
const plexArabic = localFont({
  src: "../fonts/ibm-plex-sans-arabic/IBMPlexSansArabic-Medium-arabic.woff2",
  variable: "--font-plex-arabic",
  weight: "500",
  style: "normal",
  display: "swap",
  preload: false,
  adjustFontFallback: false,
  declarations: [
    {
      prop: "unicode-range",
      value: "U+0600-06FF, U+0750-077F, U+0870-0891, U+0897-08E1, U+08E3-08FF, U+200C, U+FB50-FDFF, U+FE70-FE74, U+FE76-FEFC",
    },
  ],
});

export const metadata: Metadata = {
  title: { default: "attest.ai", template: "%s · attest.ai" },
  description: "Certificação técnica baseada em evidências.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="pt-BR"
      className={`dark ${plexSans.variable} ${plexMono.variable} ${plexSerif.variable} ${plexArabic.variable} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
