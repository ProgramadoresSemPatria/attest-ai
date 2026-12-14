import type { Metadata } from "next";
import { plexClasses } from "./plex";
import { Providers } from "@/components/providers/Providers";

import "./globals.css";

export const metadata: Metadata = {
  title: { default: "attest.ai", template: "%s · attest.ai" },
  description: "Certificação técnica baseada em evidências.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html
      lang="pt-BR"
      className={`dark ${plexClasses} h-full antialiased`}
    >
      <body className="min-h-full flex flex-col">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
