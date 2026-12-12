"""ADR 0004: canonical certificate record v1, its validation and the salted SHA-256 certificate hash.

Every expected byte string and digest below is written out by hand from the ADR, not produced by the code
under test; `test_golden_vectors_are_self_consistent` checks them with `hashlib` alone.
"""

import dataclasses
import enum
import hashlib
import json
import logging
import secrets
from datetime import UTC, datetime, timedelta, timezone, tzinfo
from uuid import UUID

import pytest

from src.application.ports.certificate import CertificateHasher, SealedCertificate
from src.domain.entities.certificate import CERTIFICATE_FORMAT_V1, CertificateRecord
from src.domain.exceptions.certificate import InvalidCertificateRecord, RecordRule
from src.domain.policies.certificate_record import (
    check_candidate_name,
    check_for_issue,
    check_structure,
    is_well_formed_certificate_hash,
)
from src.domain.value_objects.track import Track
from src.infrastructure.cryptography.certificate_hash import Sha256CertificateHasher
from src.infrastructure.cryptography.certificate_hash import _canonical_bytes as canonical_bytes

# --- Golden vectors (ADR 0004) ----------------------------------------------------------------------

V1_RECORD = CertificateRecord(
    assessment_id=UUID("3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abc"),
    candidate_name="Maria Silva",
    independence_score=91,
    issued_at=datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC),
    reasoning_score=74,
    technical_score=87,
    track=Track.DATA_ENGINEER,
)
V1_SALT = bytes(range(32))
V1_CANONICAL = (
    b'{"assessment_id":"3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abc","candidate_name":"Maria Silva",'
    b'"format":"attest.ai/certificate/v1","independence_score":91,"issued_at":"2026-12-12T14:03:07Z",'
    b'"reasoning_score":74,"technical_score":87,"track":"data_engineer"}'
)
V1_HEX = (
    "7b226173736573736d656e745f6964223a2233663163396532612d376234642d346338652d396131322d3564366537663830"
    "39616263222c2263616e6469646174655f6e616d65223a224d617269612053696c7661222c22666f726d6174223a22617474"
    "6573742e61692f63657274696669636174652f7631222c22696e646570656e64656e63655f73636f7265223a39312c226973"
    "737565645f6174223a22323032362d31322d31325431343a30333a30375a222c22726561736f6e696e675f73636f7265223a"
    "37342c22746563686e6963616c5f73636f7265223a38372c22747261636b223a22646174615f656e67696e656572227d"
)
V1_DIGEST = "9306fa4afef5917962ff6cbcdcb07c514ad16f603c77f0e255db8b7ca1aeed41"

V2_RECORD = CertificateRecord(
    assessment_id=UUID("5f0c2b9e-1d34-4a8b-8c21-7e9f40d6a1b3"),
    candidate_name="Jos\u00e9 da Concei\u00e7\u00e3o",
    independence_score=50,
    issued_at=datetime(2027, 1, 31, 23, 59, 59, tzinfo=UTC),
    reasoning_score=0,
    technical_score=100,
    track=Track.AI_ENGINEER,
)
V2_SALT = bytes([0xA5]) * 32
V2_HEX = (
    "7b226173736573736d656e745f6964223a2235663063326239652d316433342d346138622d386332312d3765396634306436"
    "61316233222c2263616e6469646174655f6e616d65223a224a6f73c3a920646120436f6e636569c3a7c3a36f222c22666f72"
    "6d6174223a226174746573742e61692f63657274696669636174652f7631222c22696e646570656e64656e63655f73636f72"
    "65223a35302c226973737565645f6174223a22323032372d30312d33315432333a35393a35395a222c22726561736f6e696e"
    "675f73636f7265223a302c22746563686e6963616c5f73636f7265223a3130302c22747261636b223a2261695f656e67696e"
    "656572227d"
)
V2_DIGEST = "2507394e14d807bed88fbf58b51d8c0fcca3b79705ca88e5660cb11a5cbee760"

V3_RECORD = dataclasses.replace(
    V1_RECORD,
    candidate_name='Ana "Nina" D\'\u00c1vila \\ Jr.',
    track=Track.FULL_STACK_ENGINEER,
)
V3_SALT = bytes(range(32))
V3_HEX = (
    "7b226173736573736d656e745f6964223a2233663163396532612d376234642d346338652d396131322d3564366537663830"
    "39616263222c2263616e6469646174655f6e616d65223a22416e61205c224e696e615c22204427c38176696c61205c5c204a"
    "722e222c22666f726d6174223a226174746573742e61692f63657274696669636174652f7631222c22696e646570656e6465"
    "6e63655f73636f7265223a39312c226973737565645f6174223a22323032362d31322d31325431343a30333a30375a222c22"
    "726561736f6e696e675f73636f7265223a37342c22746563686e6963616c5f73636f7265223a38372c22747261636b223a22"
    "66756c6c5f737461636b5f656e67696e656572227d"
)
V3_DIGEST = "e9330e8a34dd6d91554fa1305513f01d2eb65df297b5032f9e9e7840f8f12a51"

V4_RECORD = CertificateRecord(
    assessment_id=UUID("9a7e4c1b-3f2d-4e8a-b6c5-0d1f2e3a4b5c"),
    candidate_name="\u0633\u0627\u0631\u0627 \u0646\u06cc\u06a9\u200c\u0646\u0627\u0645",
    independence_score=72,
    issued_at=datetime(2026, 12, 13, 8, 0, 0, tzinfo=UTC),
    reasoning_score=80,
    technical_score=65,
    track=Track.DATA_ENGINEER,
)
V4_SALT = bytes(range(0xFF, 0xDF, -1))
V4_HEX = (
    "7b226173736573736d656e745f6964223a2239613765346331622d336632642d346538612d623663352d3064316632653361"
    "34623563222c2263616e6469646174655f6e616d65223a22d8b3d8a7d8b1d8a720d986db8cdaa9e2808cd986d8a7d985222c"
    "22666f726d6174223a226174746573742e61692f63657274696669636174652f7631222c22696e646570656e64656e63655f"
    "73636f7265223a37322c226973737565645f6174223a22323032362d31322d31335430383a30303a30305a222c2272656173"
    "6f6e696e675f73636f7265223a38302c22746563686e6963616c5f73636f7265223a36352c22747261636b223a2264617461"
    "5f656e67696e656572227d"
)
V4_DIGEST = "686ec5027f8f9ec8e06640aae0803b88a22a39883b7d595f480feafc39a1dcf3"

GOLDEN = [
    pytest.param(V1_RECORD, V1_SALT, V1_HEX, 248, V1_DIGEST, id="v1-reference"),
    pytest.param(V2_RECORD, V2_SALT, V2_HEX, 255, V2_DIGEST, id="v2-accents-score-limits"),
    pytest.param(V3_RECORD, V3_SALT, V3_HEX, 271, V3_DIGEST, id="v3-escapes"),
    pytest.param(V4_RECORD, V4_SALT, V4_HEX, 261, V4_DIGEST, id="v4-persian-zwnj"),
]

HASHER = Sha256CertificateHasher()


def _v1(**changes: object) -> CertificateRecord:
    return dataclasses.replace(V1_RECORD, **changes)


# --- Serialization ----------------------------------------------------------------------------------------


def test_v1_hex_spells_the_canonical_text_of_the_adr() -> None:
    assert bytes.fromhex(V1_HEX) == V1_CANONICAL


@pytest.mark.parametrize(("record", "salt", "hex_bytes", "length", "digest"), GOLDEN)
def test_golden_vectors_are_self_consistent(
    record: CertificateRecord, salt: bytes, hex_bytes: str, length: int, digest: str
) -> None:
    expected = bytes.fromhex(hex_bytes)
    assert len(expected) == length
    assert hashlib.sha256(expected + salt).hexdigest() == digest


@pytest.mark.parametrize(("record", "salt", "hex_bytes", "length", "digest"), GOLDEN)
def test_canonical_bytes_match_the_golden_vectors(
    record: CertificateRecord, salt: bytes, hex_bytes: str, length: int, digest: str
) -> None:
    assert canonical_bytes(check_for_issue(record)) == bytes.fromhex(hex_bytes)


@pytest.mark.parametrize(("record", "salt", "hex_bytes", "length", "digest"), GOLDEN)
def test_golden_vectors_verify(
    record: CertificateRecord, salt: bytes, hex_bytes: str, length: int, digest: str
) -> None:
    assert HASHER.matches(record, salt, digest) is True


@pytest.mark.parametrize(("record", "salt", "hex_bytes", "length", "digest"), GOLDEN)
def test_canonical_bytes_equal_sorted_compact_json(
    record: CertificateRecord, salt: bytes, hex_bytes: str, length: int, digest: str
) -> None:
    # An independent oracle: for this input, JCS (RFC 8785) equals sorted, compact, non-ASCII-escaping JSON.
    as_json = {
        "track": record.track.value,
        "technical_score": record.technical_score,
        "reasoning_score": record.reasoning_score,
        "issued_at": record.issued_at.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "independence_score": record.independence_score,
        "format": record.format,
        "candidate_name": record.candidate_name,
        "assessment_id": str(record.assessment_id),
    }
    oracle = json.dumps(as_json, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    assert canonical_bytes(record) == oracle


def test_canonical_bytes_have_no_bom_and_no_whitespace_between_tokens() -> None:
    data = canonical_bytes(V1_RECORD)
    assert not data.startswith(b"\xef\xbb\xbf")
    assert b": " not in data
    assert b", " not in data
    assert data.startswith(b'{"assessment_id":')
    assert data.endswith(b'"track":"data_engineer"}')


def test_canonical_bytes_write_the_uuid_lowercase_hyphenated() -> None:
    record = _v1(assessment_id=UUID("{3F1C9E2A-7B4D-4C8E-9A12-5D6E7F809ABC}"))
    assert canonical_bytes(record) == V1_CANONICAL


def test_canonical_bytes_pad_every_timestamp_part() -> None:
    record = _v1(issued_at=datetime(2001, 2, 3, 4, 5, 6, tzinfo=UTC))
    assert b'"issued_at":"2001-02-03T04:05:06Z"' in canonical_bytes(record)


class _FixedZeroOffset(tzinfo):
    """A hand-written tzinfo with offset zero: accepted, like any zone at offset zero (ADR 0004 decision)."""

    def utcoffset(self, dt: datetime | None) -> timedelta:
        return timedelta(0)


@pytest.mark.parametrize(
    "zone",
    [
        pytest.param(UTC, id="datetime-UTC"),
        pytest.param(timezone(timedelta(0)), id="timezone-zero"),
        pytest.param(timezone(timedelta(0), "GMT"), id="named-GMT"),
        pytest.param(_FixedZeroOffset(), id="custom-zero"),
    ],
)
def test_zero_offset_zones_are_accepted_and_written_as_z(zone: tzinfo) -> None:
    # Standard-library zones only: ZoneInfo needs the tzdata package on Windows, which is not a dependency.
    record = _v1(issued_at=datetime(2026, 12, 12, 14, 3, 7, tzinfo=zone))
    assert canonical_bytes(check_for_issue(record)) == V1_CANONICAL
    assert HASHER.matches(record, V1_SALT, V1_DIGEST) is True


def test_canonical_bytes_write_the_track_value() -> None:
    record = _v1(track=Track.FULL_STACK_ENGINEER)
    assert canonical_bytes(record).endswith(b'"track":"full_stack_engineer"}')


def test_track_values_are_frozen_for_v1() -> None:
    assert [member.value for member in Track] == ["data_engineer", "ai_engineer", "full_stack_engineer"]


def test_record_has_exactly_the_eight_v1_fields() -> None:
    assert sorted(f.name for f in dataclasses.fields(CertificateRecord)) == [
        "assessment_id",
        "candidate_name",
        "format",
        "independence_score",
        "issued_at",
        "reasoning_score",
        "technical_score",
        "track",
    ]
    assert V1_RECORD.format == CERTIFICATE_FORMAT_V1 == "attest.ai/certificate/v1"


def test_record_is_immutable() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        V1_RECORD.technical_score = 100  # type: ignore[misc]


def test_record_refuses_positional_arguments() -> None:
    # Fields are in byte order (independence, issued_at, reasoning, technical): a positional call meant as
    # technical, reasoning, independence would build a valid record with the scores in the wrong fields.
    with pytest.raises(TypeError):
        CertificateRecord(  # type: ignore[misc]
            V1_RECORD.assessment_id, "Maria Silva", 87, V1_RECORD.issued_at, 74, 91, Track.DATA_ENGINEER
        )


def test_keyword_construction_puts_each_score_in_its_field() -> None:
    record = CertificateRecord(
        technical_score=87,
        reasoning_score=74,
        independence_score=91,
        track=Track.DATA_ENGINEER,
        issued_at=datetime(2026, 12, 12, 14, 3, 7, tzinfo=UTC),
        candidate_name="Maria Silva",
        assessment_id=UUID("3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abc"),
    )
    assert (record.technical_score, record.reasoning_score, record.independence_score) == (87, 74, 91)
    assert record == V1_RECORD
    assert canonical_bytes(record) == V1_CANONICAL


def test_record_repr_shows_no_candidate_data() -> None:
    text = repr(V1_RECORD)
    for secret in ("Maria", "3f1c9e2a", "87", "74", "91", "2026", "data_engineer", "attest.ai"):
        assert secret not in text


# --- Validation (structure: issue and verification) --------------------------------------------------------


class _IntSubclass(int):
    pass


class _Score(enum.IntEnum):
    EIGHTY_SEVEN = 87


class _UUIDSubclass(UUID):
    pass


class _DatetimeSubclass(datetime):
    pass


class _StrSubclass(str):
    pass


STRUCTURE_FAILURES = [
    pytest.param(
        {"assessment_id": _UUIDSubclass("3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abc")},
        "assessment_id",
        RecordRule.TYPE,
        id="uuid-subclass",
    ),
    pytest.param(
        {"issued_at": _DatetimeSubclass(2026, 12, 12, 14, 3, 7, tzinfo=UTC)},
        "issued_at",
        RecordRule.TYPE,
        id="datetime-subclass",
    ),
    pytest.param(
        {"candidate_name": _StrSubclass("Maria Silva")},
        "candidate_name",
        RecordRule.TYPE,
        id="name-str-subclass",
    ),
    pytest.param(
        {"assessment_id": "3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abc"},
        "assessment_id",
        RecordRule.TYPE,
        id="uuid-as-text",
    ),
    pytest.param(
        {"assessment_id": UUID("0193b3a2-6f1e-7c4a-9b8d-2f5e1a7c3d90")},
        "assessment_id",
        RecordRule.UUID_VERSION,
        id="uuid-v7",
    ),
    pytest.param(
        {"assessment_id": UUID("3f1c9e2a-7b4d-1c8e-9a12-5d6e7f809abc")},
        "assessment_id",
        RecordRule.UUID_VERSION,
        id="uuid-v1",
    ),
    pytest.param(
        {"assessment_id": UUID("3f1c9e2a-7b4d-4c8e-1a12-5d6e7f809abc")},
        "assessment_id",
        RecordRule.UUID_VERSION,
        id="uuid-v4-bits-wrong-variant",
    ),
    pytest.param({"candidate_name": b"Maria Silva"}, "candidate_name", RecordRule.TYPE, id="name-bytes"),
    pytest.param({"candidate_name": ""}, "candidate_name", RecordRule.LENGTH, id="name-empty"),
    pytest.param({"candidate_name": "a" * 121}, "candidate_name", RecordRule.LENGTH, id="name-121"),
    pytest.param(
        {"candidate_name": "Maria\ud800"}, "candidate_name", RecordRule.ENCODING, id="name-lone-surrogate"
    ),
    pytest.param(
        {"candidate_name": "Maria\nSilva"}, "candidate_name", RecordRule.CONTROL_CHARACTER, id="name-newline"
    ),
    pytest.param(
        {"candidate_name": "Maria\x00"}, "candidate_name", RecordRule.CONTROL_CHARACTER, id="name-nul"
    ),
    pytest.param(
        {"candidate_name": "Maria\x1f"}, "candidate_name", RecordRule.CONTROL_CHARACTER, id="name-u001f"
    ),
    pytest.param(
        {"candidate_name": "Maria\x7f"}, "candidate_name", RecordRule.CONTROL_CHARACTER, id="name-del"
    ),
    pytest.param(
        {"candidate_name": "Maria\x85"}, "candidate_name", RecordRule.CONTROL_CHARACTER, id="name-nel"
    ),
    pytest.param(
        {"candidate_name": "Maria\x9f"}, "candidate_name", RecordRule.CONTROL_CHARACTER, id="name-u009f"
    ),
    pytest.param({"candidate_name": "Jose\u0301"}, "candidate_name", RecordRule.NORMALIZATION, id="name-nfd"),
    pytest.param({"format": "attest.ai/certificate/v2"}, "format", RecordRule.UNSUPPORTED, id="format-v2"),
    pytest.param(
        {"format": "attest.ai/certificate/v1\n"},
        "format",
        RecordRule.UNSUPPORTED,
        id="format-trailing-newline",
    ),
    pytest.param({"format": b"attest.ai/certificate/v1"}, "format", RecordRule.TYPE, id="format-bytes"),
    pytest.param({"issued_at": "2026-12-12T14:03:07Z"}, "issued_at", RecordRule.TYPE, id="time-text"),
    pytest.param(
        {"issued_at": datetime(2026, 12, 12, 14, 3, 7)},  # noqa: DTZ001 (naive on purpose)
        "issued_at",
        RecordRule.TIMEZONE,
        id="time-naive",
    ),
    pytest.param(
        {"issued_at": datetime(2026, 12, 12, 14, 3, 7, tzinfo=timezone(timedelta(hours=-3)))},
        "issued_at",
        RecordRule.TIMEZONE,
        id="time-offset",
    ),
    pytest.param(
        {"issued_at": datetime(2026, 12, 12, 14, 3, 7, tzinfo=timezone(timedelta(hours=5, minutes=30)))},
        "issued_at",
        RecordRule.TIMEZONE,
        id="time-offset-positive",
    ),
    pytest.param(
        {"issued_at": datetime(2026, 12, 12, 14, 3, 7, tzinfo=timezone(timedelta(seconds=1)))},
        "issued_at",
        RecordRule.TIMEZONE,
        id="time-offset-one-second",
    ),
    pytest.param(
        {"issued_at": datetime(2026, 12, 12, 14, 3, 7, 1, tzinfo=UTC)},
        "issued_at",
        RecordRule.PRECISION,
        id="time-microsecond",
    ),
    pytest.param(
        {"issued_at": datetime(1999, 12, 31, 23, 59, 59, tzinfo=UTC)},
        "issued_at",
        RecordRule.RANGE,
        id="time-1999",
    ),
    pytest.param({"track": "data_engineer"}, "track", RecordRule.TYPE, id="track-text"),
]

for _score in ("independence_score", "reasoning_score", "technical_score"):
    STRUCTURE_FAILURES += [
        pytest.param({_score: True}, _score, RecordRule.TYPE, id=f"{_score}-bool"),
        pytest.param({_score: 87.0}, _score, RecordRule.TYPE, id=f"{_score}-float"),
        pytest.param({_score: "87"}, _score, RecordRule.TYPE, id=f"{_score}-text"),
        pytest.param({_score: None}, _score, RecordRule.TYPE, id=f"{_score}-none"),
        pytest.param({_score: _IntSubclass(87)}, _score, RecordRule.TYPE, id=f"{_score}-int-subclass"),
        pytest.param({_score: _Score.EIGHTY_SEVEN}, _score, RecordRule.TYPE, id=f"{_score}-intenum"),
        pytest.param({_score: -1}, _score, RecordRule.RANGE, id=f"{_score}-negative"),
        pytest.param({_score: 101}, _score, RecordRule.RANGE, id=f"{_score}-101"),
    ]


@pytest.mark.parametrize(("changes", "field", "rule"), STRUCTURE_FAILURES)
def test_structure_refuses(changes: dict[str, object], field: str, rule: RecordRule) -> None:
    record = _v1(**changes)
    with pytest.raises(InvalidCertificateRecord) as caught:
        check_structure(record)
    assert (caught.value.field, caught.value.rule) == (field, rule)
    with pytest.raises(InvalidCertificateRecord):
        HASHER.seal(record)
    assert HASHER.matches(record, V1_SALT, V1_DIGEST) is False


def test_structure_refuses_something_that_is_not_a_record() -> None:
    with pytest.raises(InvalidCertificateRecord) as caught:
        check_structure({"candidate_name": "Maria Silva"})
    assert caught.value.field == "record"


@pytest.mark.parametrize(
    "changes",
    [
        pytest.param({"candidate_name": "a"}, id="name-1"),
        pytest.param({"candidate_name": "a" * 120}, id="name-120"),
        pytest.param({"issued_at": datetime(2000, 1, 1, 0, 0, 0, tzinfo=UTC)}, id="time-2000"),
        pytest.param({"issued_at": datetime(9999, 12, 31, 23, 59, 59, tzinfo=UTC)}, id="time-9999"),
        pytest.param({"technical_score": 0, "reasoning_score": 100}, id="score-limits"),
    ],
)
def test_structure_accepts_the_limits(changes: dict[str, object]) -> None:
    check_for_issue(_v1(**changes))


def test_name_length_counts_code_points_not_bytes() -> None:
    check_for_issue(_v1(candidate_name="\u00e7" * 120))


def test_error_message_names_field_and_rule_but_not_the_value() -> None:
    with pytest.raises(InvalidCertificateRecord) as caught:
        check_structure(_v1(candidate_name="Maria\nSecretname"))
    message = str(caught.value)
    assert "candidate_name" in message
    assert "control_character" in message
    assert "Secretname" not in message


# --- Name rules (issue only) -------------------------------------------------------------------------------

ISSUE_NAME_FAILURES = [
    pytest.param("Maria\u200bSilva", RecordRule.CHARACTER, id="zero-width-space"),
    pytest.param("Maria\u00adSilva", RecordRule.CHARACTER, id="soft-hyphen"),
    pytest.param("\ufeffMaria", RecordRule.CHARACTER, id="bom"),
    pytest.param("Maria\u202eSilva", RecordRule.CHARACTER, id="right-to-left-override"),
    pytest.param("Maria\u2066Silva\u2069", RecordRule.CHARACTER, id="bidi-isolate"),
    pytest.param("Maria\u2028Silva", RecordRule.CHARACTER, id="line-separator"),
    pytest.param("Maria\u2029Silva", RecordRule.CHARACTER, id="paragraph-separator"),
    pytest.param("Maria\ue000", RecordRule.CHARACTER, id="private-use"),
    pytest.param("Maria\u0378", RecordRule.CHARACTER, id="unassigned"),
    pytest.param("Maria\u3164Silva", RecordRule.CHARACTER, id="hangul-filler-3164"),
    pytest.param("\u115f", RecordRule.CHARACTER, id="hangul-filler-115f"),
    pytest.param("Maria\u1160", RecordRule.CHARACTER, id="hangul-filler-1160"),
    pytest.param("Maria\uffa0", RecordRule.CHARACTER, id="hangul-filler-ffa0"),
    pytest.param("\u200cMaria", RecordRule.JOINER, id="joiner-first"),
    pytest.param("Maria\u200d", RecordRule.JOINER, id="joiner-last-after-latin"),
    pytest.param("Maria\u200cSilva", RecordRule.JOINER, id="joiner-between-latin"),
    pytest.param("\u0646\u200c Silva", RecordRule.JOINER, id="joiner-before-space"),
    pytest.param("\u0301Maria", RecordRule.LEADING_MARK, id="leading-mark"),
    pytest.param(" Maria", RecordRule.SPACING, id="leading-space"),
    pytest.param("Maria ", RecordRule.SPACING, id="trailing-space"),
    pytest.param("Maria  Silva", RecordRule.SPACING, id="double-space"),
    pytest.param("Maria\u00a0\u3000Silva", RecordRule.SPACING, id="mixed-double-space"),
    pytest.param("\u00a0Maria", RecordRule.SPACING, id="leading-no-break-space"),
]


@pytest.mark.parametrize(("name", "rule"), ISSUE_NAME_FAILURES)
def test_issue_refuses_names(name: str, rule: RecordRule) -> None:
    record = _v1(candidate_name=name)
    check_structure(record)  # passes the structural checks: these rules are issue-only
    with pytest.raises(InvalidCertificateRecord) as caught:
        check_for_issue(record)
    assert (caught.value.field, caught.value.rule) == ("candidate_name", rule)
    with pytest.raises(InvalidCertificateRecord):
        HASHER.seal(record)


@pytest.mark.parametrize(
    "name",
    [
        pytest.param("Jos\u00e9 da Concei\u00e7\u00e3o", id="latin-accents"),
        pytest.param(V4_RECORD.candidate_name, id="persian-zwnj"),
        pytest.param("\u0915\u094d\u200d\u0937", id="devanagari-zwj-after-virama"),
        pytest.param("\u0d28\u0d4d\u200d", id="malayalam-zwj-after-virama-last"),
        pytest.param("\u5c71\u7530\u82b1\u5b50", id="japanese"),
        pytest.param("\u845b\U000e0100", id="ideographic-variation-selector"),
        pytest.param("\u1828\u180b", id="mongolian-variation-selector"),
        pytest.param("Zo\u00eb O'Brien-Smith", id="apostrophe-hyphen"),
        pytest.param("\uae40\ubbfc\uc900", id="korean"),
        pytest.param("Jo\u00e3o\u00a0Silva", id="single-no-break-space"),
    ],
)
def test_issue_accepts_names(name: str) -> None:
    check_for_issue(_v1(candidate_name=name))


# --- Cryptographic behaviour -------------------------------------------------------------------------------


def test_adapter_satisfies_the_port() -> None:
    hasher: CertificateHasher = Sha256CertificateHasher()
    assert isinstance(hasher.seal(V1_RECORD), SealedCertificate)


def test_seal_uses_a_fresh_32_byte_salt_and_hashes_canonical_bytes_with_it() -> None:
    sealed = HASHER.seal(V1_RECORD)
    assert type(sealed.salt) is bytes
    assert len(sealed.salt) == 32
    assert is_well_formed_certificate_hash(sealed.certificate_hash)
    assert sealed.certificate_hash == hashlib.sha256(V1_CANONICAL + sealed.salt).hexdigest()
    assert HASHER.matches(V1_RECORD, sealed.salt, sealed.certificate_hash) is True


def test_seal_draws_exactly_32_bytes_from_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[int] = []

    def fixed_token_bytes(length: int) -> bytes:
        calls.append(length)
        return V1_SALT

    monkeypatch.setattr(secrets, "token_bytes", fixed_token_bytes)
    sealed = HASHER.seal(V1_RECORD)
    assert calls == [32]
    assert sealed.salt == V1_SALT
    assert sealed.certificate_hash == V1_DIGEST  # the ADR reference vector, reached through seal


def test_seal_is_not_deterministic() -> None:
    first = HASHER.seal(V1_RECORD)
    second = HASHER.seal(V1_RECORD)
    assert first.salt != second.salt
    assert first.certificate_hash != second.certificate_hash


def test_sealed_certificate_is_immutable_and_hides_the_salt() -> None:
    sealed = HASHER.seal(V1_RECORD)
    with pytest.raises(dataclasses.FrozenInstanceError):
        sealed.salt = b""  # type: ignore[misc]
    assert repr(sealed.salt) not in repr(sealed)
    assert sealed.salt.hex() not in repr(sealed)
    assert sealed.certificate_hash[:12] not in repr(sealed)


# Each change to V1 with its digest under the V1 salt, computed by hand from the ADR's canonical form.
TAMPERED = [
    pytest.param(
        {"technical_score": 88},
        "56fd3c3334166590ae5dc3a1a3f6079aab5a0ab6b428fada1608de9314aaf87a",
        id="technical-score",
    ),
    pytest.param(
        {"technical_score": 74, "reasoning_score": 87},
        "937f58e7d4fbf06950400741979646cdda55adfc4331f388510b88f45a11f4ec",
        id="scores-swapped",
    ),
    pytest.param(
        {"candidate_name": "Maria  Silva"},
        "fbea08659ffe169c110830b373975676caca169b6b6d0d8a6ccd9c0ef7ac50ba",
        id="name-double-space",
    ),
    pytest.param(
        {"issued_at": datetime(2026, 12, 12, 14, 3, 8, tzinfo=UTC)},
        "56522e0756af5f0d126b5bd42e546b9b31506a4a97df1dc9e86dd405461215a3",
        id="issued-at-plus-1s",
    ),
    pytest.param(
        {"track": Track.AI_ENGINEER},
        "6f890d04cb7c67d4541dc7bebc48ff27a8da96f6360848822a09babc865fef3a",
        id="track",
    ),
    pytest.param(
        {"assessment_id": UUID("3f1c9e2a-7b4d-4c8e-9a12-5d6e7f809abd")},
        "fddbbdd6be22eaee35406b246a22a72e06236a57e01e3949d7e3b26b8aadf383",
        id="assessment-id",
    ),
]


@pytest.mark.parametrize(("changes", "digest"), TAMPERED)
def test_tampered_record_does_not_match_the_original_hash(changes: dict[str, object], digest: str) -> None:
    tampered = _v1(**changes)
    assert HASHER.matches(tampered, V1_SALT, V1_DIGEST) is False
    assert HASHER.matches(tampered, V1_SALT, digest) is True


@pytest.mark.parametrize(
    "field",
    [
        "assessment_id",
        "candidate_name",
        "independence_score",
        "issued_at",
        "reasoning_score",
        "technical_score",
        "track",
    ],
)
def test_every_field_is_covered_by_the_hash(field: str) -> None:
    replacements: dict[str, object] = {
        "assessment_id": UUID("00000000-0000-4000-8000-000000000000"),
        "candidate_name": "Maria Silvb",
        "independence_score": 90,
        "issued_at": datetime(2026, 12, 12, 14, 3, 6, tzinfo=UTC),
        "reasoning_score": 75,
        "technical_score": 86,
        "track": Track.FULL_STACK_ENGINEER,
    }
    assert HASHER.matches(_v1(**{field: replacements[field]}), V1_SALT, V1_DIGEST) is False


def test_tampered_salt_does_not_match() -> None:
    salt = V1_SALT[:-1] + b"\x1e"
    assert HASHER.matches(V1_RECORD, salt, V1_DIGEST) is False
    assert HASHER.matches(V1_RECORD, salt, "0213f91db9fd97938ba773ae82fdcefe03bcdc73c6f91e28c40449fff477cb17")


def test_salt_is_part_of_the_hash() -> None:
    unsalted = "d107548e86ac2d3addcb752d43537904079bd55b8a637d61e82092dc16d92a7e"
    assert hashlib.sha256(V1_CANONICAL).hexdigest() == unsalted
    assert HASHER.matches(V1_RECORD, b"", unsalted) is False


@pytest.mark.parametrize(
    "certificate_hash",
    [
        pytest.param("8306fa4afef5917962ff6cbcdcb07c514ad16f603c77f0e255db8b7ca1aeed41", id="first-char"),
        pytest.param("9306fa4afef5917962ff6cbcdcb07c514ad16f603c77f0e255db8b7ca1aeed40", id="last-char"),
        pytest.param("0" * 64, id="zeros"),
    ],
)
def test_tampered_hash_does_not_match(certificate_hash: str) -> None:
    assert HASHER.matches(V1_RECORD, V1_SALT, certificate_hash) is False


@pytest.mark.parametrize(
    "certificate_hash",
    [
        pytest.param(V1_DIGEST.upper(), id="uppercase"),
        pytest.param(V1_DIGEST + "\n", id="trailing-newline"),
        pytest.param(" " + V1_DIGEST, id="leading-space"),
        pytest.param(V1_DIGEST[:-1], id="63-chars"),
        pytest.param(V1_DIGEST + "0", id="65-chars"),
        pytest.param(V1_DIGEST[:-1] + "\u0669", id="arabic-indic-digit"),
        pytest.param(V1_DIGEST[:-1] + "g", id="non-hex"),
        pytest.param(V1_DIGEST.encode(), id="bytes"),
        pytest.param("", id="empty"),
        pytest.param(None, id="none"),
    ],
)
def test_malformed_hash_is_refused(certificate_hash: object) -> None:
    assert is_well_formed_certificate_hash(certificate_hash) is False
    assert HASHER.matches(V1_RECORD, V1_SALT, certificate_hash) is False


@pytest.mark.parametrize(
    "salt",
    [
        pytest.param(V1_SALT[:31], id="31-bytes"),
        pytest.param(V1_SALT + b"\x00", id="33-bytes"),
        pytest.param(bytearray(V1_SALT), id="bytearray"),
        pytest.param(memoryview(V1_SALT), id="memoryview"),
        pytest.param(V1_SALT.hex(), id="hex-text"),
        pytest.param(None, id="none"),
    ],
)
def test_malformed_salt_is_refused(salt: object) -> None:
    assert HASHER.matches(V1_RECORD, salt, V1_DIGEST) is False


@pytest.mark.parametrize(
    "record",
    [
        pytest.param(None, id="none"),
        pytest.param({"candidate_name": "Maria Silva"}, id="dict"),
        pytest.param(V1_CANONICAL, id="canonical-bytes"),
    ],
)
def test_malformed_stored_record_is_refused(record: object) -> None:
    assert HASHER.matches(record, V1_SALT, V1_DIGEST) is False


def test_stored_record_with_control_character_is_invalid_even_if_the_hash_matches() -> None:
    # A record written straight to storage, bypassing issue, with the digest of its raw bytes.
    record = _v1(candidate_name="Maria\nSilva")
    raw = V1_CANONICAL.replace(b"Maria Silva", b"Maria\nSilva")
    assert HASHER.matches(record, V1_SALT, hashlib.sha256(raw + V1_SALT).hexdigest()) is False


def test_stored_record_with_unknown_format_is_invalid_even_if_the_hash_matches() -> None:
    record = _v1(format="attest.ai/certificate/v2")
    raw = V1_CANONICAL.replace(b"certificate/v1", b"certificate/v2")
    assert HASHER.matches(record, V1_SALT, hashlib.sha256(raw + V1_SALT).hexdigest()) is False


@pytest.mark.parametrize(
    ("name", "name_bytes"),
    [
        pytest.param("Maria\u200bSilva", b"Maria\xe2\x80\x8bSilva", id="zero-width-space"),
        pytest.param("Maria\u0378", b"Maria\xcd\xb8", id="unassigned-today"),
        pytest.param(" Maria", b" Maria", id="leading-space"),
    ],
)
def test_verification_does_not_apply_the_issue_only_name_rules(name: str, name_bytes: bytes) -> None:
    # A name refused at issue today may have been accepted under another Unicode version: still consistent.
    record = _v1(candidate_name=name)
    raw = V1_CANONICAL.replace(b"Maria Silva", name_bytes)
    assert HASHER.matches(record, V1_SALT, hashlib.sha256(raw + V1_SALT).hexdigest()) is True


def test_malformed_identifier_is_refused_without_a_log_line(caplog: pytest.LogCaptureFixture) -> None:
    # Request input: logging it would let a client flood the log. The use case refuses it before any lookup.
    caplog.set_level(logging.DEBUG)
    for certificate_hash in (V1_DIGEST.upper(), "x" * 10_000, "\n" + V1_DIGEST, None):
        assert HASHER.matches(V1_RECORD, V1_SALT, certificate_hash) is False  # type: ignore[arg-type]
    assert caplog.records == []


def test_a_match_or_a_mismatch_writes_no_log_line(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    assert HASHER.matches(V1_RECORD, V1_SALT, V1_DIGEST) is True
    assert HASHER.matches(V1_RECORD, V1_SALT, "0" * 64) is False
    assert caplog.records == []


def test_stored_data_faults_log_one_warning_without_sensitive_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.DEBUG)
    HASHER.matches(_v1(candidate_name="Maria\nSecretname"), V1_SALT, V1_DIGEST)
    HASHER.matches(_v1(format="attest.ai/certificate/v1\r\nforged log line"), V1_SALT, V1_DIGEST)
    HASHER.matches(V1_RECORD, V1_SALT[:31], V1_DIGEST)
    assert [record.levelno for record in caplog.records] == [logging.WARNING] * 3
    text = caplog.text
    for secret in ("Secretname", "forged", V1_DIGEST[:13], V1_SALT[:31].hex()[:8], "Maria"):
        assert secret not in text
    assert "field=candidate_name rule=control_character" in text
    assert "field=format rule=unsupported" in text
    assert "reason=malformed_salt" in text
    assert text.count(f"id_prefix={V1_DIGEST[:12]}") == 3


# --- Malformed time zones ----------------------------------------------------------------------------------


class _NoOffset(tzinfo):
    """A tzinfo that does not implement utcoffset: the base class raises NotImplementedError."""


class _DayLongOffset(tzinfo):
    def utcoffset(self, dt: datetime | None) -> timedelta:
        return timedelta(hours=24)  # datetime refuses it with ValueError


class _NotATimedelta(tzinfo):
    def utcoffset(self, dt: datetime | None) -> timedelta:
        return 0  # type: ignore[return-value]  # datetime refuses it with TypeError


class _SecretInError(tzinfo):
    def utcoffset(self, dt: datetime | None) -> timedelta:
        raise ValueError("Secretname")


class _Buggy(tzinfo):
    def utcoffset(self, dt: datetime | None) -> timedelta:
        raise RuntimeError("programming error")


@pytest.mark.parametrize(
    "zone",
    [
        pytest.param(_NoOffset(), id="not-implemented"),
        pytest.param(_DayLongOffset(), id="offset-24h"),
        pytest.param(_NotATimedelta(), id="offset-not-timedelta"),
        pytest.param(_SecretInError(), id="value-error-with-text"),
    ],
)
def test_malformed_time_zone_is_refused_without_leaking_the_cause(zone: tzinfo) -> None:
    record = _v1(issued_at=datetime(2026, 12, 12, 14, 3, 7, tzinfo=zone))
    with pytest.raises(InvalidCertificateRecord) as caught:
        check_structure(record)
    assert (caught.value.field, caught.value.rule) == ("issued_at", RecordRule.TIMEZONE)
    assert caught.value.__cause__ is None
    assert caught.value.__context__ is None
    with pytest.raises(InvalidCertificateRecord):
        HASHER.seal(record)
    assert HASHER.matches(record, V1_SALT, V1_DIGEST) is False


def test_unexpected_time_zone_error_propagates() -> None:
    # Only the errors datetime documents for a malformed tzinfo are refusals; a bug is not hidden.
    record = _v1(issued_at=datetime(2026, 12, 12, 14, 3, 7, tzinfo=_Buggy()))
    with pytest.raises(RuntimeError):
        HASHER.matches(record, V1_SALT, V1_DIGEST)
    with pytest.raises(RuntimeError):
        HASHER.seal(record)


def test_encoding_refusal_does_not_chain_the_unicode_error() -> None:
    # A UnicodeEncodeError holds the whole string, the name included.
    with pytest.raises(InvalidCertificateRecord) as caught:
        check_structure(_v1(candidate_name="Secretname\ud800"))
    assert caught.value.__context__ is None
    assert "Secretname" not in repr(caught.value)
    assert "Secretname" not in str(caught.value.args)


# --- Candidate name helper (account name entry) ------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        V1_RECORD.candidate_name,
        V2_RECORD.candidate_name,
        V3_RECORD.candidate_name,
        V4_RECORD.candidate_name,
        "\u0915\u094d\u200d\u0937",
        "a" * 120,
    ],
)
def test_candidate_name_helper_accepts_and_returns_the_name_unchanged(name: str) -> None:
    assert check_candidate_name(name) is name


NAME_HELPER_FAILURES = [
    pytest.param(b"Maria", RecordRule.TYPE, id="bytes"),
    pytest.param(None, RecordRule.TYPE, id="none"),
    pytest.param("", RecordRule.LENGTH, id="empty"),
    pytest.param("a" * 121, RecordRule.LENGTH, id="121"),
    pytest.param("Maria\ud800", RecordRule.ENCODING, id="lone-surrogate"),
    pytest.param("Maria\tSilva", RecordRule.CONTROL_CHARACTER, id="tab"),
    pytest.param("Jose\u0301", RecordRule.NORMALIZATION, id="nfd"),
    *ISSUE_NAME_FAILURES,
]


@pytest.mark.parametrize(("name", "rule"), NAME_HELPER_FAILURES)
def test_candidate_name_helper_refuses_exactly_what_issue_refuses(name: object, rule: RecordRule) -> None:
    with pytest.raises(InvalidCertificateRecord) as from_helper:
        check_candidate_name(name)
    with pytest.raises(InvalidCertificateRecord) as from_issue:
        check_for_issue(_v1(candidate_name=name))
    assert (from_helper.value.field, from_helper.value.rule) == ("candidate_name", rule)
    assert (from_issue.value.field, from_issue.value.rule) == ("candidate_name", rule)
