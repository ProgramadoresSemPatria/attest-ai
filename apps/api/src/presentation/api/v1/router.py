from fastapi import APIRouter

from src.presentation.api.v1 import auth, certificate, challenge

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(certificate.router)
router.include_router(challenge.router)
# POST /challenge/submit comes back with the isolated executor (BR-003, ADR 0002) and the 30 executions per
# assessment of BR-010; its first question comes from AssessmentEvaluation (BR-006), never a score (BR-007).
