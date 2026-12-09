from datetime import datetime

from sqlalchemy import TIMESTAMP, Double, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.infrastructure.database.engine import Base


class CertificateModel(Base):
    __tablename__ = "certificates"

    certificate_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    attempt_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("attempts.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    independence_score: Mapped[float] = mapped_column(Double, nullable=False)
    technical_score: Mapped[float] = mapped_column(Double, nullable=False)
    reasoning_score: Mapped[float] = mapped_column(Double, nullable=False)
    track: Mapped[str] = mapped_column(String(50), nullable=False)
    report_summary: Mapped[str] = mapped_column(Text, nullable=False)
    competencies_demonstrated: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    attempt = relationship("AttemptModel", back_populates="certificates")
