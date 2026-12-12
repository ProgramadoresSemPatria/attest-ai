from typing import Annotated

from fastapi import Depends, Request

from src.application.use_cases.certificate_issue import IssueCertificate
from src.application.use_cases.certificate_verification import CertificateVerification
from src.domain.exceptions.errors import AppError, ErrorCode


def get_certificate_verification(request: Request) -> CertificateVerification:
    verification: CertificateVerification | None = request.app.state.certificate_verification
    if verification is None:  # no database configured: refuse instead of guessing
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return verification


CertificateVerificationDep = Annotated[CertificateVerification, Depends(get_certificate_verification)]


def get_certificate_issue(request: Request) -> IssueCertificate:
    issue: IssueCertificate | None = request.app.state.certificate_issue
    if issue is None:  # no assessment store or account name yet: refuse instead of issuing from guesses
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return issue


IssueCertificateDep = Annotated[IssueCertificate, Depends(get_certificate_issue)]
