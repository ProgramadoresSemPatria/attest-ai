"""The logged-in candidate's own name, as their certificates will show it (BR-009, ADR 0004).

`GET /account/name` and `PUT /account/name` need a login and only ever touch the caller's account: there is
no account id in the path or body. A refused name answers 422 `INVALID_CANDIDATE_NAME` with the rule it
breaks, never the name. Every answer is `no-store`: the name is private until it is on a certificate.
Nothing here logs.
"""

from typing import assert_never

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse

from src.application.use_cases.candidate_name import AccountMissing, NameRefused, NameSaved
from src.domain.exceptions.errors import ErrorCode
from src.presentation.api.errors import error_response, mark_no_store
from src.presentation.dependencies.account import CandidateNamesDep
from src.presentation.dependencies.auth import CurrentAccountDep
from src.presentation.schemas.account import CandidateNameRequest, CandidateNameResponse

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


def _error(code: ErrorCode, **extra: object) -> JSONResponse:
    answer = error_response(code, **extra)
    answer.headers["Cache-Control"] = _NO_STORE
    return answer
