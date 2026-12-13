/** What `apps/api/tests/test_journeys_e2e.py` started and seeded for this run. Every account is synthetic. */
interface Stack {
  web: string;
  chrome: string;
  /** Where the JSON report goes: pytest reads the counts from it. */
  report: string;
  /** FastAPI's log, where its console mailer prints the e-mails. */
  apiLog: string;
  password: string;
  newPassword: string;
  /** `newcomer` has no account yet; the others are verified, with `password`. */
  accounts: { newcomer: string; recovering: string; candidate: string; returning: string };
  candidateName: string;
  scenario: string;
  solutions: string[];
  questions: string[];
  answers: string[];
}

const raw = process.env.ATTEST_JOURNEYS;
if (!raw) {
  throw new Error("ATTEST_JOURNEYS is not set: run the journeys with pytest (apps/api/tests/test_journeys_e2e.py)");
}

export const stack = JSON.parse(raw) as Stack;
