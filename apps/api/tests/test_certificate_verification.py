"""Certificate verification (ADR 0004, BR-008, BR-009) on fake storage and the real SHA-256 hasher.

Storage is faked here so every result it can answer, and every failure, is reached directly; the same flow on
the real repository, SQLite and PostgreSQL, is in `test_certificate_verification_sql.py`. Expected digests are
the literal ADR vectors from `test_certificate_hash.py`.
"""

import dataclasses
import logging
from datetime import UTC, datetime
from typing import NoReturn
from uuid import UUID

import pytest

from src.application.dto.certificate_verification import (
    PublicCertificateSummary,
    VerificationInvalid,
    VerificationNotFound,
    VerificationValid,
)
from src.application.ports.certificate_repository import (
    CertificateFound,
    CertificateNotFound,
    CertificateRepository,
    LookupResult,
    StoredCertificateInvalid,
)
from src.application.use_cases.certificate_verification import ID_PREFIX_LENGTH, CertificateVerification
from src.domain.entities.certificate import CertificateRecord, StoredCertificate
from src.domain.exceptions.certificate import CertificateStorageError, InvalidCertificateRecord, RecordRule
from src.domain.policies.certificate_record import check_for_issue
from src.domain.value_objects.track import Track
from src.infrastructure.cryptography.certificate_hash import (
    Sha256CertificateHasher,
    compute_certificate_hash,
)
from src.infrastructure.cryptography.certificate_hash import _canonical_bytes as canonical_bytes
from tests.test_certificate_hash import (
    V1_DIGEST,
    V1_RECORD,
    V1_SALT,
    V2_DIGEST,
    V2_RECORD,
    V2_SALT,
    V3_DIGEST,
    V3_RECORD,
    V3_SALT,
    V4_DIGEST,
    V4_RECORD,
    V4_SALT,
)

pytestmark = pytest.mark.anyio

HASHER = Sha256CertificateHasher()
LOGGER = "src.application.use_cases.certificate_verification"

V1 = StoredCertificate(record=V1_RECORD, certificate_hash=V1_DIGEST, salt=V1_SALT)
GOLDEN = [
    pytest.param(V1, id="v1-reference"),
    pytest.param(
        StoredCertificate(record=V2_RECORD, certificate_hash=V2_DIGEST, salt=V2_SALT), id="v2-accents"
    ),
    pytest.param(
        StoredCertificate(record=V3_RECORD, certificate_hash=V3_DIGEST, salt=V3_SALT), id="v3-escapes"
    ),
    pytest.param(
        StoredCertificate(record=V4_RECORD, certificate_hash=V4_DIGEST, salt=V4_SALT), id="v4-persian"
    ),
]
SUMMARY_FIELDS = (
    "candidate_name",
    "track",
    "issued_at",
    "technical_score",
    "reasoning_score",
    "independence_score",
)


class FakeCertificates:
    """`CertificateRepository` answering one fixed lookup result, or raising; it records every lookup."""

    def __init__(self, result: object = None, *, error: BaseException | None = None) -> None:
        self.result = CertificateNotFound() if result is None else result
        self.error = error
        self.lookups: list[object] = []

    async def get_by_hash(self, certificate_hash: str) -> LookupResult:
        self.lookups.append(certificate_hash)
        if self.error is not None:
            raise self.error
        return self.result  # type: ignore[return-value]  # tests feed it off-contract values on purpose

    async def add_once(self, certificate: StoredCertificate) -> NoReturn:
        raise AssertionError("verification never writes")

    async def get_by_assessment(self, assessment_id: UUID) -> LookupResult:
        raise AssertionError("verification looks up by hash only")


class RecordingHasher:
    """The real hasher, recording each `matches` call; `seal` is never verification's to call."""

    def __init__(self, error: BaseException | None = None) -> None:
        self.calls: list[tuple[CertificateRecord, bytes, str]] = []
        self.error = error

    def seal(self, record: CertificateRecord) -> NoReturn:
        raise AssertionError("verification never seals")

    def matches(self, record: CertificateRecord, salt: bytes, certificate_hash: str) -> bool:
        self.calls.append((record, salt, certificate_hash))
        if self.error is not None:
            raise self.error
        return HASHER.matches(record, salt, certificate_hash)


def _verification(
    certificates: FakeCertificates, hasher: RecordingHasher | None = None
) -> CertificateVerification:
    repository: CertificateRepository = certificates
    return CertificateVerification(repository, hasher or RecordingHasher())


def _found(record: CertificateRecord = V1_RECORD, salt: bytes = V1_SALT) -> CertificateFound:
    """A stored certificate whose identifier stays the V1 one: tampering changes the record or salt only."""
    return CertificateFound(StoredCertificate(record=record, certificate_hash=V1_DIGEST, salt=salt))


def _v1(**changes: object) -> CertificateRecord:
    return dataclasses.replace(V1_RECORD, **changes)


# --- Valid --------------------------------------------------------------------------------------------------


@pytest.mark.parametrize("stored", GOLDEN)
async def test_golden_vectors_verify_with_their_exact_summary(stored: StoredCertificate) -> None:
    certificates = FakeCertificates(CertificateFound(stored))

    result = await _verification(certificates).verify(stored.certificate_hash)

    record = stored.record
    assert result == VerificationValid(
        PublicCertificateSummary(
            candidate_name=record.candidate_name,
            track=record.track,
            issued_at=record.issued_at,
            technical_score=record.technical_score,
            reasoning_score=record.reasoning_score,
            independence_score=record.independence_score,
        )
    )
    assert certificates.lookups == [stored.certificate_hash]


async def test_reference_vector_summary_holds_each_value_in_its_own_field() -> None:
    result = await _verification(FakeCertificates(CertificateFound(V1))).verify(V1_DIGEST)

    assert isinstance(result, VerificationValid)
    summary = result.summary
    # Literal ADR values: three distinct scores catch any swap between them.
    assert summary.candidate_name == "Maria Silva"
    assert summary.track is Track.DATA_ENGINEER
    assert summary.issued_at == datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC)
    assert summary.technical_score == 87
    assert summary.reasoning_score == 74
    assert summary.independence_score == 91


async def test_name_refused_only_at_issue_still_verifies() -> None:
    # Two spaces in a row break a name rule that runs at issue only; verification does not apply it again,
    # since those rules depend on the Unicode version and the digest already covers the name (ADR 0004).
    record = _v1(candidate_name="Maria  Silva")
    with pytest.raises(InvalidCertificateRecord):
        check_for_issue(record)
    digest = compute_certificate_hash(canonical_bytes(record), V1_SALT)
    stored = StoredCertificate(record=record, certificate_hash=digest, salt=V1_SALT)

    result = await _verification(FakeCertificates(CertificateFound(stored))).verify(digest)

    assert isinstance(result, VerificationValid)
    assert result.summary.candidate_name == "Maria  Silva"


async def test_matches_is_called_with_the_requested_identifier() -> None:
    hasher = RecordingHasher()

    await _verification(FakeCertificates(CertificateFound(V1)), hasher).verify(V1_DIGEST)

    assert hasher.calls == [(V1_RECORD, V1_SALT, V1_DIGEST)]


# --- Not found ----------------------------------------------------------------------------------------------


MALFORMED = [
    pytest.param(V1_DIGEST[:-1], id="63-chars"),
    pytest.param(V1_DIGEST + "0", id="65-chars"),
    pytest.param(V1_DIGEST.upper(), id="uppercase"),
    pytest.param(V1_DIGEST[:-1] + "A", id="one-uppercase"),
    pytest.param("g" * 64, id="non-hex"),
    pytest.param(" " + V1_DIGEST[1:], id="leading-space"),
    pytest.param(V1_DIGEST + "\n", id="trailing-newline"),
    pytest.param(V1_DIGEST[:32] + "-" + V1_DIGEST[33:], id="hyphen"),
    pytest.param(chr(0xFF10) * 64, id="fullwidth-digits"),
    pytest.param("", id="empty"),
    pytest.param(None, id="none"),
    pytest.param(V1_DIGEST.encode(), id="bytes"),
    pytest.param(int(V1_DIGEST, 16), id="int"),
]


@pytest.mark.parametrize("identifier", MALFORMED)
async def test_malformed_identifier_is_not_found_without_lookup_or_log(
    identifier: object, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    # Storage holds a valid certificate, so only the check before the lookup can answer not found.
    certificates = FakeCertificates(CertificateFound(V1))
    hasher = RecordingHasher()

    result = await _verification(certificates, hasher).verify(identifier)

    assert result == VerificationNotFound()
    assert certificates.lookups == []
    assert hasher.calls == []
    assert caplog.records == []


async def test_unknown_identifier_is_not_found() -> None:
    certificates = FakeCertificates(CertificateNotFound())
    hasher = RecordingHasher()

    result = await _verification(certificates, hasher).verify(V2_DIGEST)

    assert result == VerificationNotFound()
    assert certificates.lookups == [V2_DIGEST]
    assert hasher.calls == []


async def test_identifier_is_passed_to_storage_unchanged() -> None:
    certificates = FakeCertificates()

    await _verification(certificates).verify(V3_DIGEST)

    assert certificates.lookups == [V3_DIGEST]
    assert type(certificates.lookups[0]) is str


async def test_result_reflects_storage_at_the_time_of_the_call() -> None:
    # Not permanent: the same identifier answers differently once storage changes (a future removal).
    certificates = FakeCertificates(CertificateFound(V1))
    verification = _verification(certificates)
    assert isinstance(await verification.verify(V1_DIGEST), VerificationValid)

    certificates.result = CertificateNotFound()

    assert await verification.verify(V1_DIGEST) == VerificationNotFound()


# --- Invalid ------------------------------------------------------------------------------------------------


TAMPERED_FIELDS = [
    pytest.param({"assessment_id": UUID("3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abd")}, id="assessment_id"),
    pytest.param({"candidate_name": "Maria Silvb"}, id="candidate_name"),
    pytest.param({"independence_score": 92}, id="independence_score"),
    pytest.param({"issued_at": datetime(2026, 12, 12, 14, 3, 8, tzinfo=UTC)}, id="issued_at"),
    pytest.param({"reasoning_score": 75}, id="reasoning_score"),
    pytest.param({"technical_score": 88}, id="technical_score"),
    pytest.param({"track": Track.AI_ENGINEER}, id="track"),
]


@pytest.mark.parametrize("changes", TAMPERED_FIELDS)
async def test_each_tampered_field_is_invalid(changes: dict[str, object]) -> None:
    result = await _verification(FakeCertificates(_found(_v1(**changes)))).verify(V1_DIGEST)

    assert result == VerificationInvalid()


def test_tampered_fields_cover_every_record_field_but_format() -> None:
    covered = {name for param in TAMPERED_FIELDS for name in param.values[0]}  # type: ignore[union-attr]
    record_fields = {f.name for f in dataclasses.fields(CertificateRecord)}
    assert covered == record_fields - {"format"}


@pytest.mark.parametrize(
    "fmt", ["attest.ai/certificate/v2", "attest.ai/certificate/V1", "", "attest.ai/certificate/v1 "]
)
async def test_unsupported_format_is_invalid(fmt: str) -> None:
    result = await _verification(FakeCertificates(_found(_v1(format=fmt)))).verify(V1_DIGEST)

    assert result == VerificationInvalid()


@pytest.mark.parametrize(
    "salt",
    [
        pytest.param(bytes([0x01]) + V1_SALT[1:], id="one-byte-changed"),
        pytest.param(V1_SALT[:31], id="31-bytes"),
        pytest.param(V1_SALT + b"\x00", id="33-bytes"),
        pytest.param(b"", id="empty"),
        pytest.param(bytearray(V1_SALT), id="bytearray"),
        pytest.param(V1_SALT.hex(), id="hex-text"),
        pytest.param(None, id="none"),
    ],
)
async def test_corrupted_salt_is_invalid(salt: object) -> None:
    result = await _verification(FakeCertificates(_found(salt=salt))).verify(V1_DIGEST)

    assert result == VerificationInvalid()


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"candidate_name": "Maria\x07Silva"}, id="control-character"),
        pytest.param({"candidate_name": "Mariá"}, id="not-nfc"),
        pytest.param({"candidate_name": ""}, id="empty-name"),
        pytest.param({"technical_score": 101}, id="score-over-100"),
        pytest.param({"reasoning_score": -1}, id="score-under-0"),
        pytest.param({"independence_score": True}, id="bool-score"),
        pytest.param({"technical_score": 87.0}, id="float-score"),
        pytest.param({"issued_at": datetime(2026, 12, 12, 14, 3, 7)}, id="naive-issued-at"),  # noqa: DTZ001 (naive on purpose)
        pytest.param({"issued_at": datetime(2026, 12, 12, 14, 3, 7, 1, tzinfo=UTC)}, id="microseconds"),
        pytest.param({"track": "data_engineer"}, id="track-as-text"),
        pytest.param({"assessment_id": UUID("3f1c9e2a-7b4d-1c8e-9a12-5d6e7f809abc")}, id="uuid-v1"),
        pytest.param({"assessment_id": str(V1_RECORD.assessment_id)}, id="uuid-as-text"),
    ],
)
async def test_record_breaking_a_structural_rule_is_invalid(changes: dict[str, object]) -> None:
    result = await _verification(FakeCertificates(_found(_v1(**changes)))).verify(V1_DIGEST)

    assert result == VerificationInvalid()


async def test_record_that_is_not_a_record_is_invalid() -> None:
    stored = StoredCertificate(record=dataclasses.asdict(V1_RECORD), certificate_hash=V1_DIGEST, salt=V1_SALT)  # type: ignore[arg-type]

    result = await _verification(FakeCertificates(CertificateFound(stored))).verify(V1_DIGEST)

    assert result == VerificationInvalid()


@pytest.mark.parametrize("rule", list(RecordRule))
async def test_invalid_stored_data_is_invalid_not_not_found(rule: RecordRule) -> None:
    hasher = RecordingHasher()

    result = await _verification(FakeCertificates(StoredCertificateInvalid("salt", rule)), hasher).verify(
        V1_DIGEST
    )

    assert result == VerificationInvalid()
    assert hasher.calls == []


async def test_requested_identifier_is_checked_not_the_stored_one() -> None:
    # Storage answers V1's certificate when asked for V2's identifier: V1's record and salt do not recompute
    # to what the recruiter holds, whatever identifier the stored certificate carries.
    certificates = FakeCertificates(CertificateFound(V1))

    assert await _verification(certificates).verify(V2_DIGEST) == VerificationInvalid()


async def test_stored_copy_of_the_identifier_does_not_decide() -> None:
    # The stored copy of the identifier is wrong but the record and salt recompute to the requested one: the
    # check is against what the recruiter holds (ADR 0004), so this is valid.
    stored = StoredCertificate(record=V1_RECORD, certificate_hash=V2_DIGEST, salt=V1_SALT)

    result = await _verification(FakeCertificates(CertificateFound(stored))).verify(V1_DIGEST)

    assert isinstance(result, VerificationValid)


# --- Failures propagate -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    [
        pytest.param(ConnectionError("lost"), id="connection"),
        pytest.param(TimeoutError(), id="timeout"),
        pytest.param(CertificateStorageError("undecodable_row_not_reproduced"), id="storage-error"),
        pytest.param(OSError("disk"), id="os-error"),
    ],
)
async def test_storage_failure_propagates(error: BaseException) -> None:
    hasher = RecordingHasher()

    with pytest.raises(type(error)) as raised:
        await _verification(FakeCertificates(error=error), hasher).verify(V1_DIGEST)

    assert raised.value is error
    assert hasher.calls == []


async def test_hasher_failure_propagates() -> None:
    error = RuntimeError("broken invariant")

    with pytest.raises(RuntimeError) as raised:
        await _verification(FakeCertificates(CertificateFound(V1)), RecordingHasher(error)).verify(V1_DIGEST)

    assert raised.value is error


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(None, id="none"),
        pytest.param(V1, id="bare-stored-certificate"),
        pytest.param(VerificationValid, id="a-class"),
        pytest.param(True, id="true"),
    ],
)
async def test_result_outside_the_contract_raises_and_is_never_a_verdict(result: object) -> None:
    certificates = FakeCertificates()
    certificates.result = result

    with pytest.raises(AssertionError):
        await _verification(certificates).verify(V1_DIGEST)


# --- Public allowlist and confidentiality -------------------------------------------------------------------


def test_summary_has_exactly_the_br_009_fields() -> None:
    assert tuple(f.name for f in dataclasses.fields(PublicCertificateSummary)) == SUMMARY_FIELDS
    assert PublicCertificateSummary.__slots__ == SUMMARY_FIELDS


@pytest.mark.parametrize("cls", [VerificationInvalid, VerificationNotFound])
def test_invalid_and_not_found_carry_no_data(cls: type) -> None:
    assert dataclasses.fields(cls) == ()
    assert cls.__slots__ == ()


def test_valid_carries_only_the_summary() -> None:
    assert tuple(f.name for f in dataclasses.fields(VerificationValid)) == ("summary",)


async def test_summary_holds_no_private_value() -> None:
    result = await _verification(FakeCertificates(CertificateFound(V1))).verify(V1_DIGEST)

    assert isinstance(result, VerificationValid)
    summary = result.summary
    for private in ("salt", "assessment_id", "format", "certificate_hash", "account_id", "record"):
        assert not hasattr(summary, private)
    values = [getattr(summary, name) for name in SUMMARY_FIELDS]
    assert V1_SALT not in values
    assert V1_RECORD.assessment_id not in values
    assert V1_DIGEST not in values


async def test_summary_is_immutable() -> None:
    result = await _verification(FakeCertificates(CertificateFound(V1))).verify(V1_DIGEST)

    assert isinstance(result, VerificationValid)
    with pytest.raises(dataclasses.FrozenInstanceError):
        result.summary.technical_score = 100  # type: ignore[misc]


async def test_reprs_show_no_candidate_data_or_score() -> None:
    result = await _verification(FakeCertificates(CertificateFound(V1))).verify(V1_DIGEST)

    assert repr(result) == "VerificationValid(summary=PublicCertificateSummary())"
    assert repr(VerificationInvalid()) == "VerificationInvalid()"
    assert repr(VerificationNotFound()) == "VerificationNotFound()"


def _all_log_text(caplog: pytest.LogCaptureFixture) -> str:
    return "\n".join(record.getMessage() for record in caplog.records)


SECRETS = [
    V1_DIGEST,
    V1_DIGEST[: ID_PREFIX_LENGTH + 1],
    V1_SALT.hex(),
    "Maria Silva",
    "Maria",
    str(V1_RECORD.assessment_id),
    V1_RECORD.assessment_id.hex,
    canonical_bytes(V1_RECORD).decode(),
    "attest.ai/certificate/v1",
    "2026-12-12",
    "data_engineer",
]


@pytest.mark.parametrize(
    "result",
    [
        pytest.param(CertificateFound(V1), id="valid"),
        pytest.param(CertificateNotFound(), id="not-found"),
        pytest.param(_found(_v1(technical_score=88)), id="digest-mismatch"),
        pytest.param(_found(_v1(candidate_name="Maria\x07Silva")), id="structural"),
        pytest.param(_found(salt=V1_SALT[:31]), id="salt"),
        pytest.param(StoredCertificateInvalid("candidate_name", RecordRule.CONTROL_CHARACTER), id="stored"),
    ],
)
async def test_logs_hold_at_most_the_identifier_prefix(
    result: object, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)

    await _verification(FakeCertificates(result)).verify(V1_DIGEST)

    text = _all_log_text(caplog)
    assert caplog.records, "every outcome of a lookup leaves one line"
    for secret in SECRETS:
        assert secret not in text
    for record in caplog.records:
        assert record.args is None or V1_DIGEST not in map(str, record.args)  # type: ignore[arg-type]
        assert record.exc_info is None
    assert V1_DIGEST[:ID_PREFIX_LENGTH] in text


async def test_invalid_stored_data_logs_its_field_and_rule(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger=LOGGER)
    stored = StoredCertificateInvalid("candidate_name", RecordRule.CONTROL_CHARACTER)

    await _verification(FakeCertificates(stored)).verify(V1_DIGEST)

    [line] = [r for r in caplog.records if r.name == LOGGER]
    assert line.levelno == logging.WARNING
    assert line.getMessage() == (
        "certificate verification: outcome=invalid reason=invalid_record field=candidate_name "
        f"rule=control_character id_prefix={V1_DIGEST[:12]}"
    )


async def test_digest_failure_is_a_warning_and_valid_or_not_found_is_debug(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG, logger=LOGGER)

    for result in (CertificateFound(V1), CertificateNotFound(), _found(_v1(technical_score=88))):
        await _verification(FakeCertificates(result)).verify(V1_DIGEST)

    lines = [(r.levelno, r.getMessage()) for r in caplog.records if r.name == LOGGER]
    prefix = V1_DIGEST[:12]
    assert lines == [
        (logging.DEBUG, f"certificate verification: outcome=valid id_prefix={prefix}"),
        (logging.DEBUG, f"certificate verification: outcome=not_found id_prefix={prefix}"),
        (
            logging.WARNING,
            f"certificate verification: outcome=invalid reason=digest_check_failed id_prefix={prefix}",
        ),
    ]


async def test_propagated_failure_adds_no_log_line(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG, logger=LOGGER)

    with pytest.raises(ConnectionError):
        await _verification(FakeCertificates(error=ConnectionError())).verify(V1_DIGEST)

    assert [r for r in caplog.records if r.name == LOGGER] == []
