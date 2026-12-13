// The browser-side pieces of certificate issue: the name form's schema and the outcome-to-screen mapping.
import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { ERROR_CODES, ERROR_MESSAGES, FIELD_ERRORS } from "@/constants/errorCodes";
import { NAME_RULE_MESSAGES, NOT_ELIGIBLE_MESSAGES } from "@/constants/certificateIssue";
import { CandidateNameRuleSchema, CandidateNameValuesSchema } from "@/schemas/candidateName";
import type { IssuedCertificate } from "@/schemas/certificateIssue";
import { NotEligibleReasonSchema } from "@/schemas/certificateIssue";
import { describeIssueOutcome } from "@/utils/certificateIssue";

const CERTIFICATE: IssuedCertificate = {
  certificateHash: "cd".repeat(32),
  certificate: {
    candidateName: "Ana Exemplo",
    track: "ai_engineer",
    issuedAt: "2026-12-11T10:00:00Z",
    technicalScore: 70,
    reasoningScore: 71,
    independenceScore: 72,
  },
};

describe("CandidateNameValuesSchema", () => {
  for (const name of [" Ana ", "Aná", "Ana  Exemplo", "\u{1D49C}".repeat(120)]) {
    it(`returns ${JSON.stringify(name)} unchanged`, () => {
      assert.deepEqual(CandidateNameValuesSchema.parse({ name }), { name });
    });
  }

  it("asks for a name when empty", () => {
    const result = CandidateNameValuesSchema.safeParse({ name: "" });
    assert.equal(result.success, false);
    assert.equal(result.error?.issues[0]?.message, FIELD_ERRORS.NAME_REQUIRED);
  });

  it("refuses more than 120 code points", () => {
    const result = CandidateNameValuesSchema.safeParse({ name: "a".repeat(121) });
    assert.equal(result.error?.issues[0]?.message, FIELD_ERRORS.NAME_TOO_LONG);
  });

  it("leaves every other rule to FastAPI", () => {
    // Whitespace only breaks FastAPI's spacing rule; the form does not guess it.
    assert.equal(CandidateNameValuesSchema.safeParse({ name: "   " }).success, true);
  });
});

describe("messages", () => {
  it("cover every name rule and every not-eligible reason", () => {
    for (const rule of CandidateNameRuleSchema.options) assert.ok(NAME_RULE_MESSAGES[rule]);
    for (const reason of NotEligibleReasonSchema.options) assert.ok(NOT_ELIGIBLE_MESSAGES[reason]);
  });

  it("include the API's issue and name codes", () => {
    for (const code of [
      "CERTIFICATE_NOT_ELIGIBLE",
      "CANDIDATE_NAME_REQUIRED",
      "CANDIDATE_NAME_NOT_CERTIFIABLE",
      "INVALID_CANDIDATE_NAME",
    ] as const) {
      assert.equal(ERROR_CODES[code], code);
      assert.ok(ERROR_MESSAGES[code]);
    }
  });
});

describe("describeIssueOutcome", () => {
  it("shows a new certificate as FastAPI answered it", () => {
    const view = describeIssueOutcome({ status: "issued", certificate: CERTIFICATE });
    assert.equal(view.kind, "certificate");
    assert.ok(view.kind === "certificate" && view.isNew && view.certificate === CERTIFICATE);
  });

  it("shows a stored certificate as not new", () => {
    const view = describeIssueOutcome({ status: "existing", certificate: CERTIFICATE });
    assert.ok(view.kind === "certificate" && !view.isNew && view.certificate === CERTIFICATE);
  });

  it("asks for the name to be saved when it is missing or not certifiable", () => {
    assert.deepEqual(describeIssueOutcome({ status: "name_required" }).kind, "refusal");
    for (const outcome of [
      { status: "name_required" },
      { status: "name_not_certifiable", rule: "joiner" },
    ] as const) {
      const view = describeIssueOutcome(outcome);
      assert.ok(view.kind === "refusal" && view.fix === "save_name");
    }
    const legacy = describeIssueOutcome({ status: "name_not_certifiable", rule: "joiner" });
    assert.ok(legacy.message.includes(NAME_RULE_MESSAGES.joiner));
  });

  it("offers no fix for a failed or unknown assessment, and waiting otherwise", () => {
    const fixes = Object.fromEntries(
      NotEligibleReasonSchema.options.map((reason) => {
        const view = describeIssueOutcome({ status: "not_eligible", reason });
        return [reason, view.kind === "refusal" ? view.fix : null];
      }),
    );
    assert.deepEqual(fixes, {
      not_finished: "wait",
      not_passed: "none",
      interview_not_finished: "wait",
      report_missing: "wait",
    });
    const unknown = describeIssueOutcome({ status: "not_found" });
    assert.ok(unknown.kind === "refusal" && unknown.fix === "none");
  });
});
