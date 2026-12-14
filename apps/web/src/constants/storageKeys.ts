export const STORAGE_KEYS = {
  PENDING_EMAIL: "@attest:pending-email",
  /** Followed by `:<assessment id>`: the code of each part until the submission (BR-020). */
  CHALLENGE_DRAFTS: "@attest:challenge-drafts",
  /** Followed by `:<assessment id>`: what the browser recorded until the submission (BR-005). */
  CHALLENGE_TELEMETRY: "@attest:challenge-telemetry",
} as const;
