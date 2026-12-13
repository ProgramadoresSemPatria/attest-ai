from fastapi import APIRouter

from src.presentation.api.v1 import account, assessment, auth, certificate, challenge, interview

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(account.router)
router.include_router(certificate.router)
router.include_router(challenge.router)
router.include_router(interview.router)
router.include_router(assessment.router)
