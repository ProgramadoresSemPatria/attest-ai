import { z } from "zod";

import { FIELD_ERRORS } from "@/constants/errorCodes";

// The candidate's own name (FastAPI `GET`/`PUT /api/v1/account/name`), as their certificates will show it.
// FastAPI decides every name rule (`check_candidate_name`); nothing here trims, normalizes or re-checks them.

/** Code points, not UTF-16 units: the API and its column count characters the same way. */
export const NAME_MAX_CODE_POINTS = 120;
// FastAPI refuses a body longer than 4x the limit before checking any rule (a 422 `VALIDATION_ERROR`).
const NAME_INPUT_MAX = NAME_MAX_CODE_POINTS * 4;

function codePoints(value: string): number {
  return [...value].length;
}

/** The rules a refused name can name: those `check_candidate_name` raises, nothing else. */
export const CandidateNameRuleSchema = z.enum([
  "type",
  "length",
  "encoding",
  "control_character",
  "normalization",
  "character",
  "joiner",
  "leading_mark",
  "spacing",
]);

/** A stored name as FastAPI answers it: one it accepted, so never empty and at most 120 code points. */
export const StoredCandidateNameSchema = z
  .string()
  .min(1)
  .refine((name) => codePoints(name) <= NAME_MAX_CODE_POINTS);

export const CandidateNameResponseSchema = z.strictObject({ name: StoredCandidateNameSchema.nullable() });

/** What the BFF sends: the name exactly as typed. */
export const CandidateNameInputSchema = z.object({ name: z.string().max(NAME_INPUT_MAX) });

/**
 * The form: only what can be told before asking FastAPI (empty, too long). Every other rule is FastAPI's
 * answer, shown by its rule. The output is the input unchanged: no trim, no normalization.
 */
export const CandidateNameValuesSchema = z.object({
  name: z
    .string()
    .min(1, { error: FIELD_ERRORS.NAME_REQUIRED })
    .refine((name) => codePoints(name) <= NAME_MAX_CODE_POINTS, { error: FIELD_ERRORS.NAME_TOO_LONG }),
});

/** What saving answers: saved, or refused by a name rule. An outage or a lost session is an error. */
export type SaveCandidateNameResult =
  | { status: "saved"; name: string }
  | { status: "refused"; rule: CandidateNameRule };

export type CandidateNameRule = z.infer<typeof CandidateNameRuleSchema>;
export type CandidateNameResponse = z.infer<typeof CandidateNameResponseSchema>;
export type CandidateNameInput = z.infer<typeof CandidateNameInputSchema>;
export type CandidateNameValues = z.infer<typeof CandidateNameValuesSchema>;
