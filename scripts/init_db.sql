-- One-time PostgreSQL bootstrap executed only when the data volume is created.
-- Alembic remains the sole owner of application tables, constraints, and indexes.

CREATE EXTENSION IF NOT EXISTS "pg_trgm";
CREATE EXTENSION IF NOT EXISTS "unaccent";

-- Server memory/WAL tuning is intentionally not applied here. Settings such as
-- shared_buffers and work_mem must be chosen for the deployment's RAM, CPU, and
-- workload, then supplied through a managed PostgreSQL configuration.

SELECT 'Database extensions initialised successfully' AS status;
