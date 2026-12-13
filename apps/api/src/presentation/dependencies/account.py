from typing import Annotated

from fastapi import Depends, Request

from src.application.use_cases.account_certificates import ListAccountCertificates
from src.application.use_cases.candidate_name import CandidateNames
from src.domain.exceptions.errors import AppError, ErrorCode


def get_candidate_names(request: Request) -> CandidateNames:
    names: CandidateNames | None = request.app.state.candidate_names
    if names is None:  # no database configured: refuse instead of guessing
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return names


CandidateNamesDep = Annotated[CandidateNames, Depends(get_candidate_names)]


def get_account_certificates(request: Request) -> ListAccountCertificates:
    certificates: ListAccountCertificates | None = request.app.state.account_certificates
    if certificates is None:  # no database configured: unavailable, never an empty list
        raise AppError(ErrorCode.SERVICE_UNAVAILABLE)
    return certificates


AccountCertificatesDep = Annotated[ListAccountCertificates, Depends(get_account_certificates)]
