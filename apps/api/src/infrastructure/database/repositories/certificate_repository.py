from sqlalchemy.orm import Session

from src.infrastructure.database.models.certificate import CertificateModel


class CertificateRepository:
    def __init__(self, db: Session):
        self.db = db

    def create(
        self,
        certificate_hash: str,
        attempt_id: str,
        independence_score: float,
        technical_score: float,
        reasoning_score: float,
        track: str,
        report_summary: str,
        competencies_demonstrated: str,
    ) -> CertificateModel:
        certificate = CertificateModel(
            certificate_hash=certificate_hash,
            attempt_id=attempt_id,
            independence_score=independence_score,
            technical_score=technical_score,
            reasoning_score=reasoning_score,
            track=track,
            report_summary=report_summary,
            competencies_demonstrated=competencies_demonstrated,
        )
        self.db.add(certificate)
        self.db.commit()
        self.db.refresh(certificate)
        return certificate

    def get_by_hash(self, certificate_hash: str) -> CertificateModel | None:
        return (
            self.db.query(CertificateModel)
            .filter(CertificateModel.certificate_hash == certificate_hash)
            .first()
        )
