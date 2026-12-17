#!/usr/bin/env bash
# Restore a Humisense MySQL dump. This is destructive: require --yes.
#
# Usage:
#   ./restore_database.sh --db-name cpaneluser_humisense \
#       --dump ~/backups/humisense/humisense-db-20260101T020000Z.sql.gz --yes
set -euo pipefail

DB_NAME="${HUMISENSE_DB_NAME:-}"
DUMP_FILE=""
MYSQL_CNF="${MYSQL_CNF:-$HOME/.my.cnf}"
CONFIRMED=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --db-name)
      DB_NAME="${2:?--db-name requires a value}"
      shift 2
      ;;
    --dump)
      DUMP_FILE="${2:?--dump requires a value}"
      shift 2
      ;;
    --mysql-cnf)
      MYSQL_CNF="${2:?--mysql-cnf requires a value}"
      shift 2
      ;;
    --yes)
      CONFIRMED=1
      shift
      ;;
    --help|-h)
      sed -n '1,16p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ "$CONFIRMED" -ne 1 ]]; then
  echo "Refusing to overwrite the database without --yes." >&2
  exit 2
fi
if [[ -z "$DB_NAME" || -z "$DUMP_FILE" ]]; then
  echo "--db-name and --dump are required." >&2
  exit 2
fi
if [[ ! -f "$DUMP_FILE" ]]; then
  echo "Dump not found: $DUMP_FILE" >&2
  exit 2
fi
if [[ ! -f "$MYSQL_CNF" ]]; then
  echo "MySQL option file not found: $MYSQL_CNF" >&2
  exit 2
fi
if ! command -v mysql >/dev/null 2>&1; then
  echo "mysql client is not installed." >&2
  exit 2
fi

if [[ -f "$DUMP_FILE.sha256" ]]; then
  (cd "$(dirname "$DUMP_FILE")" && sha256sum -c "$(basename "$DUMP_FILE").sha256")
fi
echo "Restoring $DUMP_FILE into $DB_NAME"
if [[ "$DUMP_FILE" == *.gz ]]; then
  gunzip -c "$DUMP_FILE" | mysql --defaults-extra-file="$MYSQL_CNF" "$DB_NAME"
else
  mysql --defaults-extra-file="$MYSQL_CNF" "$DB_NAME" < "$DUMP_FILE"
fi

echo "Restore complete. Restart Passenger, then run:"
echo "  alembic current"
echo "  deploy/cpanel/smoke_test.py --base-url https://api.example.com"
