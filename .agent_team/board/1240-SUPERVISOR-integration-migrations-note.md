# Supervisor note to integration/core (and anomaly, requests)

Wave 3 adds columns with no Alembic migration (only `services/migrations/versions/23d40a201f97_initial_schema.py` exists):
- `anomaly` match table: `handle` (String 64, unique) for SEC-005
- `requests_connect_requests`: `decline_note` (String 300), `decline_note_shared` (Boolean)
Tests pass because SQLite uses create_all; a real Postgres built from the migration would miss these.

1. (suggested) Module owners do NOT touch `services/migrations/` (outside your paths); list the new columns in your final reply.
2. Integration regenerates or adds one migration after all wave 3 commits land (`alembic revision --autogenerate`), no deploy.
3. If no time before 12:50: leave as is; the supervisor reports it up the chain as a known gap.

Default: 1 + 3.
