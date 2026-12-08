"use client";

import "./globals.css";

/** Replaces the root layout when it fails, so it brings its own document and styles. */
export default function GlobalError({ retry }: { error: unknown; retry: () => void }) {
  return (
    <html lang="pt-BR">
      <body className="flex min-h-svh flex-col items-center justify-center gap-4 px-4 font-sans antialiased">
        <title>Algo deu errado · attest.ai</title>
        <h1 className="text-xl font-semibold tracking-tight">Algo deu errado</h1>
        <p className="text-sm text-muted-foreground">Não foi possível carregar o attest.ai.</p>
        <button
          type="button"
          onClick={() => retry()}
          className="h-11 rounded-lg border border-border px-4 text-sm font-medium hover:bg-muted focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring"
        >
          Tentar de novo
        </button>
      </body>
    </html>
  );
}
