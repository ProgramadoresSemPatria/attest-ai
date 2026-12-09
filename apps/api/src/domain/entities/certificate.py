from dataclasses import dataclass, field
from datetime import datetime
from uuid import UUID

from src.domain.value_objects.track import Track

CERTIFICATE_FORMAT_V1 = "attest.ai/certificate/v1"


@dataclass(frozen=True, slots=True, kw_only=True)
class CertificateRecord:
    """The canonical certificate record v1 that the certificate hash covers (ADR 0004).

    Keyword-only: the fields are in byte order, so a positional call could put a score in the wrong field and
    still build a valid record. A plain carrier: building one does not validate it, because a record read back
    from storage is untrusted input that verification must be able to call invalid instead of failing to
    build. The rules live in `src.domain.policies.certificate_record`. No field shows in the repr: they are
    candidate data, and a stored `format` is unchecked text until validated.
    """

    assessment_id: UUID = field(repr=False)
    candidate_name: str = field(repr=False)
    independence_score: int = field(repr=False)
    issued_at: datetime = field(repr=False)
    reasoning_score: int = field(repr=False)
    technical_score: int = field(repr=False)
    track: Track = field(repr=False)
    format: str = field(default=CERTIFICATE_FORMAT_V1, repr=False)
