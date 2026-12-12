from fastapi import APIRouter

from src.presentation.api.v1 import assessment, auth, certificate, challenge

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(certificate.router)
router.include_router(challenge.router)
router.include_router(assessment.router)
# No submit route yet: it needs the stored challenge, the owner of the assessment and the 30 executions per
# assessment of BR-010. The isolated executor it will use is ready (BR-003, ADR 0002).
