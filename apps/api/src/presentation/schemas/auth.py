from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field
from pydantic.alias_generators import to_camel

from src.domain.value_objects.identity_provider import IdentityProvider

# The strength rule (BR-011) is checked in the use case; here only a size cap, so a huge
# body never reaches bcrypt.
Password = Annotated[str, Field(min_length=1, max_length=128)]
Code = Annotated[str, Field(pattern=r"^\d{6}$")]


class ApiModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class CredentialsRequest(ApiModel):
    email: EmailStr
    password: Password


class EmailRequest(ApiModel):
    email: EmailStr


class VerifyEmailRequest(ApiModel):
    email: EmailStr
    code: Code


class ResetPasswordRequest(ApiModel):
    email: EmailStr
    code: Code
    new_password: Password


class ChangePasswordRequest(ApiModel):
    current_password: Password
    new_password: Password


class AccountResponse(ApiModel):
    id: UUID
    email: str
    email_verified: bool
    has_password: bool  # false for an account created through a provider (BR-022)


class MessageResponse(ApiModel):
    message: str


class ProvidersResponse(ApiModel):
    providers: list[IdentityProvider]
