from typing import Annotated
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request, Response, status
from fastapi.responses import RedirectResponse

from src.application.use_cases.auth import SessionTokens
from src.config import Settings
from src.domain.entities.account import Account
from src.domain.exceptions.errors import AppError, ErrorCode
from src.domain.policies.auth_limits import ACCESS_TOKEN_TTL, OAUTH_ATTEMPT_TTL, REFRESH_TOKEN_TTL
from src.domain.value_objects.identity_provider import IdentityProvider
from src.presentation.dependencies.auth import (
    AuthDep,
    CurrentAccountDep,
    OAuthAttemptDep,
    ProviderLoginDep,
    RefreshTokenDep,
    SettingsDep,
    client_ip,
)
from src.presentation.schemas.auth import (
    AccountResponse,
    ChangePasswordRequest,
    CredentialsRequest,
    EmailRequest,
    MessageResponse,
    ProvidersResponse,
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
    return AccountResponse(
        id=account.id,
        email=account.email,
        email_verified=account.is_verified,
        has_password=account.password_hash is not None,
    )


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


@router.post("/change-password", summary="Change the password while logged in (BR-022)")
async def change_password(
    body: ChangePasswordRequest,
    account: CurrentAccountDep,
    response: Response,
    auth: AuthDep,
    settings: SettingsDep,
) -> AccountResponse:
    account, tokens = await auth.change_password(account, body.current_password, body.new_password)
    _set_session(response, settings, tokens)
    return _account(account)


# Login with Google or GitHub (BR-016, ADR 0007). The browser reaches these through the web's /api/v1 proxy,
# so the cookies below and the session cookies are set on the web's origin.

_OAUTH_PATH = "/api/v1/auth"
# Where the callback sends the browser: paths on the web's origin, through the proxy's pass-through redirect.
_HOME = "/"
_LOGIN = "/login"
ProviderParam = Annotated[str | None, Query(max_length=2048)]


def _redirect(location: str) -> RedirectResponse:
    # A returned response skips the router's no-store dependency, so the headers are set here. No referrer:
    # the callback URL carries the provider's code.
    return RedirectResponse(
        location,
        status_code=status.HTTP_302_FOUND,
        headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
    )


def _clear_oauth_attempt(response: Response, settings: Settings) -> None:
    response.delete_cookie(
        settings.oauth_cookie, path=_OAUTH_PATH, secure=settings.cookie_secure, httponly=True, samesite="lax"
    )


@router.get("/providers", summary="The login providers that are on (BR-016)")
async def providers(provider_login: ProviderLoginDep) -> ProvidersResponse:
    return ProvidersResponse(providers=provider_login.enabled() if provider_login else [])


@router.get(
    "/{provider}/start",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    summary="Leave for the provider's login page (BR-016)",
)
async def provider_start(
    provider: IdentityProvider, provider_login: ProviderLoginDep, settings: SettingsDep
) -> RedirectResponse:
    if provider_login is None:
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    url, sealed_attempt = provider_login.begin(provider)
    response = _redirect(url)
    response.set_cookie(
        settings.oauth_cookie,
        sealed_attempt,
        max_age=OAUTH_ATTEMPT_TTL,
        path=_OAUTH_PATH,
        secure=settings.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get(
    "/{provider}/callback",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    summary="Come back from the provider and log in (BR-016)",
)
async def provider_callback(
    provider: IdentityProvider,
    provider_login: ProviderLoginDep,
    settings: SettingsDep,
    sealed_attempt: OAuthAttemptDep,
    code: ProviderParam = None,
    state: ProviderParam = None,
    error: ProviderParam = None,
) -> RedirectResponse:
    """Always a redirect: this is a page load, so an error goes to the login page as `?error=<code>`."""
    if provider_login is None:
        response = _redirect(f"{_LOGIN}?{urlencode({'error': ErrorCode.SERVICE_UNAVAILABLE.value})}")
        _clear_oauth_attempt(response, settings)
        return response
    try:
        _, tokens = await provider_login.complete(
            provider, sealed_attempt=sealed_attempt, state=state, code=code, error=error
        )
    except AppError as err:
        response = _redirect(f"{_LOGIN}?{urlencode({'error': err.code.value})}")
    else:
        response = _redirect(_HOME)
        _set_session(response, settings, tokens)
    _clear_oauth_attempt(response, settings)
    return response
