from fastapi import APIRouter, Depends, Request, Response, status

from src.application.use_cases.auth import SessionTokens
from src.config import Settings
from src.domain.entities.account import Account
from src.domain.policies.auth_limits import ACCESS_TOKEN_TTL, REFRESH_TOKEN_TTL
from src.presentation.dependencies.auth import (
    AuthDep,
    CurrentAccountDep,
    RefreshTokenDep,
    SettingsDep,
    client_ip,
)
from src.presentation.schemas.auth import (
    AccountResponse,
    CredentialsRequest,
    EmailRequest,
    MessageResponse,
    ResetPasswordRequest,
    VerifyEmailRequest,
)


def _no_store(response: Response) -> None:
    response.headers["Cache-Control"] = "no-store"


router = APIRouter(prefix="/auth", tags=["auth"], dependencies=[Depends(_no_store)])

_CODE_SENT = MessageResponse(message="If the e-mail can receive it, a code is on its way.")


# The refresh cookie goes only to API calls, never with a page load. "/api", not "/api/v1/auth":
# the web's BFF (tRPC at /api/trpc, proxy at /api/v1) forwards it, and must see it to renew.
_REFRESH_PATH = "/api"


def _set_session(response: Response, settings: Settings, tokens: SessionTokens) -> None:
    cookies = (
        (settings.access_cookie, tokens.access, ACCESS_TOKEN_TTL, "/"),
        (settings.refresh_cookie, tokens.refresh, REFRESH_TOKEN_TTL, _REFRESH_PATH),
    )
    for name, value, max_age, path in cookies:
        response.set_cookie(
            name,
            value,
            max_age=max_age,
            path=path,
            secure=settings.cookie_secure,
            httponly=True,
            samesite="lax",
        )


def _clear_session(response: Response, settings: Settings) -> None:
    for name, path in ((settings.access_cookie, "/"), (settings.refresh_cookie, _REFRESH_PATH)):
        response.delete_cookie(name, path=path, secure=settings.cookie_secure, httponly=True, samesite="lax")


def _account(account: Account) -> AccountResponse:
    return AccountResponse(id=account.id, email=account.email, email_verified=account.is_verified)


@router.post("/sign-up", status_code=status.HTTP_202_ACCEPTED, summary="Create an account (BR-011)")
async def sign_up(body: CredentialsRequest, request: Request, auth: AuthDep) -> MessageResponse:
    await auth.sign_up(body.email, body.password, client_ip(request))
    return _CODE_SENT


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED, summary="Send a new e-mail code")
async def resend_verification(body: EmailRequest, auth: AuthDep) -> MessageResponse:
    await auth.resend_verification(body.email)
    return _CODE_SENT


@router.post("/verify-email", summary="Confirm the e-mail with its code and log in (BR-011)")
async def verify_email(
    body: VerifyEmailRequest, response: Response, auth: AuthDep, settings: SettingsDep
) -> AccountResponse:
    account, tokens = await auth.verify_email(body.email, body.code)
    _set_session(response, settings, tokens)
    return _account(account)


@router.post("/login", summary="Log in (BR-012)")
async def login(
    body: CredentialsRequest, response: Response, auth: AuthDep, settings: SettingsDep
) -> AccountResponse:
    account, tokens = await auth.login(body.email, body.password)
    _set_session(response, settings, tokens)
    return _account(account)


@router.post("/refresh", summary="Swap the refresh cookie for a new session (BR-012)")
async def refresh(
    response: Response, auth: AuthDep, settings: SettingsDep, token: RefreshTokenDep
) -> AccountResponse:
    account, tokens = await auth.refresh(token)
    _set_session(response, settings, tokens)
    return _account(account)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="End the session (BR-012)")
async def logout(response: Response, auth: AuthDep, settings: SettingsDep, token: RefreshTokenDep) -> None:
    await auth.logout(token)
    _clear_session(response, settings)


@router.get("/session", summary="The logged-in account; works while Redis is down (BR-012)")
async def session(account: CurrentAccountDep) -> AccountResponse:
    return _account(account)


@router.post(
    "/forgot-password", status_code=status.HTTP_202_ACCEPTED, summary="Send a password reset code (BR-013)"
)
async def forgot_password(body: EmailRequest, auth: AuthDep) -> MessageResponse:
    await auth.request_password_reset(body.email)
    return _CODE_SENT


@router.post("/reset-password", summary="Set a new password with the code (BR-013)")
async def reset_password(
    body: ResetPasswordRequest, response: Response, auth: AuthDep, settings: SettingsDep
) -> MessageResponse:
    await auth.reset_password(body.email, body.code, body.new_password)
    _clear_session(response, settings)
    return MessageResponse(message="Password changed. Log in with the new password.")
