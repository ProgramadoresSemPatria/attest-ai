import type { Track } from "@/schemas/assessment";

/** On-screen names. The values come from the API and never change; these labels may. */
export const TRACK_LABELS: Record<Track, string> = {
  data_engineer: "Data Engineer",
  ai_engineer: "AI Engineer",
  full_stack_engineer: "Full Stack Engineer",
};