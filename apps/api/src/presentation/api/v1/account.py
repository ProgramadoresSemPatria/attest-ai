"""The logged-in candidate's own data: their name and their certificates (BR-008, BR-009, ADR 0004).

`GET /account/name` and `PUT /account/name` need a login and only ever touch the caller's account: there is
no account id in the path or body. A refused name answers 422 `INVALID_CANDIDATE_NAME` with the rule it
breaks, never the name. Every answer is `no-store`: the name is private until it is on a certificate.
Nothing here logs.

`GET /account/certificates` lists the caller's own certificates, newest first, a bounded page at a time
(`limit` 1 to 50, default 20; `cursor`, the previous page's `nextCursor`). Each is `valid` only when its
stored record recomputes to its hash, with the hash, assessment, track and issue time; otherwise `invalid`
with the hash and assessment only. An empty list means none issued; no database answers 503, a storage failure
500: never an empty list. A cursor that is malformed or not from this account answers 422 `VALIDATION_ERROR`
with `fields: ["cursor"]`, the same for both.
"""

from typing import Annotated, assert_never

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse

from src.application.use_cases.account_certificates import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    CertificateList,
    CursorRefused,
    ListedCertificate,
    ListedInvalid,
    ListedValid,
)
from src.application.use_cases.candidate_name import AccountMissing, NameRefused, NameSaved
from src.domain.exceptions.errors import ErrorCode
from src.presentation.api.errors import error_response, mark_no_store
from src.presentation.dependencies.account import AccountCertificatesDep, CandidateNamesDep
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.schemas.account import (
    AccountCertificate,
    AccountCertificatesResponse,
    CandidateNameRequest,
    CandidateNameResponse,
    InvalidAccountCertificate,
    ValidAccountCertificate,
)

_NO_STORE = "no-store"


def _no_store(request: Request, response: Response) -> None:
    mark_no_store(request.scope)
    response.headers["Cache-Control"] = _NO_STORE


router = APIRouter(prefix="/account", tags=["account"], dependencies=[Depends(_no_store)])


@router.get("/name", response_model=CandidateNameResponse, summary="The logged-in candidate's name")
async def get_name(account: CurrentAccountDep, names: CandidateNamesDep) -> CandidateNameResponse:
    return CandidateNameResponse(name=await names.get(account.id))


@router.put(
    "/name",
    response_model=CandidateNameResponse,
    summary="Save the name the logged-in candidate's future certificates will show",
    responses={422: {"description": "The name breaks a certificate name rule"}},
)
async def save_name(
    payload: CandidateNameRequest, account: CurrentAccountDep, names: CandidateNamesDep
) -> CandidateNameResponse | JSONResponse:
    result = await names.save(account.id, payload.name)
    match result:
        case NameSaved(name=name):
            return CandidateNameResponse(name=name)
        case NameRefused(rule=rule):
            return _error(ErrorCode.INVALID_CANDIDATE_NAME, rule=rule.value)
        case AccountMissing():
            return _error(ErrorCode.UNAUTHENTICATED)
        case _:
            assert_never(result)


@router.get(
    "/certificates",
    response_model=AccountCertificatesResponse,
    summary="The logged-in candidate's own certificates, newest first",
    responses={422: {"description": "A limit out of range, or a cursor not from this list"}},
)
async def list_certificates(
    account: CurrentAccountDep,
    certificates: AccountCertificatesDep,
    limit: Annotated[int, Query(ge=1, le=MAX_PAGE_SIZE)] = DEFAULT_PAGE_SIZE,
    cursor: Annotated[str | None, Query(max_length=256)] = None,
) -> AccountCertificatesResponse | JSONResponse:
    result = await certificates.list_page(account.id, cursor, limit)
    match result:
        case CertificateList(certificates=listed, next_cursor=next_cursor):
            return AccountCertificatesResponse(
                items=[_listed(entry) for entry in listed], next_cursor=next_cursor
            )
        case CursorRefused():
            return _error(ErrorCode.VALIDATION_ERROR, fields=["cursor"])
        case _:
            assert_never(result)


def _listed(entry: ListedCertificate) -> AccountCertificate:
    """Field by field: nothing of the record beyond these reaches the answer."""
    match entry:
        case ListedValid():
            return ValidAccountCertificate(
                certificate_hash=entry.certificate_hash,
                assessment_id=entry.assessment_id,
                track=entry.track,
                issued_at=entry.issued_at,
            )
        case ListedInvalid():
            return InvalidAccountCertificate(
                certificate_hash=entry.certificate_hash, assessment_id=entry.assessment_id
            )
        case _:
            assert_never(entry)


def _error(code: ErrorCode, **extra: object) -> JSONResponse:
    answer = error_response(code, **extra)
    answer.headers["Cache-Control"] = _NO_STORE
    return answer
