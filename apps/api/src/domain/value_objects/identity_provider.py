from enum import StrEnum


class IdentityProvider(StrEnum):
    """A provider the candidate can log in with instead of a password (BR-016, ADR 0007).

    The values appear in routes (`/auth/{provider}/start`) and in the provider login attempt cookie, so they
    never change.
    """

    GOOGLE = "google"
    GITHUB = "github"
