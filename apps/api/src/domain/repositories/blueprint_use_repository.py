from collections.abc import Mapping
from typing import Protocol
from uuid import UUID


class BlueprintUseRepository(Protocol):
    async def seen_counts(self, account_id: UUID) -> Mapping[str, int]:
        """How many of this account's challenges used each Blueprint, by Blueprint id (BR-002)."""
        ...
