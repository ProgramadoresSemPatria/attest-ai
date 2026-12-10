export const ROUTES = {
  HOME: "/",
  LOGIN: "/login",
  SIGNUP: "/signup",
  FORGOT_PASSWORD: "/forgotPassword",
  VERIFY_EMAIL: "/verifyEmail",
  RESET_PASSWORD: "/resetPassword",
  /** Followed by `/<certificate id>`: the public verification page. */
  VERIFY_CERTIFICATE: "/verify",
} as const;
