from sqlalchemy.orm import Session

from src.infrastructure.database.models import AttemptRow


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
    ) -> AttemptRow:
        attempt = AttemptRow(
            challenge_id=challenge_id,
            solution_code=solution_code,
            paste_count=paste_count,
            tab_switches=tab_switches,
            time_spent_seconds=int(time_spent_seconds),
            technical_score=int(technical_score),
        )
        self.db.add(attempt)
        self.db.commit()
        self.db.refresh(attempt)
        return attempt

    def get_by_id(self, attempt_id: str) -> AttemptRow | None:
        return self.db.query(AttemptRow).filter(AttemptRow.id == attempt_id).first()

