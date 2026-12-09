from sqlalchemy.orm import Session

from src.infrastructure.database.models.attempt import AttemptModel


class AttemptRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        challenge_id: str,
        solution_code: str,
        paste_count: int,
        tab_switches: int,
        time_spent_seconds: float,
        technical_score: float,
    ) -> AttemptModel:
        attempt = AttemptModel(
            challenge_id=challenge_id,
            solution_code=solution_code,
            paste_count=paste_count,
            tab_switches=tab_switches,
            time_spent_seconds=time_spent_seconds,
            technical_score=technical_score,
        )
        self.db.add(attempt)
        self.db.commit()
        self.db.refresh(attempt)
        return attempt

    def get_by_id(self, attempt_id: str) -> AttemptModel | None:
        return self.db.query(AttemptModel).filter(AttemptModel.id == attempt_id).first()
