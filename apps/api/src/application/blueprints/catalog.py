"""The team's Blueprints and the scenario each track's parts share (BR-002, ADR 0001).

A track with no Blueprint for one of its parts is refused when no AI can write its challenge.
"""

from src.application.blueprints.ai_engineer.cited_answers import CITED_ANSWERS
from src.application.blueprints.ai_engineer.common import scenario as ai_engineer_scenario
from src.application.blueprints.ai_engineer.validated_extraction import VALIDATED_EXTRACTION
from src.application.blueprints.data_engineer.common import scenario as data_engineer_scenario
from src.application.blueprints.data_engineer.current_customers import CURRENT_CUSTOMERS
from src.application.blueprints.data_engineer.monthly_revenue import MONTHLY_REVENUE
from src.application.blueprints.full_stack_engineer.common import scenario as full_stack_scenario
from src.application.blueprints.full_stack_engineer.idempotent_save import IDEMPOTENT_SAVE
from src.application.blueprints.full_stack_engineer.owned_page import OWNED_PAGE
from src.application.blueprints.full_stack_engineer.validated_order import VALIDATED_ORDER
from src.application.dto.blueprint import BlueprintCatalog
from src.domain.value_objects.track import Track

CATALOG = BlueprintCatalog(
    blueprints=(
        CURRENT_CUSTOMERS,
        MONTHLY_REVENUE,
        VALIDATED_EXTRACTION,
        CITED_ANSWERS,
        VALIDATED_ORDER,
        OWNED_PAGE,
        IDEMPOTENT_SAVE,
    ),
    scenarios={
        Track.DATA_ENGINEER: data_engineer_scenario,
        Track.AI_ENGINEER: ai_engineer_scenario,
        Track.FULL_STACK_ENGINEER: full_stack_scenario,
    },
)
