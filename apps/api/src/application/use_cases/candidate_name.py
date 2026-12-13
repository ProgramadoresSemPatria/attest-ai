"""The logged-in candidate's own name, as it will appear on their certificates (BR-009, ADR 0004).

Optional until a certificate is requested (issue then answers `CANDIDATE_NAME_REQUIRED`); sign-up does not
ask for it. Saved only when it meets every rule a certificate name meets at issue (`check_candidate_name`),
exactly as sent: never trimmed, case-folded or normalized, so what the candidate typed is what is certified.
A change applies to certificates issued afterwards only: an issued certificate keeps the name it copied.
"""

from dataclasses import dataclass, field
from uuid import UUID

from src.application.ports.candidate_name import CandidateNameStore
from src.domain.exceptions.certificate import InvalidCertificateRecord, RecordRule
from src.domain.policies.certificate_record import check_candidate_name


@dataclass(frozen=True, slots=True)
class NameSaved:
    name: str = field(repr=False)


@dataclass(frozen=True, slots=True)
class NameRefused:
    """The rule the name breaks; never the name."""

    rule: RecordRule


@dataclass(frozen=True, slots=True)
class AccountMissing:
    """The account was deleted between login and the write: nothing saved."""


type SaveNameResult = NameSaved | NameRefused | AccountMissing


class CandidateNames:
    def __init__(self, store: CandidateNameStore) -> None:
        self._store = store

    async def get(self, account_id: UUID) -> str | None:
        return await self._store.get_name(account_id)

    async def save(self, account_id: UUID, name: object) -> SaveNameResult:
        refused: InvalidCertificateRecord | None = None
        try:
            checked = check_candidate_name(name)
        except InvalidCertificateRecord as error:
            refused = error
        if refused is not None:
            return NameRefused(refused.rule)
        if not await self._store.set_name(account_id, checked):
            return AccountMissing()
        return NameSaved(checked)
