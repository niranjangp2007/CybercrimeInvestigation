-- 002_seed_roles_and_privileges.sql
-- Seed fixed roles and grant least-privilege permissions to runtime role ci_app.

INSERT INTO roles (name, description)
VALUES
    ('ADMINISTRATOR', 'System administrator managing IO accounts and viewing audit records'),
    ('INVESTIGATING_OFFICER', 'Investigating officer managing authorised cybercrime cases')
ON CONFLICT (name) DO NOTHING;

REVOKE ALL ON ALL TABLES IN SCHEMA public FROM PUBLIC;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public FROM PUBLIC;

GRANT USAGE ON SCHEMA public TO ci_app;

-- Read-only reference & migration metadata
GRANT SELECT ON TABLE schema_migrations TO ci_app;
GRANT SELECT ON TABLE roles TO ci_app;

-- Account and role assignment tables (no DELETE granted)
GRANT SELECT, INSERT, UPDATE ON TABLE app_users TO ci_app;
GRANT SELECT, INSERT ON TABLE user_roles TO ci_app;

-- Case management tables (no DELETE granted)
GRANT SELECT, INSERT, UPDATE ON TABLE cases TO ci_app;
GRANT SELECT, INSERT, UPDATE ON TABLE case_users TO ci_app;

-- Append-only status history & audit log tables
GRANT SELECT, INSERT ON TABLE case_status_history TO ci_app;
REVOKE UPDATE, DELETE, TRUNCATE ON TABLE case_status_history FROM ci_app;

GRANT SELECT, INSERT ON TABLE audit_logs TO ci_app;
REVOKE UPDATE, DELETE, TRUNCATE ON TABLE audit_logs FROM ci_app;
