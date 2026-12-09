from enum import StrEnum


class RecordRule(StrEnum):
    """Why a certificate record was refused. Diagnostics name the field and the rule, never the value."""

    TYPE = "type"
    RANGE = "range"
    UUID_VERSION = "uuid_version"
    TIMEZONE = "timezone"
    PRECISION = "precision"
    UNSUPPORTED = "unsupported"
    LENGTH = "length"
    ENCODING = "encoding"
    CONTROL_CHARACTER = "control_character"
    NORMALIZATION = "normalization"
    CHARACTER = "character"
    JOINER = "joiner"
    LEADING_MARK = "leading_mark"
    SPACING = "spacing"


class InvalidCertificateRecord(Exception):
    """A canonical certificate record that breaks ADR 0004. Internal: never shown to a client as is."""

    def __init__(self, field: str, rule: RecordRule) -> None:
        # The message carries the field and the rule only: the value may be a name or a score (ADR 0004).
        super().__init__(f"certificate record field {field!r} breaks rule {rule.value!r}")
        self.field = field
        self.rule = rule
