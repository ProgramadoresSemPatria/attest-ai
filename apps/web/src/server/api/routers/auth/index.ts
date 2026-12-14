import { router } from "../../trpc";
import { changePassword } from "./changePassword";
import { forgotPassword } from "./forgotPassword";
import { getProviders } from "./getProviders";
import { getSession } from "./getSession";
import { login } from "./login";
import { logout } from "./logout";
import { resendVerification } from "./resendVerification";
import { resetPassword } from "./resetPassword";
import { signup } from "./signup";
import { verifyEmail } from "./verifyEmail";

/** Mirrors FastAPI's `/api/v1/auth` routes one to one; FastAPI owns every auth rule. */
export const authRouter = router({
  getSession,
  getProviders,
  signup,
  resendVerification,
  verifyEmail,
  login,
  logout,
  forgotPassword,
  resetPassword,
  changePassword,
});
