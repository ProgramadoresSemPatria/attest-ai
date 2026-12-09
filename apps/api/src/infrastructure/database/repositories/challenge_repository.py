from sqlalchemy.orm import Session

from src.infrastructure.database.models.challenge import ChallengeModel


class ChallengeRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(self, track: str, seed: int, scenario: str, dataset_payload: str) -> ChallengeModel:
        challenge = ChallengeModel(track=track, seed=seed, scenario=scenario, dataset_payload=dataset_payload)
        self.db.add(challenge)
        self.db.commit()
        self.db.refresh(challenge)
        return challenge

    def get_by_id(self, challenge_id: str) -> ChallengeModel | None:
        return self.db.query(ChallengeModel).filter(ChallengeModel.id == challenge_id).first()
