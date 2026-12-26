-- 001_initial_schema.sql
-- Phase 1 PostgreSQL 18 schema for Cybercrime Investigation System.
-- Executed by ci_migrator only.

CREATE TABLE IF NOT EXISTS schema_migrations (
    version VARCHAR(64) PRIMARY KEY,
    checksum VARCHAR(64) NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE roles (
    id UUID PRIMARY KEY DEFAULT uuidv7(),
    name VARCHAR(50) NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE app_users (
    id UUID PRIMARY KEY DEFAULT uuidv7(),
    username VARCHAR(100) NOT NULL CHECK (char_length(trim(username)) >= 3),
    password_hash TEXT NOT NULL,
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    failed_login_attempts INTEGER NOT NULL DEFAULT 0 CHECK (failed_login_attempts >= 0),
    locked_until TIMESTAMPTZ NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX uq_app_users_username_lower
    ON app_users (LOWER(username));

CREATE TABLE user_roles (
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    role_id UUID NOT NULL REFERENCES roles(id) ON DELETE RESTRICT,
    assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    assigned_by UUID NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    PRIMARY KEY (user_id, role_id),
    CONSTRAINT uq_user_roles_user_id UNIQUE (user_id)
);

CREATE INDEX idx_user_roles_role_id
    ON user_roles (role_id, user_id);

CREATE TABLE cases (
    id UUID PRIMARY KEY DEFAULT uuidv7(),
    crime_number VARCHAR(100) NOT NULL CHECK (char_length(trim(crime_number)) > 0),
    incident_date DATE NOT NULL,
    police_station VARCHAR(150) NOT NULL CHECK (char_length(trim(police_station)) > 0),
    district VARCHAR(150) NOT NULL CHECK (char_length(trim(district)) > 0),
    description TEXT NOT NULL CHECK (char_length(trim(description)) > 0),
    status VARCHAR(32) NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN', 'UNDER_INVESTIGATION', 'CLOSED', 'REOPENED')),
    evidence_folder_path TEXT NOT NULL CHECK (char_length(trim(evidence_folder_path)) > 0),
    evidence_folder_assigned_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    evidence_folder_assigned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    created_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX idx_cases_crime_number
    ON cases (crime_number);

CREATE INDEX idx_cases_station_crime_number
    ON cases (police_station, crime_number);

CREATE INDEX idx_cases_created_by
    ON cases (created_by);

CREATE INDEX idx_cases_status
    ON cases (status);

CREATE INDEX idx_cases_station_district
    ON cases (police_station, district);

CREATE INDEX idx_cases_incident_date
    ON cases (incident_date DESC);

CREATE INDEX idx_cases_created_at
    ON cases (created_at DESC);

CREATE TABLE case_users (
    case_id UUID NOT NULL REFERENCES cases(id) ON DELETE RESTRICT,
    user_id UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    access_level VARCHAR(32) NOT NULL DEFAULT 'OWNER'
        CHECK (access_level IN ('OWNER', 'COLLABORATOR', 'READ_ONLY')),
    granted_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    granted_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    PRIMARY KEY (case_id, user_id)
);

CREATE INDEX idx_case_users_user_id
    ON case_users (user_id, case_id);

CREATE TABLE case_status_history (
    id UUID PRIMARY KEY DEFAULT uuidv7(),
    case_id UUID NOT NULL REFERENCES cases(id) ON DELETE RESTRICT,
    previous_status VARCHAR(32) NULL
        CHECK (
            previous_status IS NULL
            OR previous_status IN ('OPEN', 'UNDER_INVESTIGATION', 'CLOSED', 'REOPENED')
        ),
    new_status VARCHAR(32) NOT NULL
        CHECK (new_status IN ('OPEN', 'UNDER_INVESTIGATION', 'CLOSED', 'REOPENED')),
    changed_by UUID NOT NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    reason TEXT NULL
);

CREATE INDEX idx_case_status_history_case_id
    ON case_status_history (case_id, changed_at DESC);

CREATE TABLE audit_logs (
    id UUID PRIMARY KEY DEFAULT uuidv7(),
    actor_id UUID NULL REFERENCES app_users(id) ON DELETE RESTRICT,
    action VARCHAR(100) NOT NULL,
    occurred_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    computer_name VARCHAR(255) NOT NULL,
    entity_type VARCHAR(64) NOT NULL,
    entity_id VARCHAR(128) NULL,
    result VARCHAR(32) NOT NULL CHECK (result IN ('SUCCESS', 'FAILURE', 'DENIED')),
    details JSONB NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX idx_audit_logs_occurred_at
    ON audit_logs (occurred_at DESC);

CREATE INDEX idx_audit_logs_actor_id
    ON audit_logs (actor_id);

CREATE INDEX idx_audit_logs_action
    ON audit_logs (action);

CREATE INDEX idx_audit_logs_entity
    ON audit_logs (entity_type, entity_id);

CREATE OR REPLACE FUNCTION set_updated_at()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$;

CREATE TRIGGER trg_app_users_updated_at
    BEFORE UPDATE ON app_users
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();

CREATE TRIGGER trg_cases_updated_at
    BEFORE UPDATE ON cases
    FOR EACH ROW
    EXECUTE FUNCTION set_updated_at();
