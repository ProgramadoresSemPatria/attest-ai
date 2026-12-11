"""Where the candidate's name is kept: on the account, private to it (BR-009, ADR 0004).

The name is read only by its own account and by certificate issue, which copies it into the certificate
once; a later change never reaches an issued certificate. `set_name` stores only a name that already passed
`check_candidate_name`: the store does not validate.
"""

from typing import Protocol
from uuid import UUID

from src.application.ports.certificate_issue import CandidateNameReader


class CandidateNameStore(CandidateNameReader, Protocol):
    async def set_name(self, account_id: UUID, name: str) -> bool:
        """Replace the account's name; False when there is no such account (nothing written)."""
        ...
