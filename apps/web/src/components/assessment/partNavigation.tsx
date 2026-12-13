import { CircleCheck } from "lucide-react";

import { Button } from "@/components/ui/button";
import type { ChallengePart } from "@/schemas/assessment";

type PartNavigationProps = {
  parts: ChallengePart[];
  current: number;
  isAnswered: (number: number) => boolean;
  onSelect: (number: number) => void;
};

/** One button per part, in any order and as often as the candidate likes (BR-020); answered ones are marked. */
export function PartNavigation({ parts, current, isAnswered, onSelect }: PartNavigationProps) {
  return (
    <nav aria-label="Partes do desafio" className="flex flex-wrap gap-2">
      {parts.map((part) => {
        const active = part.number === current;
        const answered = isAnswered(part.number);
        return (
          <Button
            key={part.number}
            variant={active ? "secondary" : "ghost"}
            aria-current={active ? "step" : undefined}
            onClick={() => onSelect(part.number)}
            className="h-11 sm:h-9"
          >
            Parte {part.number}
            {answered && <CircleCheck aria-hidden className="text-success" />}
            <span className="sr-only">{answered ? ", respondida" : ", em branco"}</span>
          </Button>
        );
      })}
    </nav>
  );
}
