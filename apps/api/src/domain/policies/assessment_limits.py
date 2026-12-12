"""Usage limits of BR-010 (initial PoC values), in seconds."""

from src.domain.policies.auth_limits import HOUR

ASSESSMENT_WINDOW = HOUR
ASSESSMENTS_PER_IP_PER_HOUR = 20
# BR-010: executions per assessment, counted by assessment id; a stopped run counts too (ADR 0002). Kept
# for the assessment's whole life: the window only bounds how long the count stays in Redis.
EXECUTIONS_PER_ASSESSMENT = 30
EXECUTION_COUNT_WINDOW = 30 * 24 * HOUR
