export const ROUTES = {
  HOME: "/",
  LOGIN: "/login",
  SIGNUP: "/signup",
  FORGOT_PASSWORD: "/forgotPassword",
  VERIFY_EMAIL: "/verifyEmail",
  RESET_PASSWORD: "/resetPassword",
  /** Followed by `/<session id>`: the challenge; `/<session id>/interview`: the interview. */
  ASSESSMENT: "/assessment",
  /** Followed by `/<session id>`: the candidate's own report, feedback and certificate. */
  RESULTS: "/results",
  /** Followed by `/<certificate id>`: the public verification page. */
  VERIFY_CERTIFICATE: "/verify",
} as const;
