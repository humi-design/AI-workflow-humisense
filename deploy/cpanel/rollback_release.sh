#!/usr/bin/env bash
# Restore a previous backend/frontend release without touching .env or data.
# Database rollback is intentionally separate; see docs/LAYER_16_CPANEL_DEPLOYMENT.md.
set -euo pipefail

APP_ROOT=""
PREVIOUS_BACKEND=""
PUBLIC_HTML=""
PREVIOUS_FRONTEND=""
NO_RESTART=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --app-root)
      APP_ROOT="${2:?--app-root requires a value}"
      shift 2
      ;;
    --previous-backend)
      PREVIOUS_BACKEND="${2:?--previous-backend requires a value}"
      shift 2
      ;;
    --public-html)
      PUBLIC_HTML="${2:?--public-html requires a value}"
      shift 2
      ;;
    --previous-frontend)
      PREVIOUS_FRONTEND="${2:?--previous-frontend requires a value}"
      shift 2
      ;;
    --no-restart)
      NO_RESTART=1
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

if [[ -z "$APP_ROOT" || -z "$PREVIOUS_BACKEND" ]]; then
  echo "--app-root and --previous-backend are required." >&2
  exit 2
fi
if [[ ! -f "$PREVIOUS_BACKEND/passenger_wsgi.py" ]]; then
  echo "Previous backend is incomplete: $PREVIOUS_BACKEND" >&2
  exit 2
fi
if [[ ! -f "$APP_ROOT/.env" ]]; then
  echo "Refusing to roll back without the current .env in $APP_ROOT." >&2
  exit 2
fi

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
SNAPSHOT="$APP_ROOT/../rollback-$STAMP-backend.tar.gz"
tar -czf "$SNAPSHOT" \
  -C "$APP_ROOT" \
  --exclude=.env --exclude=var --exclude=logs --exclude=tmp --exclude=.venv \
  .
echo "Current backend snapshot: $SNAPSHOT"

if command -v rsync >/dev/null 2>&1; then
  rsync -a --delete \
    --exclude=.env --exclude=var --exclude=logs --exclude=tmp --exclude=.venv \
    "$PREVIOUS_BACKEND"/ "$APP_ROOT"/
else
  echo "rsync is unavailable; copying without deleting stale files." >&2
  (
    cd "$PREVIOUS_BACKEND"
    tar -cf - --exclude=.env --exclude=var --exclude=logs --exclude=tmp --exclude=.venv .
  ) | (
    cd "$APP_ROOT"
    tar -xf -
  )
fi

if [[ -n "$PUBLIC_HTML" && -n "$PREVIOUS_FRONTEND" ]]; then
  if [[ ! -f "$PREVIOUS_FRONTEND/index.html" ]]; then
    echo "Previous frontend is incomplete: $PREVIOUS_FRONTEND" >&2
    exit 2
  fi
  cp -a "$PREVIOUS_FRONTEND"/. "$PUBLIC_HTML"/
fi

if [[ "$NO_RESTART" -eq 0 ]]; then
  mkdir -p "$APP_ROOT/tmp"
  touch "$APP_ROOT/tmp/restart.txt"
fi

echo "Files rolled back. If the release changed the schema, restore the matching"
echo "database dump with restore_database.sh and verify alembic current."
