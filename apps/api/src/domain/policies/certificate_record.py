"""Rules for the canonical certificate record v1 (ADR 0004, amendment of 2026-12-08).

Two levels, kept apart on purpose:

- `check_structure` runs at issue and at verification. It holds only rules that do not depend on the Unicode
  version (exact types, ranges, NFC, length, the fixed control-character set), so a stored record checked as
  untrusted input never turns invalid after a Python upgrade.
- `check_for_issue` adds the name rules, which read Unicode categories and therefore run at issue only.
  `check_candidate_name` applies every rule a name meets at issue, for the account's name entry.

A refused value never reaches the raised exception, its message or its chained context: helpers that catch a
library error return a flag, and the refusal is raised outside the `except` block.
"""

import re
import unicodedata
from datetime import datetime, timedelta
from uuid import UUID

from src.domain.entities.certificate import CERTIFICATE_FORMAT_V1, CertificateRecord
from src.domain.exceptions.certificate import InvalidCertificateRecord, RecordRule
from src.domain.value_objects.track import Track

SALT_LENGTH = 32
NAME_MAX_LENGTH = 120
SCORE_MIN = 0
SCORE_MAX = 100
YEAR_MIN = 2000
YEAR_MAX = 9999

_NAME_FIELD = "candidate_name"
_CERTIFICATE_HASH = re.compile(r"[0-9a-f]{64}")

_REFUSED_CATEGORIES = frozenset({"Cc", "Cs", "Co", "Cn", "Cf", "Zl", "Zp"})
_JOINERS = frozenset({"\u200c", "\u200d"})
_JOINER_NEIGHBOUR_CATEGORIES = frozenset({"Lo", "Mn", "Mc"})
_VIRAMA_COMBINING_CLASS = 9
_HANGUL_FILLERS = frozenset({"\u115f", "\u1160", "\u3164", "\uffa0"})
_ZERO = timedelta(0)

# What `datetime.utcoffset()` raises for a malformed `tzinfo`: the base class's NotImplementedError, TypeError
# for a result that is not a timedelta, ValueError for one of 24 hours or more. Anything else is a programming
# error and propagates.
_MALFORMED_TZINFO_ERRORS = (NotImplementedError, TypeError, ValueError)


def is_well_formed_certificate_hash(value: object) -> bool:
    """Exactly 64 lowercase hex characters. Anything else is not found, without a lookup (ADR 0004)."""
    return type(value) is str and _CERTIFICATE_HASH.fullmatch(value) is not None


def is_valid_salt(value: object) -> bool:
    return type(value) is bytes and len(value) == SALT_LENGTH


def has_control_character(value: str) -> bool:
    """U+0000 to U+001F and U+007F to U+009F: a fixed set, independent of the Unicode version."""
    return any(ord(char) <= 0x1F or 0x7F <= ord(char) <= 0x9F for char in value)


def check_structure(record: object) -> CertificateRecord:
    """The checks for issue and verification. Returns the record typed, or raises with the field and rule."""
    if type(record) is not CertificateRecord:
        raise InvalidCertificateRecord("record", RecordRule.TYPE)

    if type(record.format) is not str:
        raise InvalidCertificateRecord("format", RecordRule.TYPE)
    if record.format != CERTIFICATE_FORMAT_V1:
        raise InvalidCertificateRecord("format", RecordRule.UNSUPPORTED)

    _check_assessment_id(record.assessment_id)
    _check_name_structure(record.candidate_name)
    _check_issued_at(record.issued_at)
    for name, score in (
        ("independence_score", record.independence_score),
        ("reasoning_score", record.reasoning_score),
        ("technical_score", record.technical_score),
    ):
        _check_score(name, score)
    if type(record.track) is not Track:
        raise InvalidCertificateRecord("track", RecordRule.TYPE)
    return record


def check_for_issue(record: object) -> CertificateRecord:
    """The structural checks plus the name rules that apply at issue only."""
    checked = check_structure(record)
    _check_name_for_issue(checked.candidate_name)
    return checked


def check_candidate_name(value: object) -> str:
    """Every rule a candidate name meets at issue, structural and issue-only, without building a record.

    The account's name entry applies this, so issuing never fails on a name the account accepted (ADR 0004).
    Raises `InvalidCertificateRecord` with field `candidate_name` and the rule broken.
    """
    name = _check_name_structure(value)
    _check_name_for_issue(name)
    return name


def _check_assessment_id(value: object) -> None:
    if type(value) is not UUID:
        raise InvalidCertificateRecord("assessment_id", RecordRule.TYPE)
    # `version` is None unless the variant is RFC 4122, so this also checks the variant.
    if value.version != 4:
        raise InvalidCertificateRecord("assessment_id", RecordRule.UUID_VERSION)


def _check_name_structure(value: object) -> str:
    if type(value) is not str:
        raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.TYPE)
    if not 1 <= len(value) <= NAME_MAX_LENGTH:
        raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.LENGTH)
    if not _is_utf8_encodable(value):
        raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.ENCODING)
    if has_control_character(value):
        raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.CONTROL_CHARACTER)
    if not unicodedata.is_normalized("NFC", value):
        raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.NORMALIZATION)
    return value


def _is_utf8_encodable(value: str) -> bool:
    # A lone surrogate: a `str` can hold one, UTF-8 cannot. The UnicodeEncodeError holds the whole string.
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _check_issued_at(value: object) -> None:
    if type(value) is not datetime:
        raise InvalidCertificateRecord("issued_at", RecordRule.TYPE)
    if value.tzinfo is None or _utc_offset(value) != _ZERO:
        raise InvalidCertificateRecord("issued_at", RecordRule.TIMEZONE)
    if value.microsecond != 0:
        raise InvalidCertificateRecord("issued_at", RecordRule.PRECISION)
    if not YEAR_MIN <= value.year <= YEAR_MAX:
        raise InvalidCertificateRecord("issued_at", RecordRule.RANGE)


def _utc_offset(value: datetime) -> timedelta | None:
    """The offset, or None when the `tzinfo` is malformed."""
    try:
        return value.utcoffset()
    except _MALFORMED_TZINFO_ERRORS:
        return None


def _check_score(name: str, value: object) -> None:
    # `type(...) is int` refuses `bool`, which `isinstance` would accept.
    if type(value) is not int:
        raise InvalidCertificateRecord(name, RecordRule.TYPE)
    if not SCORE_MIN <= value <= SCORE_MAX:
        raise InvalidCertificateRecord(name, RecordRule.RANGE)


def _check_name_for_issue(name: str) -> None:
    for index, char in enumerate(name):
        category = unicodedata.category(char)
        if char in _JOINERS:
            if not _joiner_allowed(name, index):
                raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.JOINER)
            continue
        if category in _REFUSED_CATEGORIES or char in _HANGUL_FILLERS:
            raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.CHARACTER)
        if category == "Zs" and index > 0 and unicodedata.category(name[index - 1]) == "Zs":
            raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.SPACING)

    first = unicodedata.category(name[0])
    if first.startswith("M"):
        raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.LEADING_MARK)
    if first == "Zs" or unicodedata.category(name[-1]) == "Zs":
        raise InvalidCertificateRecord(_NAME_FIELD, RecordRule.SPACING)


def _joiner_allowed(name: str, index: int) -> bool:
    """ZWNJ or ZWJ: not first, and after a virama or between two Lo, Mn or Mc characters."""
    if index == 0:
        return False
    previous = name[index - 1]
    if unicodedata.combining(previous) == _VIRAMA_COMBINING_CLASS:
        return True
    if index + 1 >= len(name):
        return False
    return (
        unicodedata.category(previous) in _JOINER_NEIGHBOUR_CATEGORIES
        and unicodedata.category(name[index + 1]) in _JOINER_NEIGHBOUR_CATEGORIES
    )
