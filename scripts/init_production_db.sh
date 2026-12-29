#!/bin/sh

psql -X --set=ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<'SQL'
\getenv app_password TASKFLOW_APP_PASSWORD
\getenv migration_password TASKFLOW_MIGRATION_PASSWORD
\getenv database POSTGRES_DB

BEGIN;
SET LOCAL log_min_error_statement = 'panic';

CREATE ROLE taskflow_app LOGIN PASSWORD :'app_password';
CREATE ROLE taskflow_migrator LOGIN PASSWORD :'migration_password';

REVOKE ALL ON DATABASE :"database" FROM PUBLIC;
GRANT CONNECT ON DATABASE :"database" TO taskflow_app, taskflow_migrator;

REVOKE ALL ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO taskflow_app;
GRANT USAGE, CREATE ON SCHEMA public TO taskflow_migrator;
CREATE SCHEMA taskflow_migration AUTHORIZATION taskflow_migrator;

ALTER DEFAULT PRIVILEGES FOR ROLE taskflow_migrator IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO taskflow_app;

COMMIT;
SQL
