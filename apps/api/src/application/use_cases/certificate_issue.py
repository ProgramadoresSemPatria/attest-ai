"""Issue the logged-in candidate's certificate for one of their assessments (BR-008, ADR 0004).

The authorization boundary in front of `CertificateIssuance`, in this order:

1. Ownership: the assessment is read scoped to the account. Unknown and another account's answer the same
   not found, before anything about a certificate is looked up (BR-008).
2. The issuing core returns the assessment's stored certificate when there is one (the same hash every time),
   whatever the assessment's facts are now: an issued certificate never changes.
3. Only when none is stored: eligibility (finished as passed, interview ended, report stored) and the
   account's stored name. The record is filled only from those stored facts, never from the request
   (BR-004): the request carries the assessment id and nothing else.

Two concurrent requests produce one certificate: the core stores at most one per assessment and returns the
winner to the other. Any operational failure propagates and nothing is issued (fail closed).
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from src.application.ports.certificate_issue import AssessmentReader, CandidateNameReader
from src.application.services.certificate_issuance import (
    CertificateExisting,
    CertificateIssuance,
    CertificateIssued,
    CertificateNotIssuable,
    CertificateRecordRefused,
    IssuanceFacts,
    StoredCertificateUnusable,
)
from src.domain.entities.certificate import StoredCertificate
from src.domain.exceptions.certificate import InvalidCertificateRecord, RecordRule
from src.domain.policies.certificate_eligibility import (
    Eligible,
    NotEligible,
    NotEligibleReason,
    certificate_eligibility,
)
from src.domain.policies.certificate_record import check_candidate_name

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CertificateGranted:
    """The assessment's certificate. `created` is True only for the call that stored it."""

    certificate: StoredCertificate
    created: bool


@dataclass(frozen=True, slots=True)
class AssessmentNotFound:
    """Unknown, or another account's assessment: the caller cannot tell which (BR-008)."""


@dataclass(frozen=True, slots=True)
class AssessmentNotEligible:
    reason: NotEligibleReason


@dataclass(frozen=True, slots=True)
class CandidateNameMissing:
    """The account has no stored name: nothing to copy into the certificate."""


@dataclass(frozen=True, slots=True)
class CandidateNameNotCertifiable:
    """The stored name breaks a certificate name rule (one saved before the rules applied): the rule only.

    The candidate can fix it by saving their name again; nothing was issued.
    """

    rule: RecordRule


@dataclass(frozen=True, slots=True)
class CertificateIssueFailed:
    """The facts broke a record rule, or the stored certificate is unusable: nothing usable was issued.

    The field and the rule only, never a value; the issuing core already logged an unusable stored one.
    """

    field: str
    rule: str


type CertificateIssueResult = (
    CertificateGranted
    | AssessmentNotFound
    | AssessmentNotEligible
    | CandidateNameMissing
    | CandidateNameNotCertifiable
    | CertificateIssueFailed
)


class IssueCertificate:
    def __init__(
        self, assessments: AssessmentReader, names: CandidateNameReader, issuance: CertificateIssuance
    ) -> None:
        self._assessments = assessments
        self._names = names
        self._issuance = issuance

    async def issue(self, account_id: UUID, assessment_id: UUID) -> CertificateIssueResult:
        assessment = await self._assessments.get_owned(assessment_id, account_id)
        # Re-checked here: a reader that ignored the account in its query must still not leak.
        if (
            assessment is None
            or assessment.account_id != account_id
            or assessment.assessment_id != assessment_id
        ):
            return AssessmentNotFound()

        refusal: AssessmentNotEligible | CandidateNameMissing | CandidateNameNotCertifiable | None = None

        async def load_facts() -> IssuanceFacts | None:
            nonlocal refusal
            eligibility = certificate_eligibility(
                assessment.status,
                interview_finished=assessment.interview_finished,
                final_scores=assessment.final_scores,
            )
            if isinstance(eligibility, NotEligible):
                refusal = AssessmentNotEligible(eligibility.reason)
                return None
            if not isinstance(eligibility, Eligible):
                raise TypeError("unexpected eligibility result")
            name = await self._names.get_name(account_id)
            if name is None:
                refusal = CandidateNameMissing()
                return None
            # The same rules the seal applies, checked here so the candidate gets an answer they can act on.
            broken: InvalidCertificateRecord | None = None
            try:
                check_candidate_name(name)
            except InvalidCertificateRecord as error:
                broken = error
            if broken is not None:
                refusal = CandidateNameNotCertifiable(broken.rule)
                return None
            scores = eligibility.scores
            return IssuanceFacts(
                candidate_name=name,
                track=assessment.track,
                technical_score=scores.technical,
                reasoning_score=scores.reasoning,
                independence_score=scores.independence,
            )

        result = await self._issuance.issue(assessment_id, load_facts)
        match result:
            case CertificateIssued(certificate=certificate):
                return CertificateGranted(certificate, created=True)
            case CertificateExisting(certificate=certificate):
                return CertificateGranted(certificate, created=False)
            case CertificateNotIssuable():
                if refusal is None:
                    raise TypeError("not issuable without a recorded refusal")
                return refusal
            case CertificateRecordRefused(field=field_name, rule=rule):
                logger.warning(
                    "certificate issue refused: reason=record_refused field=%s rule=%s",
                    field_name,
                    rule.value,
                )
                return CertificateIssueFailed(field_name, rule.value)
            case StoredCertificateUnusable(field=field_name, rule=rule):
                return CertificateIssueFailed(field_name, rule.value)
        raise TypeError("unexpected issuance result")
