import type { Track } from "@/schemas/assessment";

/** On-screen names. The values come from the API and never change; these labels may. */
export const TRACK_LABELS: Record<Track, string> = {
  data_engineer: "Data Engineer",
  ai_engineer: "AI Engineer",
  full_stack_engineer: "Full Stack Engineer",
};

/** Every track, in the order the screens list them. */
export const TRACKS: readonly Track[] = ["data_engineer", "ai_engineer", "full_stack_engineer"];

/** What the challenge is written in, for the open tracks. */
export const TRACK_CHALLENGE_KIND: Record<Track, string> = {
  data_engineer: "Desafio em SQL",
  ai_engineer: "Desafio em Python",
  full_stack_engineer: "Desafio em TypeScript",
};

/**
 * The one reference a candidate may use during the challenge (BR-005, D-13): the official documentation of the
 * track's language, shown inside the challenge. `url` is the page it opens on.
 */
export const TRACK_DOCUMENTATION: Record<Track, { label: string; url: string }> = {
  data_engineer: { label: "DuckDB SQL", url: "https://duckdb.org/docs/stable/sql/introduction" },
  ai_engineer: { label: "Python", url: "https://docs.python.org/pt-br/3/library/index.html" },
  full_stack_engineer: { label: "TypeScript", url: "https://www.typescriptlang.org/docs/handbook/intro.html" },
};
