from typing import Annotated

from fastapi import Depends, Request

from src.application.use_cases.certificate_verification import CertificateVerification
from src.domain.exceptions.errors import AppError, ErrorCode


def get_certificate_verification(request: Request) -> CertificateVerification:
    verification: CertificateVerification | None = request.app.state.certificate_verification
    if verification is None:  # no database configured: refuse instead of guessing
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return verification


CertificateVerificationDep = Annotated[CertificateVerification, Depends(get_certificate_verification)]
