"""Which model tables the migrations do not create yet (ADR 0010). Read by `migrations/env.py` and its test.

Each pending table waits for the change that owns it: autogenerate and `alembic check` ignore it, so the
check stays exact for every other table. The change that migrates one removes it from here in the same
commit. Never add a table only to silence a failing check.
"""

# certificates: migrated with certificate issue (PR #27), together with `accounts.name`.
PENDING_TABLES = frozenset({"certificates"})
