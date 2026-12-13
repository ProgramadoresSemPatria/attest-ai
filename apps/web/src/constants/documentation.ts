import type { Track } from "@/schemas/assessment";

export type TrackDocumentation = {
  /** Label shown in the documentation panel header. */
  label: string;
  /** Fixed official documentation URL opened inside the sandboxed iframe (BR-005). */
  url: string;
  /** Accessible title of the iframe. */
  title: string;
};

/**
 * Minimal iframe sandbox for the in-assessment documentation (BR-005): scripts, forms and same-origin
 * assets inside the documentation site work, while popups (`allow-popups`) and top-level navigation
 * (`allow-top-navigation`) stay blocked.
 */
export const DOCUMENTATION_SANDBOX = "allow-scripts allow-same-origin allow-forms";

/**
 * Fixed allowlist of official documentation opened inside the challenge screen, one per track (BR-005).
 * Never built from user input or API fields.
 */
export const TRACK_DOCUMENTATION: Record<Track, TrackDocumentation> = {
  data_engineer: {
    label: "Documentação do DuckDB",
    url: "https://duckdb.org/docs/stable/",
    title: "Documentação oficial do DuckDB",
  },
  ai_engineer: {
    label: "Documentação do Python",
    url: "https://docs.python.org/pt-br/3/",
    title: "Documentação oficial do Python",
  },
  full_stack_engineer: {
    label: "Documentação do TypeScript",
    url: "https://www.typescriptlang.org/docs/",
    title: "Documentação oficial do TypeScript",
  },
};
