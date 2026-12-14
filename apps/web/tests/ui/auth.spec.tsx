// The auth screens as a person uses them: what each form sends, what it says when refused, where it goes next.
import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { ChangePasswordPageClient } from "@/app/changePassword/changePasswordPageClient";
import { ForgotPasswordPageClient } from "@/app/forgotPassword/forgotPasswordPageClient";
import { LoginPageClient } from "@/app/login/loginPageClient";
import { ResetPasswordPageClient } from "@/app/resetPassword/resetPasswordPageClient";
import { SignupPageClient } from "@/app/signup/signupPageClient";
import { VerifyEmailPageClient } from "@/app/verifyEmail/verifyEmailPageClient";
import type { Account } from "@/schemas/auth";
import { getPendingEmail, setPendingEmail } from "@/utils/pendingEmail";

import { redirect, router } from "./support/navigation";
import { apiError, held, renderApp, type Script } from "./support/renderApp";

const EMAIL = "candidate@example.com";
const PASSWORD = "Synthetic-1";
const ACCOUNT: Account = { id: "3f2b8c1e-6a4d-4e2b-9c7f-1d2e3f4a5b6c", email: EMAIL, emailVerified: true, hasPassword: true };

const SESSION_KEY = [["auth", "getSession"], { type: "query" }];

const LOGGED_OUT: Script = { "auth.getSession": () => null, "auth.getProviders": () => ({ providers: [] }) };

describe("login (BR-012)", () => {
  async function login(script: Script) {
    const app = renderApp(<LoginPageClient />, { ...LOGGED_OUT, ...script });
    await app.user.type(screen.getByLabelText("E-mail"), EMAIL);
    await app.user.type(screen.getByLabelText("Senha"), PASSWORD);
    await app.user.click(screen.getByRole("button", { name: "Entrar" }));
    return app;
  }

  it("sends nothing while a field is missing, and names each one", async () => {
    const { user, sentTo } = renderApp(<LoginPageClient />, LOGGED_OUT);
    await user.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByText("Informe um e-mail válido.")).toBeTruthy();
    expect(screen.getByText("Informe a senha.")).toBeTruthy();
    expect(sentTo("auth.login")).toEqual([]);
  });

  it("sends the credentials and goes home once the session exists", async () => {
    const { sentTo } = await login({ "auth.login": () => ACCOUNT });
    await waitFor(() => expect(redirect).toHaveBeenCalledWith("/"));
    expect(sentTo("auth.login")).toEqual([{ email: EMAIL, password: PASSWORD }]);
  });

  it("keeps the button off while the login is on its way", async () => {
    const { answer, release } = held<Account>();
    await login({ "auth.login": () => answer });
    const button = screen.getByRole<HTMLButtonElement>("button", { name: "Entrar" });
    expect(button.disabled).toBe(true);
    release(ACCOUNT);
    await waitFor(() => expect(redirect).toHaveBeenCalledWith("/"));
  });

  it("gives one message for refused credentials, and stays on the page", async () => {
    await login({
      "auth.login": () => {
        throw apiError(401, "INVALID_CREDENTIALS");
      },
    });
    expect(await screen.findByText("E-mail ou senha incorretos.")).toBeTruthy();
    expect(redirect).not.toHaveBeenCalled();
  });

  it("offers a new code for an e-mail not confirmed yet, and opens the code page with it (BR-011)", async () => {
    const { user, sentTo } = await login({
      "auth.login": () => {
        throw apiError(403, "EMAIL_NOT_VERIFIED");
      },
      "auth.resendVerification": () => ({ message: "ok" }),
    });
    await user.click(await screen.findByRole("button", { name: "Enviar código de verificação" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/verifyEmail"));
    expect(sentTo("auth.resendVerification")).toEqual([{ email: EMAIL }]);
    expect(getPendingEmail()).toBe(EMAIL);
  });

  it("stays logged in when the page's own session check answers after the login", async () => {
    const { answer, release } = held<Account | null>();
    const { queryClient } = await login({ "auth.getSession": () => answer, "auth.login": () => ACCOUNT });
    await waitFor(() => expect(redirect).toHaveBeenCalledWith("/"));
    release(null);
    await act(() => answer);
    expect(queryClient.getQueryData(SESSION_KEY)).toEqual(ACCOUNT);
  });
});

describe("sign-up (BR-011)", () => {
  async function signUp(password: string, script: Script = {}) {
    const app = renderApp(<SignupPageClient />, { ...LOGGED_OUT, ...script });
    await app.user.type(screen.getByLabelText("E-mail"), EMAIL);
    await app.user.type(screen.getByLabelText("Senha"), password);
    await app.user.click(screen.getByRole("button", { name: "Criar conta" }));
    return app;
  }

  it("refuses a weak password before any request, with the rule it misses still pending", async () => {
    const { sentTo } = await signUp("synthetic-1");
    expect(await screen.findByText("A senha não atende aos requisitos.")).toBeTruthy();
    const rule = (label: string) => screen.getByText(label).textContent;
    expect(rule("Uma letra maiúscula (A–Z)")).toContain("Pendente");
    expect(rule("Um número")).toContain("Atendido");
    expect(sentTo("auth.signup")).toEqual([]);
  });

  it("opens the code page with the e-mail, kept out of the address", async () => {
    const { sentTo } = await signUp(PASSWORD, { "auth.signup": () => ({ message: "ok" }) });
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/verifyEmail"));
    expect(sentTo("auth.signup")).toEqual([{ email: EMAIL, password: PASSWORD }]);
    expect(getPendingEmail()).toBe(EMAIL);
  });

  it("stays on the page when the API is unavailable", async () => {
    await signUp(PASSWORD, {
      "auth.signup": () => {
        throw apiError(503, "SERVICE_UNAVAILABLE");
      },
    });
    expect(await screen.findByText(/^Serviço indisponível no momento\./)).toBeTruthy();
    expect(router.push).not.toHaveBeenCalled();
  });
});

describe("e-mail confirmation (BR-011)", () => {
  it("confirms the pending e-mail with the code, forgets it and goes home", async () => {
    setPendingEmail(EMAIL);
    const { user, sentTo } = renderApp(<VerifyEmailPageClient />, {
      ...LOGGED_OUT,
      "auth.verifyEmail": () => ACCOUNT,
    });
    expect(screen.queryByLabelText("E-mail")).toBeNull();
    await user.type(screen.getByLabelText("Código de 6 dígitos"), "123456");
    await user.click(screen.getByRole("button", { name: "Confirmar e-mail" }));
    await waitFor(() => expect(redirect).toHaveBeenCalledWith("/"));
    expect(sentTo("auth.verifyEmail")).toEqual([{ email: EMAIL, code: "123456" }]);
    expect(getPendingEmail()).toBeNull();
  });

  it("asks for the e-mail when this tab does not know it, and refuses an incomplete code", async () => {
    const { user, sentTo } = renderApp(<VerifyEmailPageClient />, LOGGED_OUT);
    await user.type(screen.getByLabelText("Código de 6 dígitos"), "123");
    await user.click(screen.getByRole("button", { name: "Confirmar e-mail" }));
    expect(await screen.findByText("Informe um e-mail válido.")).toBeTruthy();
    expect(screen.getByText("Digite os 6 dígitos do código.")).toBeTruthy();
    expect(sentTo("auth.verifyEmail")).toEqual([]);
  });

  it("keeps the e-mail pending after a wrong code", async () => {
    setPendingEmail(EMAIL);
    const { user } = renderApp(<VerifyEmailPageClient />, {
      ...LOGGED_OUT,
      "auth.verifyEmail": () => {
        throw apiError(400, "INVALID_CODE");
      },
    });
    await user.type(screen.getByLabelText("Código de 6 dígitos"), "000000");
    await user.click(screen.getByRole("button", { name: "Confirmar e-mail" }));
    expect(await screen.findByText(/^Código inválido ou expirado\./)).toBeTruthy();
    expect(getPendingEmail()).toBe(EMAIL);
    expect(redirect).not.toHaveBeenCalled();
  });

  it("replaces the whole code when a new one is pasted over a full field", async () => {
    setPendingEmail(EMAIL);
    const { user, sentTo } = renderApp(<VerifyEmailPageClient />, {
      ...LOGGED_OUT,
      "auth.verifyEmail": () => ACCOUNT,
    });
    const field = screen.getByLabelText<HTMLInputElement>("Código de 6 dígitos");
    await user.type(field, "000000");
    // A full field has only its last slot selected in the browser (input-otp keeps it so).
    field.setSelectionRange(5, 6);
    await user.paste("496449");
    expect(field.value).toBe("496449");
    await user.click(screen.getByRole("button", { name: "Confirmar e-mail" }));
    await waitFor(() => expect(sentTo("auth.verifyEmail")).toEqual([{ email: EMAIL, code: "496449" }]));
  });

  it("sends another code only after 60 s, and waits again after it", async () => {
    vi.useFakeTimers();
    setPendingEmail(EMAIL);
    const { sentTo } = renderApp(<VerifyEmailPageClient />, {
      ...LOGGED_OUT,
      "auth.resendVerification": () => ({ message: "ok" }),
    });
    const resend = () => screen.getByRole<HTMLButtonElement>("button", { name: /^Reenviar código/ });
    // Each second schedules the next one when it renders, so time moves one second at a time.
    const wait = async (seconds: number) => {
      for (let second = 0; second < seconds; second++) await act(() => vi.advanceTimersByTimeAsync(1000));
    };

    await wait(59);
    expect(resend().disabled).toBe(true);
    await wait(1);
    expect(resend().disabled).toBe(false);
    fireEvent.click(resend());
    await act(() => vi.advanceTimersByTimeAsync(0));
    expect(sentTo("auth.resendVerification")).toEqual([{ email: EMAIL }]);
    expect(resend().disabled).toBe(true);
  });
});

describe("password recovery (BR-013)", () => {
  it("asks for the code and opens the reset page, with nothing said about the account", async () => {
    const { user, sentTo } = renderApp(<ForgotPasswordPageClient />, {
      ...LOGGED_OUT,
      "auth.forgotPassword": () => ({ message: "ok" }),
    });
    await user.type(screen.getByLabelText("E-mail"), EMAIL);
    await user.click(screen.getByRole("button", { name: "Enviar código" }));
    await waitFor(() => expect(router.push).toHaveBeenCalledWith("/resetPassword"));
    expect(sentTo("auth.forgotPassword")).toEqual([{ email: EMAIL }]);
    expect(getPendingEmail()).toBe(EMAIL);
  });

  async function reset(script: Script) {
    setPendingEmail(EMAIL);
    const app = renderApp(<ResetPasswordPageClient />, { ...LOGGED_OUT, ...script });
    // Something the account left in the cache before the reset.
    app.queryClient.setQueryData(["cached for the account"], "old");
    await app.user.type(screen.getByLabelText("Código de 6 dígitos"), "123456");
    await app.user.type(screen.getByLabelText("Nova senha"), PASSWORD);
    await app.user.click(screen.getByRole("button", { name: "Salvar nova senha" }));
    return app;
  }

  it("saves the new password, drops what was cached for the account and goes to the login", async () => {
    const { sentTo, queryClient } = await reset({ "auth.resetPassword": () => ({ message: "ok" }) });
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/login"));
    expect(sentTo("auth.resetPassword")).toEqual([{ email: EMAIL, code: "123456", newPassword: PASSWORD }]);
    expect(queryClient.getQueryData(["cached for the account"])).toBeUndefined();
    expect(getPendingEmail()).toBeNull();
  });

  it("stays on the page with a refused code", async () => {
    await reset({
      "auth.resetPassword": () => {
        throw apiError(400, "INVALID_CODE");
      },
    });
    expect(await screen.findByText(/^Código inválido ou expirado\./)).toBeTruthy();
    expect(router.replace).not.toHaveBeenCalled();
  });
});

describe("changing the password while logged in (BR-022)", () => {
  async function change(script: Script) {
    const app = renderApp(<ChangePasswordPageClient />, { "auth.getSession": () => ACCOUNT, ...script });
    await app.user.type(await screen.findByLabelText("Senha atual"), "Old-pass-1");
    await app.user.type(screen.getByLabelText("Nova senha"), PASSWORD);
    await app.user.click(screen.getByRole("button", { name: "Salvar nova senha" }));
    return app;
  }

  it("sends both passwords and goes home, still logged in", async () => {
    const { sentTo, queryClient } = await change({ "auth.changePassword": () => ACCOUNT });
    await waitFor(() => expect(router.replace).toHaveBeenCalledWith("/"));
    expect(sentTo("auth.changePassword")).toEqual([{ currentPassword: "Old-pass-1", newPassword: PASSWORD }]);
    expect(queryClient.getQueryData(SESSION_KEY)).toEqual(ACCOUNT);
  });

  it("stays on the page with a wrong current password", async () => {
    await change({
      "auth.changePassword": () => {
        throw apiError(400, "CURRENT_PASSWORD_INCORRECT");
      },
    });
    expect(await screen.findByText("A senha atual está incorreta.")).toBeTruthy();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it("tells an account without a password how to create one, with no form", async () => {
    renderApp(<ChangePasswordPageClient />, { "auth.getSession": () => ({ ...ACCOUNT, hasPassword: false }) });
    expect(await screen.findByRole("heading", { name: "Sua conta ainda não tem senha" })).toBeTruthy();
    expect(screen.queryByLabelText("Senha atual")).toBeNull();
  });

  it("sends a visitor with no session to the login", async () => {
    renderApp(<ChangePasswordPageClient />, LOGGED_OUT);
    await waitFor(() => expect(redirect).toHaveBeenCalledWith("/login"));
  });
});
