#!/usr/bin/env bash
# Back up the Humisense MySQL database and application files.
#
# Prerequisites on the cPanel account:
#   ~/.my.cnf with mode 600:
#       [client]
#       host=localhost
#       user=cpaneluser_humisense
#       password=...
#       database=cpaneluser_humisense
#
# Usage:
#   ./backup_database.sh --db-name cpaneluser_humisense --backup-dir ~/backups/humisense
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
BACKEND_ROOT="${HUMISENSE_APP_ROOT:-$REPO_ROOT/backend}"
BACKUP_DIR="${HUMISENSE_BACKUP_DIR:-$HOME/backups/humisense}"
MYSQL_CNF="${MYSQL_CNF:-$HOME/.my.cnf}"
DB_NAME="${HUMISENSE_DB_NAME:-}"
KEEP_DAYS="${HUMISENSE_BACKUP_KEEP_DAYS:-14}"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --db-name)
      DB_NAME="${2:?--db-name requires a value}"
      shift 2
      ;;
    --backup-dir)
      BACKUP_DIR="${2:?--backup-dir requires a value}"
      shift 2
      ;;
    --mysql-cnf)
      MYSQL_CNF="${2:?--mysql-cnf requires a value}"
      shift 2
      ;;
    --keep-days)
      KEEP_DAYS="${2:?--keep-days requires a value}"
      shift 2
      ;;
    --help|-h)
      sed -n '1,20p' "$0"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$DB_NAME" ]]; then
  echo "Set HUMISENSE_DB_NAME or pass --db-name." >&2
  exit 2
fi
if [[ ! -f "$MYSQL_CNF" ]]; then
  echo "MySQL option file not found: $MYSQL_CNF" >&2
  exit 2
fi
if ! command -v mysqldump >/dev/null 2>&1; then
  echo "mysqldump is not installed." >&2
  exit 2
fi

mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
umask 077

DB_FILE="$BACKUP_DIR/humisense-db-$STAMP.sql.gz"
FILES_FILE="$BACKUP_DIR/humisense-files-$STAMP.tar.gz"

mysqldump \
  --defaults-extra-file="$MYSQL_CNF" \
  --single-transaction \
  --quick \
  --routines \
  --triggers \
  --default-character-set=utf8mb4 \
  --databases "$DB_NAME" | gzip -9 > "$DB_FILE"

FILES=()
for path in var/documents var/ml-artifacts; do
  if [[ -e "$BACKEND_ROOT/$path" ]]; then
    FILES+=("$path")
  fi
done
if [[ ${#FILES[@]} -gt 0 ]]; then
  tar -czf "$FILES_FILE" -C "$BACKEND_ROOT" "${FILES[@]}"
else
  FILES_FILE=""
fi

{
  sha256sum "$DB_FILE"
  if [[ -n "$FILES_FILE" ]]; then
    sha256sum "$FILES_FILE"
  fi
} > "$BACKUP_DIR/CHECKSUMS-$STAMP.txt"
( cd "$BACKUP_DIR" && sha256sum "$(basename "$DB_FILE")" > "$(basename "$DB_FILE").sha256" )
if [[ -n "$FILES_FILE" ]]; then
  ( cd "$BACKUP_DIR" && sha256sum "$(basename "$FILES_FILE")" > "$(basename "$FILES_FILE").sha256" )
fi

find "$BACKUP_DIR" -type f -name 'humisense-*' -mtime +"$KEEP_DAYS" -delete
find "$BACKUP_DIR" -type f -name 'CHECKSUMS-*' -mtime +"$KEEP_DAYS" -delete

echo "Database backup: $DB_FILE"
if [[ -n "$FILES_FILE" ]]; then
  echo "Files backup:    $FILES_FILE"
fi
echo "Checksums:       $BACKUP_DIR/CHECKSUMS-$STAMP.txt"
echo "Copy at least one backup off the cPanel host."
