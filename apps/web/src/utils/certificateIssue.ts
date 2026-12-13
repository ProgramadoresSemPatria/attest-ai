import { ISSUE_MESSAGES, NAME_RULE_MESSAGES, NOT_ELIGIBLE_MESSAGES } from "@/constants/certificateIssue";
import type { CertificateIssueOutcome, IssuedCertificate } from "@/schemas/certificateIssue";

/**
 * What a screen does with an issue outcome, without knowing FastAPI's codes: show the certificate, or say
 * why not and which fix applies. The certificate presentation (its own component) consumes `certificate`.
 *
 * - `certificate`: FastAPI's certificate as answered; `isNew` only for the request that stored it.
 * - `refusal`: a pt-BR message, and `fix`: `"save_name"` when the candidate can fix it by saving their name
 *   (then retry), `"wait"` when the assessment may become eligible later, `"none"` otherwise.
 */
export type IssueOutcomeView =
  | { kind: "certificate"; certificate: IssuedCertificate; isNew: boolean; message: string }
  | { kind: "refusal"; message: string; fix: "save_name" | "wait" | "none" };

export function describeIssueOutcome(outcome: CertificateIssueOutcome): IssueOutcomeView {
  switch (outcome.status) {
    case "issued":
      return { kind: "certificate", certificate: outcome.certificate, isNew: true, message: ISSUE_MESSAGES.issued };
    case "existing":
      return { kind: "certificate", certificate: outcome.certificate, isNew: false, message: ISSUE_MESSAGES.existing };
    case "not_found":
      return { kind: "refusal", message: ISSUE_MESSAGES.not_found, fix: "none" };
    case "not_eligible":
      return {
        kind: "refusal",
        message: NOT_ELIGIBLE_MESSAGES[outcome.reason],
        fix: outcome.reason === "not_passed" ? "none" : "wait",
      };
    case "name_required":
      return { kind: "refusal", message: ISSUE_MESSAGES.name_required, fix: "save_name" };
    case "name_not_certifiable":
      return {
        kind: "refusal",
        message: `${ISSUE_MESSAGES.name_not_certifiable} ${NAME_RULE_MESSAGES[outcome.rule]}`,
        fix: "save_name",
      };
  }
}
