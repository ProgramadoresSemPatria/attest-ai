"""Usage limits of BR-010 (initial PoC values), in seconds."""

from src.domain.policies.auth_limits import HOUR

ASSESSMENT_WINDOW = HOUR
ASSESSMENTS_PER_IP_PER_HOUR = 20
# BR-010 also caps executions at 30 per assessment; that limit comes with the isolated executor (ADR 0002),
# counted by assessment id, since no route runs candidate code until then.
