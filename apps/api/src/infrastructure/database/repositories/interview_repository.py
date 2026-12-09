from sqlalchemy.orm import Session

from src.infrastructure.database.models.interview import InterviewModel


class InterviewRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        attempt_id: str,
        round_number: int,
        question: str,
        candidate_answer: str | None = None,
        ai_feedback: str | None = None,
    ) -> InterviewModel:
        interview = InterviewModel(
            attempt_id=attempt_id,
            round_number=round_number,
            question=question,
            candidate_answer=candidate_answer,
            ai_feedback=ai_feedback,
        )
        self.db.add(interview)
        self.db.commit()
        self.db.refresh(interview)
        return interview

    def get_by_attempt_and_round(self, attempt_id: str, round_number: int) -> InterviewModel | None:
        return (
            self.db.query(InterviewModel)
            .filter(InterviewModel.attempt_id == attempt_id, InterviewModel.round_number == round_number)
            .first()
        )
