"use client";

import { Badge } from "@/components/ui/badge";
import { Field, FieldContent, FieldDescription, FieldLabel, FieldTitle } from "@/components/ui/field";
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
import { OPEN_TRACKS, TRACK_LABELS } from "@/constants/tracks";
import { type Track, TrackSchema } from "@/schemas/assessment";

/** One line under each track's name: what kind of challenge it gives. */
const TRACK_DESCRIPTIONS: Record<Track, string> = {
  data_engineer: "Desafio em SQL sobre as tabelas de um cenário.",
  ai_engineer: "Desafio de integração com modelos de IA.",
  full_stack_engineer: "Desafio em TypeScript com testes visíveis.",
};

type TrackPickerProps = {
  value: Track | null;
  onChange: (track: Track) => void;
};

/** Step 1: one card per track, as radios (BR-001). A closed track is shown but cannot be picked. */
export function TrackPicker({ value, onChange }: TrackPickerProps) {
  return (
    <RadioGroup
      aria-label="Trilha"
      value={value}
      onValueChange={(next) => {
        // The group hands back an untyped value: only one of the three tracks gets through.
        const parsed = TrackSchema.safeParse(next);
        if (parsed.success) onChange(parsed.data);
      }}
    >
      {TrackSchema.options.map((track) => {
        const open = OPEN_TRACKS.has(track);
        const id = `track-${track}`;
        return (
          <FieldLabel key={track} htmlFor={id}>
            <Field orientation="horizontal" data-disabled={!open}>
              <FieldContent>
                <FieldTitle>
                  {TRACK_LABELS[track]}
                  {!open && <Badge variant="secondary">Em breve</Badge>}
                </FieldTitle>
                <FieldDescription>{TRACK_DESCRIPTIONS[track]}</FieldDescription>
              </FieldContent>
              <RadioGroupItem value={track} id={id} disabled={!open} />
            </Field>
          </FieldLabel>
        );
      })}
    </RadioGroup>
  );
}
