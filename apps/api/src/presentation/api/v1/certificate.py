"""Certificates (ADR 0004): the candidate's own issue (BR-008), and public verification (BR-009).

`POST /certificate/generate` needs a login: it issues the logged-in account's certificate for one of its
assessments, or returns the one already issued (201 when this call stored it, 200 after, the same hash).
Another account's assessment and an unknown one answer the same 404. Each other refusal is a 409: not
eligible yet `CERTIFICATE_NOT_ELIGIBLE` with the reason, no stored name `CANDIDATE_NAME_REQUIRED`, a stored
name breaking a certificate name rule `CANDIDATE_NAME_NOT_CERTIFIABLE` with the rule (never the name). With
no assessment store wired it answers 503, never a certificate built from guesses.

`GET /certificate/{hash}` is public: no login, the recruiter has no account.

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

from fastapi import APIRouter, Depends, Request, Response, status
from fastapi.responses import JSONResponse

from src.application.dto.certificate_verification import (
    PublicCertificateSummary,
    VerificationInvalid,
    VerificationNotFound,
    VerificationValid,
)
from src.application.use_cases.certificate_issue import (
    AssessmentNotEligible,
    AssessmentNotFound,
    CandidateNameMissing,
    CandidateNameNotCertifiable,
    CertificateGranted,
    CertificateIssueFailed,
)
from src.domain.entities.certificate import StoredCertificate
from src.domain.exceptions.errors import ErrorCode
from src.presentation.api.errors import error_response, mark_no_store
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.dependencies.certificate import CertificateVerificationDep, IssueCertificateDep
from src.presentation.schemas.certificate import (
    CertificateIssueRequest,
    CertificateSummaryResponse,
    CertificateVerificationResponse,
    InvalidCertificateResponse,
    IssuedCertificateResponse,
    ValidCertificateResponse,
)

_NO_STORE = "no-store"


def _no_store(request: Request, response: Response) -> None:
    # Runs before the route's other dependencies: the 503 they may raise, and the crash 500 of an unhandled
    # error, carry `no-store` as well.
    mark_no_store(request.scope)
    response.headers["Cache-Control"] = _NO_STORE


router = APIRouter(prefix="/certificate", tags=["certificate"], dependencies=[Depends(_no_store)])


@router.post(
    "/generate",
    response_model=IssuedCertificateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Issue the logged-in candidate's certificate for one of their assessments",
    responses={
        200: {"description": "Already issued: the same certificate", "model": IssuedCertificateResponse},
        404: {"description": "No such assessment for this account"},
        409: {"description": "Not eligible yet, or no name on the account"},
    },
)
async def issue_certificate(
    payload: CertificateIssueRequest,
    account: CurrentAccountDep,
    issue: IssueCertificateDep,
    response: Response,
) -> IssuedCertificateResponse | JSONResponse:
    result = await issue.issue(account.id, payload.assessment_id)
    match result:
        case CertificateGranted(certificate=certificate, created=created):
            if not created:
                response.status_code = status.HTTP_200_OK
            return _issued(certificate)
        case AssessmentNotFound():
            return _error(ErrorCode.NOT_FOUND)
        case AssessmentNotEligible(reason=reason):
            return _error(ErrorCode.CERTIFICATE_NOT_ELIGIBLE, reason=reason.value)
        case CandidateNameMissing():
            return _error(ErrorCode.CANDIDATE_NAME_REQUIRED)
        case CandidateNameNotCertifiable(rule=rule):
            return _error(ErrorCode.CANDIDATE_NAME_NOT_CERTIFIABLE, rule=rule.value)
        case CertificateIssueFailed():
            # Logged with the field and rule only; the answer says nothing about the record.
            return _error(ErrorCode.INTERNAL_ERROR)
        case _:
            assert_never(result)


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


def _error(code: ErrorCode, **extra: object) -> JSONResponse:
    """A response built here skips the dependency's headers: `no-store` is set again."""
    answer = error_response(code, **extra)
    answer.headers["Cache-Control"] = _NO_STORE
    return answer


def _issued(certificate: StoredCertificate) -> IssuedCertificateResponse:
    """The hash and the BR-009 fields, copied one by one from the stored record: no salt, no assessment id."""
    record = certificate.record
    return IssuedCertificateResponse(
        certificate_hash=certificate.certificate_hash,
        certificate=CertificateSummaryResponse(
            candidate_name=record.candidate_name,
            track=record.track,
            issued_at=record.issued_at,
            technical_score=record.technical_score,
            reasoning_score=record.reasoning_score,
            independence_score=record.independence_score,
        ),
    )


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
