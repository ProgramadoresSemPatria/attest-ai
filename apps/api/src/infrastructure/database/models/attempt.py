import uuid
from datetime import datetime

from sqlalchemy import TIMESTAMP, Double, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from src.infrastructure.database.engine import Base


class AttemptModel(Base):
    __tablename__ = "attempts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    challenge_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("challenges.id", ondelete="CASCADE"), nullable=False
    )
    solution_code: Mapped[str] = mapped_column(Text, nullable=False)
    paste_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tab_switches: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    time_spent_seconds: Mapped[float] = mapped_column(Double, default=0.0, nullable=False)
    technical_score: Mapped[float] = mapped_column(Double, default=0.0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(TIMESTAMP, default=datetime.utcnow, nullable=False)

    challenge = relationship("ChallengeModel", back_populates="attempts")
    interviews = relationship("InterviewModel", back_populates="attempt", cascade="all, delete-orphan")
    certificates = relationship("CertificateModel", back_populates="attempt", cascade="all, delete-orphan")
