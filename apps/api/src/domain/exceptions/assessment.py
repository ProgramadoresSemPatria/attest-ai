from datetime import datetime
from uuid import UUID

from src.domain.value_objects.track import Track


class TrackUnavailable(Exception):
    def __init__(self, track: Track) -> None:
        super().__init__(f"Track not available: {track}")
        self.track = track


class AssessmentInProgress(Exception):
    def __init__(self, assessment_id: UUID) -> None:
        super().__init__("An assessment is already in progress")
        self.assessment_id = assessment_id


class WaitingPeriod(Exception):
    def __init__(self, opens_at: datetime) -> None:
        super().__init__("The waiting period on this track has not ended")
        self.opens_at = opens_at
