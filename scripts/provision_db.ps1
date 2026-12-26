<#
.SYNOPSIS
Provision PostgreSQL 18 databases and least-privilege roles for Phase 1.
Prompts securely for passwords in the local terminal; never stores credentials in Git.
#>
[CmdletBinding()]
param(
    [string]$PsqlPath = "C:\Program Files\PostgreSQL\18\bin\psql.exe",
    [string]$DbHost = "127.0.0.1",
    [int]$DbPort = 5432,
    [string]$AppDbName = "cybercrime_investigation",
    [string]$TestDbName = "cybercrime_investigation_test",
    [string]$MigratorUser = "ci_migrator",
    [string]$AppUser = "ci_app"
)

$ErrorActionPreference = "Stop"

if (-not (Test-Path $PsqlPath)) {
    throw "psql.exe not found at $PsqlPath"
}

function Read-PlainSecret([string]$Prompt) {
    $sec = Read-Host -Prompt $Prompt -AsSecureString
    $ptr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec)
    try {
        return [System.Runtime.InteropServices.Marshal]::PtrToStringBSTR($ptr)
    }
    finally {
        [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($ptr)
    }
}

$pgAdminPass = Read-PlainSecret "Enter PostgreSQL superuser (postgres) password"
$migratorPass = Read-PlainSecret "Enter password for new/existing role '$MigratorUser'"
$appPass = Read-PlainSecret "Enter password for new/existing role '$AppUser'"

$env:PGPASSWORD = $pgAdminPass

function Invoke-PsqlAdmin([string]$Database, [string]$Sql) {
    $Sql | & $PsqlPath -h $DbHost -p $DbPort -U postgres -d $Database -v ON_ERROR_STOP=1
    if ($LASTEXITCODE -ne 0) {
        throw "psql execution failed against database '$Database'."
    }
}

try {
    $escMigratorPass = $migratorPass.Replace("'", "''")
    $escAppPass = $appPass.Replace("'", "''")

    $roleSql = @"
DO `$provision_roles`$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$MigratorUser') THEN
        EXECUTE format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT', '$MigratorUser', '$escMigratorPass');
    ELSE
        EXECUTE format('ALTER ROLE %I WITH PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', '$MigratorUser', '$escMigratorPass');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$AppUser') THEN
        EXECUTE format('CREATE ROLE %I WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT', '$AppUser', '$escAppPass');
    ELSE
        EXECUTE format('ALTER ROLE %I WITH PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE', '$AppUser', '$escAppPass');
    END IF;
END
`$provision_roles`$;
"@
    Invoke-PsqlAdmin -Database "postgres" -Sql $roleSql

    foreach ($dbName in @($AppDbName, $TestDbName)) {
        $exists = (& $PsqlPath -h $DbHost -p $DbPort -U postgres -d postgres -tAc "SELECT 1 FROM pg_database WHERE datname = '$dbName'").Trim()
        if ($exists -ne "1") {
            Invoke-PsqlAdmin -Database "postgres" -Sql "CREATE DATABASE $dbName OWNER $MigratorUser;"
        }
        else {
            Invoke-PsqlAdmin -Database "postgres" -Sql "ALTER DATABASE $dbName OWNER TO $MigratorUser;"
        }

        $privSql = @"
REVOKE ALL ON DATABASE $dbName FROM PUBLIC;
GRANT CONNECT, CREATE ON DATABASE $dbName TO $MigratorUser;
GRANT CONNECT ON DATABASE $dbName TO $AppUser;
ALTER SCHEMA public OWNER TO $MigratorUser;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO $MigratorUser;
GRANT USAGE ON SCHEMA public TO $AppUser;
"@
        Invoke-PsqlAdmin -Database $dbName -Sql $privSql
    }

    Write-Host "PostgreSQL databases ($AppDbName, $TestDbName) and roles ($MigratorUser, $AppUser) provisioned."
}
finally {
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
}
