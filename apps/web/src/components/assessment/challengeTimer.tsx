"use client";

import { Clock } from "lucide-react";

import { useTimeLeft } from "@/hooks/useTimeLeft";
import { cn } from "@/lib/utils";

/** The last minutes, shown in the warning colour. */
const WARNING_MS = 5 * 60_000;

function format(ms: number): string {
  const total = Math.ceil(ms / 1000);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const seconds = total % 60;
  const mmss = `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
  return hours > 0 ? `${hours}:${mmss}` : mmss;
}

/**
 * The time left on the challenge, from the deadline FastAPI set (BR-017). Only a display: FastAPI takes the
 * submission until 30 s after the deadline and refuses it after, whatever this shows.
 */
export function ChallengeTimer({ deadline }: { deadline: string | null }) {
  const left = useTimeLeft(deadline);
  if (left === null) return null;
  const over = left === 0;
  return (
    <p
      role="timer"
      aria-label={over ? "Tempo esgotado" : "Tempo restante"}
      className={cn(
        "flex items-center gap-1.5 font-mono text-sm tabular-nums",
        over || left <= WARNING_MS ? "text-destructive" : "text-muted-foreground",
      )}
    >
      <Clock aria-hidden className="size-4" />
      {over ? "Tempo esgotado: envie agora" : format(left)}
    </p>
  );
}
