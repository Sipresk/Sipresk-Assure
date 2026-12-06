-- Runs once when the PostgreSQL volume is created (docker-entrypoint-initdb.d).
-- 1. The audit log is append-only: the application role may insert and read, never update or delete.
-- 2. Row-level security keeps tenants apart even if an application query forgets a filter.
-- Tables are created by the API on first start; these statements are re-applied by
-- deploy/sql/apply-after-start.sql once the tables exist.
CREATE ROLE aigov_app LOGIN PASSWORD 'change-me-app';
GRANT CONNECT ON DATABASE aigov TO aigov_app;
