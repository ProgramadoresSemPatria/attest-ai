import { BookOpen } from "lucide-react";

import { Button } from "@/components/ui/button";
import { TabsList, TabsTrigger } from "@/components/ui/tabs";
import { TRACK_DOCUMENTATION } from "@/constants/tracks";
import { cn } from "@/lib/utils";
import type { ChallengePart, Track } from "@/schemas/assessment";

type ChallengePartsBarProps = {
  track: Track;
  parts: ChallengePart[];
  codes: string[];
  docsOpen: boolean;
  onToggleDocs: () => void;
};

/**
 * The bar above the parts: one tab per part when there is more than one, each marked while its code is blank,
 * and, on wider screens, the button that puts the track's documentation beside the editor (BR-005, D-13). A phone
 * reaches the documentation from its view switch instead, so with a single part the bar is not shown there.
 */
export function ChallengePartsBar({ track, parts, codes, docsOpen, onToggleDocs }: ChallengePartsBarProps) {
  const multiple = parts.length > 1;
  return (
    <div className={cn("flex items-center gap-3 border-b border-border px-4 py-2 lg:px-6", !multiple && "max-md:hidden")}>
      {multiple && (
        <TabsList aria-label="Partes do desafio">
          {parts.map((part, index) => (
            <TabsTrigger key={part.number} value={String(part.number)}>
              Parte {part.number}
              {(codes[index] ?? "").trim() === "" && <span className="text-muted-foreground"> · vazia</span>}
            </TabsTrigger>
          ))}
        </TabsList>
      )}
      <Button variant="outline" aria-pressed={docsOpen} onClick={onToggleDocs} className="ml-auto max-md:hidden">
        <BookOpen aria-hidden="true" />
        {docsOpen ? "Fechar documentação" : `Documentação de ${TRACK_DOCUMENTATION[track].label}`}
      </Button>
    </div>
  );
}
