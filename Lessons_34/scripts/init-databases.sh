#!/bin/bash
# Runs once on first start of the PostgreSQL container: one database + one owner per service.
set -euo pipefail

create() {
    local db="$1" user="$2" password="$3"
    psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE USER "$user" WITH PASSWORD '$password';
CREATE DATABASE "$db" OWNER "$user";
SQL
}

create "$A_DB_NAME" "$A_DB_USER" "$A_DB_PASSWORD"
create "$B_DB_NAME" "$B_DB_USER" "$B_DB_PASSWORD"
