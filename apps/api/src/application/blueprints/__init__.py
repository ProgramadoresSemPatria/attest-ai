"""The team's Blueprints and the scenario each track's parts share (BR-002, ADR 0001).

A track with no Blueprint for one of its parts is refused when no AI can write its challenge.
"""

from src.application.blueprints import data_engineer
from src.application.dto.blueprint import BlueprintCatalog
from src.domain.value_objects.track import Track

CATALOG = BlueprintCatalog(
    blueprints=data_engineer.BLUEPRINTS,
    scenarios={Track.DATA_ENGINEER: data_engineer.scenario},
)
