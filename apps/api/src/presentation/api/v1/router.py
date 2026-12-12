from fastapi import APIRouter

from src.presentation.api.v1 import account, auth, certificate, challenge

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(account.router)
router.include_router(certificate.router)
router.include_router(challenge.router)
# submit.router stays off: it runs candidate SQL in the API process. It is mounted again with the isolated
# executor (BR-003, ADR 0002) and the 30 executions per assessment of BR-010.
