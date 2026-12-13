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
