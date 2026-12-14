export const ROUTES = {
  HOME: "/",
  LOGIN: "/login",
  SIGNUP: "/signup",
  PRIVACY: "/privacy",
  FORGOT_PASSWORD: "/forgotPassword",
  VERIFY_EMAIL: "/verifyEmail",
  RESET_PASSWORD: "/resetPassword",
  /** Logged in only (BR-022). */
  CHANGE_PASSWORD: "/changePassword",
  /** Followed by `/<session id>`: the challenge; `/<session id>/interview`: the interview. */
  ASSESSMENT: "/assessment",
  /** Picks the track and shows the rules before the challenge is generated. */
  NEW_ASSESSMENT: "/assessment/new",
  /** Followed by `/<session id>`: the candidate's own report, feedback and certificate. */
  RESULTS: "/results",
  /** Followed by `/<certificate id>`: the public verification page. */
  VERIFY_CERTIFICATE: "/verify",
} as const;
