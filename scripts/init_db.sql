-- ════════════════════════════════════════════════════════════════════
-- init_db.sql  ·  Runs automatically on first postgres container start
-- ════════════════════════════════════════════════════════════════════
-- This script handles one-time database bootstrapping:
--   • Enable required PostgreSQL extensions
--   • Create optimised indexes not handled by Alembic
--   • Set performance-tuned configuration
-- NOTE: Tables are created by Alembic migrations, not here.

-- ── Extensions ────────────────────────────────────────────────────────────────
CREATE EXTENSION IF NOT EXISTS "uuid-ossp";       -- UUID generation functions
CREATE EXTENSION IF NOT EXISTS "pg_trgm";          -- trigram similarity for fuzzy search
CREATE EXTENSION IF NOT EXISTS "unaccent";         -- accent-insensitive search
CREATE EXTENSION IF NOT EXISTS "btree_gin";        -- GIN indexes for composite queries
CREATE EXTENSION IF NOT EXISTS "pg_stat_statements"; -- query performance tracking

-- ── Trigram indexes (created after Alembic runs) ──────────────────────────────
-- These support ILIKE / fuzzy text search on product names without Elasticsearch.
-- CREATE INDEX CONCURRENTLY IF NOT EXISTS trgm_products_name
--   ON products USING GIN (name gin_trgm_ops);

-- CREATE INDEX CONCURRENTLY IF NOT EXISTS trgm_products_description
--   ON products USING GIN (description gin_trgm_ops);

-- ── Database-level settings ───────────────────────────────────────────────────
-- Optimised for OLTP workloads (adjust based on server RAM)
ALTER SYSTEM SET shared_buffers = '256MB';
ALTER SYSTEM SET work_mem = '16MB';
ALTER SYSTEM SET maintenance_work_mem = '128MB';
ALTER SYSTEM SET effective_cache_size = '1GB';
ALTER SYSTEM SET random_page_cost = '1.1';        -- SSD storage assumed
ALTER SYSTEM SET checkpoint_completion_target = '0.9';
ALTER SYSTEM SET wal_buffers = '16MB';
ALTER SYSTEM SET default_statistics_target = '100';
ALTER SYSTEM SET log_min_duration_statement = '1000'; -- log queries > 1s

-- ── Read replica user (for future read-scaling) ───────────────────────────────
-- DO $$
-- BEGIN
--   IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'replication_user') THEN
--     CREATE USER replication_user WITH REPLICATION ENCRYPTED PASSWORD 'change_me';
--   END IF;
-- END
-- $$;

-- ── Application user permissions ─────────────────────────────────────────────
-- Uncomment and adapt if using a dedicated app user (recommended for production)
-- GRANT CONNECT ON DATABASE ecommerce TO app_user;
-- GRANT USAGE ON SCHEMA public TO app_user;
-- GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;
-- GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;
-- ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;

SELECT version();
SELECT 'Database initialised successfully' AS status;
