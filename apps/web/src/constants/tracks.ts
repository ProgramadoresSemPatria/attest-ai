import type { Track } from "@/schemas/assessment";

/** On-screen names. The values come from the API and never change; these labels may. */
export const TRACK_LABELS: Record<Track, string> = {
  data_engineer: "Data Engineer",
  ai_engineer: "AI Engineer",
  full_stack_engineer: "Full Stack Engineer",
};

/**
 * Tracks a candidate can start now. AI Engineer has no challenge yet (the API refuses it), and Full Stack
 * waits for the sandbox that runs TypeScript (D-01). The server checks this list too: the browser may lie.
 */
export const OPEN_TRACKS: ReadonlySet<Track> = new Set(["data_engineer"]);
