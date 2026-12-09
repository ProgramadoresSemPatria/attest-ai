from fastapi import APIRouter

from src.presentation.api.v1 import auth, challenge, submit

router = APIRouter(prefix="/api/v1")
router.include_router(auth.router)
router.include_router(challenge.router)
router.include_router(submit.router)
