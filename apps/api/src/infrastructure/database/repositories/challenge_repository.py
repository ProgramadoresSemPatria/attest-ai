from sqlalchemy.orm import Session

from src.infrastructure.database.models import ChallengeRow


class ChallengeRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, track: str, seed: int, scenario: str, dataset_payload: str) -> ChallengeRow:
        challenge = ChallengeRow(track=track, seed=seed, scenario=scenario, dataset_payload=dataset_payload)
        self.db.add(challenge)
        self.db.commit()
        self.db.refresh(challenge)
        return challenge

    def get_by_id(self, challenge_id: str) -> ChallengeRow | None:
        return self.db.query(ChallengeRow).filter(ChallengeRow.id == challenge_id).first()

