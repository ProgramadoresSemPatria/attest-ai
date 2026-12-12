"""Usage limits of BR-010 (initial PoC values), in seconds."""

from src.domain.policies.auth_limits import HOUR

ASSESSMENT_WINDOW = HOUR
ASSESSMENTS_PER_IP_PER_HOUR = 20
EXECUTION_WINDOW = 2 * HOUR
EXECUTIONS_PER_ASSESSMENT = 30
