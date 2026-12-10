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
    PATTERN = "pattern"
    MISMATCH = "mismatch"


class InvalidCertificateRecord(Exception):
    """A canonical certificate record that breaks ADR 0004. Internal: never shown to a client as is."""

    def __init__(self, field: str, rule: RecordRule) -> None:
        # The message carries the field and the rule only: the value may be a name or a score (ADR 0004).
        super().__init__(f"certificate record field {field!r} breaks rule {rule.value!r}")
        self.field = field
        self.rule = rule


class CertificateHashConflict(Exception):
    """A certificate hash already stored for another assessment's certificate.

    With 32 random salt bytes per seal this is a programming error, such as a seal reused for a second
    assessment, not chance. Internal: the message carries no identifier, and it is raised with no chained
    database error, whose text quotes the stored hash.
    """

    def __init__(self) -> None:
        super().__init__("certificate hash already stored for another assessment")


class CertificateStorageError(Exception):
    """Certificate storage refused or lost a write for a reason that is not one of the repository's results.

    Internal, and fail closed: nothing was stored, and no certificate may be issued from this call. Raised
    with no chained database error, whose text can quote stored values (a name, a salt, a hash); it carries
    only a fixed reason and, when the driver reports them, the SQLSTATE and the constraint name.
    """

    def __init__(self, reason: str, *, sqlstate: str | None = None, constraint: str | None = None) -> None:
        super().__init__(
            f"certificate storage failed: reason={reason} sqlstate={sqlstate} constraint={constraint}"
        )
        self.reason = reason
        self.sqlstate = sqlstate
        self.constraint = constraint
