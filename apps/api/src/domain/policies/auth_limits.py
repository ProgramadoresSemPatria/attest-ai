"""Time windows and attempt limits of BR-011, BR-012, BR-013 and BR-016, in seconds."""

HOUR = 60 * 60

# The access token is checked without Redis, so it is what outlives a Redis outage.
ACCESS_TOKEN_TTL = HOUR
REFRESH_TOKEN_TTL = 7 * 24 * HOUR

VERIFY_CODE_TTL = 15 * 60
RESET_CODE_TTL = 10 * 60
CODE_MAX_ATTEMPTS = 5

LOGIN_MAX_FAILURES = 5
LOGIN_WINDOW = 15 * 60

SIGN_UPS_PER_IP_PER_HOUR = 10
RESENDS_PER_EMAIL_PER_HOUR = 5
RESET_REQUESTS_PER_EMAIL_PER_HOUR = 5

# A provider login must come back from the provider within this window (BR-016).
OAUTH_ATTEMPT_TTL = 10 * 60
