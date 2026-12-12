"""The schema for the certificate suites, which store certificates of assessments they never store.

Their assessments are fakes (`AssessmentReader` stand-ins) or fixed ADR 0004 vectors, so the foreign key from
`certificates` to `assessments` is dropped on PostgreSQL (SQLite does not enforce it without the pragma,
which these suites do not set). The link itself is tested where assessments are stored:
`test_migrations.py` (the migrated schema), `test_certificate_issue_migrated.py` and the
assessment-to-certificate tests in `test_assessment_progress.py`.
"""

from sqlalchemy import Connection, text

from src.infrastructure.database.models import Base


def create_certificate_tables(connection: Connection) -> None:
    Base.metadata.create_all(connection)
    if connection.dialect.name == "postgresql":
        connection.execute(text("ALTER TABLE certificates DROP CONSTRAINT fk_certificates_assessment_id"))
