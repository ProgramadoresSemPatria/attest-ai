from typing import Annotated

from fastapi import Depends, Request

from src.application.use_cases.auth import AuthUseCases
from src.config import Settings
from src.domain.entities.account import Account
from src.domain.exceptions.errors import AppError, ErrorCode


def get_settings_from_app(request: Request) -> Settings:
    settings: Settings = request.app.state.settings
    return settings


def get_auth(request: Request) -> AuthUseCases:
    auth: AuthUseCases | None = request.app.state.auth
    if auth is None:  # database or Redis not configured: refuse instead of guessing
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return auth


SettingsDep = Annotated[Settings, Depends(get_settings_from_app)]
AuthDep = Annotated[AuthUseCases, Depends(get_auth)]


def access_token(request: Request, settings: SettingsDep) -> str | None:
    return request.cookies.get(settings.access_cookie)


def refresh_token(request: Request, settings: SettingsDep) -> str | None:
    return request.cookies.get(settings.refresh_cookie)


AccessTokenDep = Annotated[str | None, Depends(access_token)]
RefreshTokenDep = Annotated[str | None, Depends(refresh_token)]


async def get_current_account(auth: AuthDep, token: AccessTokenDep) -> Account:
    return await auth.current_account(token)


CurrentAccountDep = Annotated[Account, Depends(get_current_account)]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
