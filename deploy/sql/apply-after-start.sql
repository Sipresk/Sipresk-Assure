-- Apply after the API has created the tables (psql -f apply-after-start.sql).
-- The API must then connect as aigov_app and set app.tenant_id on each request (see docs/trl6-readiness.md).
GRANT USAGE ON SCHEMA public TO aigov_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO aigov_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO aigov_app;
REVOKE UPDATE, DELETE, TRUNCATE ON audit_log FROM aigov_app;

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['systems','evidence','findings','tickets','alerts','audit_log','impact_runs'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS tenant_isolation ON %I', t);
    EXECUTE format('CREATE POLICY tenant_isolation ON %I USING (tenant_id = current_setting(''app.tenant_id'')::int)', t);
  END LOOP;
END $$;
