"""Public certificate verification (BR-008, BR-009, ADR 0004). No login: the recruiter has no account.

- valid: 200, `{"status": "valid", "certificate": {...the six BR-009 fields...}}`
- invalid: 200, `{"status": "invalid"}`, with no certificate data
- unknown, or not 64 lowercase hex characters: 404 `NOT_FOUND`, as if it never existed (ADR 0004)

The hash is taken from the path exactly as sent: no normalization and no framework validation, so a malformed
one answers the same 404 as an unknown one, not a 422 that would describe it. Every answer here is
`Cache-Control: no-store`, its 503 and 500 included: a result reflects storage at the time of the read, and
removal (BR-009) must be able to take it back. Nothing here logs: the use case logs at most a 12-character
prefix, and the crash log writes the route template, never the path.
"""

from typing import assert_never

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from src.application.dto.certificate_verification import (
    PublicCertificateSummary,
    VerificationInvalid,
    VerificationNotFound,
    VerificationValid,
)
from src.domain.exceptions.errors import ErrorCode
from src.presentation.api.errors import error_response, mark_no_store
from src.presentation.dependencies.certificate import CertificateVerificationDep
from src.presentation.schemas.certificate import (
    CertificateSummaryResponse,
    CertificateVerificationResponse,
    InvalidCertificateResponse,
    ValidCertificateResponse,
)

_NO_STORE = "no-store"


def _no_store(request: Request, response: Response) -> None:
    # Runs before the route's other dependencies: the 503 they may raise, and the crash 500 of an unhandled
    # error, carry `no-store` as well.
    mark_no_store(request.scope)
    response.headers["Cache-Control"] = _NO_STORE


router = APIRouter(prefix="/certificate", tags=["certificate"], dependencies=[Depends(_no_store)])


@router.get(
    "/{certificate_hash}",
    response_model=CertificateVerificationResponse,
    summary="Verify a certificate by its hash",
    responses={404: {"description": "No certificate with this hash"}},
)
async def verify_certificate(
    certificate_hash: str, verification: CertificateVerificationDep
) -> ValidCertificateResponse | InvalidCertificateResponse | JSONResponse:
    result = await verification.verify(certificate_hash)
    match result:
        case VerificationValid(summary=summary):
            return ValidCertificateResponse(certificate=_summary(summary))
        case VerificationInvalid():
            return InvalidCertificateResponse()
        case VerificationNotFound():
            # A response built here skips the dependency's headers: set again, since a 404 is cacheable by
            # default (RFC 9111) and removal must be able to turn a found hash into this one.
            not_found = error_response(ErrorCode.NOT_FOUND)
            not_found.headers["Cache-Control"] = _NO_STORE
            return not_found
        case _:
            assert_never(result)


def _summary(summary: PublicCertificateSummary) -> CertificateSummaryResponse:
    """The BR-009 fields, copied one by one."""
    return CertificateSummaryResponse(
        candidate_name=summary.candidate_name,
        track=summary.track,
        issued_at=summary.issued_at,
        technical_score=summary.technical_score,
        reasoning_score=summary.reasoning_score,
        independence_score=summary.independence_score,
    )
