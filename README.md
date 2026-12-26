# Cybercrime Investigation System — Phase 1

Offline-first desktop case and evidence management foundation built with Python 3.14, PySide6 (Qt Widgets + Model/View), Psycopg 3, Argon2id, and PostgreSQL 18.

## Phase 1 Capabilities

- **Role Separation**:
  - **Investigating Officer (IO)**: Authenticate, register cases with a manually selected existing evidence folder, search/view authorised cases, review status transition history, and reopen closed cases.
  - **Administrator**: Authenticate, create Investigating Officer accounts, activate/deactivate IO accounts, and inspect append-only audit logs. Administrators do not have access to investigation chat, file parsing, document generation, or ordinary case workflows.
- **Security**:
  - Argon2id password hashing (`memory_cost=19456`, `time_cost=2`, `parallelism=1`) with automatic parameter-upgrade rehashes on login.
  - Account lockout after repeated failed logins, generic login failure messages, and a 30-minute inactivity timeout.
  - Separate non-superuser PostgreSQL roles: `ci_migrator` (schema owner/migrations) and `ci_app` (least-privilege runtime role with `UPDATE`/`DELETE` revoked on `audit_logs` and `case_status_history`).
  - Immutable SQL migrations verified by SHA-256 checksums.

## Setup & Execution

1. **Provision PostgreSQL 18 databases and roles** (prompts securely in terminal):
   ```powershell
   .\scripts\provision_db.ps1
   ```
2. **Create local `.env`** from `.env.example` (never commit `.env`):
   ```powershell
   Copy-Item .env.example .env
   ```
   Fill in the passwords you entered during provisioning.
3. **Run immutable database migrations** (`ci_migrator`):
   ```powershell
   .\.venv\Scripts\python.exe -m app.cli migrate
   ```
4. **Bootstrap the initial Administrator** (one-time CLI command):
   ```powershell
   .\.venv\Scripts\python.exe -m app.cli create-admin
   ```
5. **Launch the desktop application**:
   ```powershell
   .\.venv\Scripts\python.exe main.py
   ```
6. **Run lint and test suite**:
   ```powershell
   .\.venv\Scripts\ruff.exe check .
   .\.venv\Scripts\pytest.exe
   ```
