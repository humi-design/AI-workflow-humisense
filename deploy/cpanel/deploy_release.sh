#!/usr/bin/env bash
# Apply an already-uploaded release on a cPanel account.
#
# Run from the release checkout on the host after uploading backend/ and
# frontend/dist. This script does not copy secrets or create the cPanel Python
# application; those are one-time cPanel UI steps.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
APP_ROOT="$REPO_ROOT/backend"
PYTHON=""
FRONTEND_DIST="$REPO_ROOT/frontend/dist"
PUBLIC_HTML=""
HEALTH_URL=""
SKIP_INSTALL=0
SKIP_MIGRATE=0
SKIP_FRONTEND=0
NO_RESTART=0

while [[ $# -gt 0 ]]; do
  case "$1" in
    --app-root)
      APP_ROOT="${2:?--app-root requires a value}"
      shift 2
      ;;
    --python)
      PYTHON="${2:?--python requires a value}"
      shift 2
      ;;
    --frontend-dist)
      FRONTEND_DIST="${2:?--frontend-dist requires a value}"
      shift 2
      ;;
    --public-html)
      PUBLIC_HTML="${2:?--public-html requires a value}"
      shift 2
      ;;
    --health-url)
      HEALTH_URL="${2:?--health-url requires a value}"
      shift 2
      ;;
    --skip-install)
      SKIP_INSTALL=1
      shift
      ;;
    --skip-migrate)
      SKIP_MIGRATE=1
      shift
      ;;
    --skip-frontend)
      SKIP_FRONTEND=1
      shift
      ;;
    --no-restart)
      NO_RESTART=1
      shift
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

if [[ -z "$PYTHON" ]]; then
  PYTHON="$APP_ROOT/.venv/bin/python"
  if [[ ! -x "$PYTHON" ]]; then
    PYTHON="$(command -v python3 || true)"
  fi
fi
if [[ ! -x "$PYTHON" ]]; then
  echo "Python interpreter not executable: $PYTHON" >&2
  exit 2
fi
if [[ ! -f "$APP_ROOT/.env" ]]; then
  echo "Missing $APP_ROOT/.env; create it from backend/.env.example first." >&2
  exit 2
fi
if [[ ! -f "$APP_ROOT/passenger_wsgi.py" ]]; then
  echo "Missing passenger_wsgi.py in $APP_ROOT." >&2
  exit 2
fi

# check_env.py rejects group/world-readable secrets, so fix the mode before it runs.
chmod 600 "$APP_ROOT/.env" 2>/dev/null || true

echo "== Application directories =="
mkdir -p "$APP_ROOT/tmp" "$APP_ROOT/logs" "$APP_ROOT/var/documents" "$APP_ROOT/var/ml-artifacts" "$APP_ROOT/var/locks"
chmod 700 "$APP_ROOT/logs" "$APP_ROOT/var/locks" 2>/dev/null || true

cd "$APP_ROOT"

if [[ "$SKIP_INSTALL" -eq 0 ]]; then
  echo "== Python dependencies =="
  "$PYTHON" -m pip install --upgrade pip
  "$PYTHON" -m pip install -r requirements.txt
fi

echo "== Production environment validation =="
ENV_ARGS=(--env-file "$APP_ROOT/.env")
if [[ -n "$PUBLIC_HTML" ]]; then
  ENV_ARGS+=(--public-html "$PUBLIC_HTML")
fi
"$PYTHON" "$REPO_ROOT/deploy/cpanel/check_env.py" "${ENV_ARGS[@]}"

if [[ "$SKIP_MIGRATE" -eq 0 ]]; then
  echo "== Alembic migrations =="
  "$PYTHON" -m alembic upgrade head
  "$PYTHON" -m alembic current
fi

if [[ "$SKIP_FRONTEND" -eq 0 && -n "$PUBLIC_HTML" ]]; then
  if [[ ! -f "$FRONTEND_DIST/index.html" ]]; then
    echo "Frontend build missing: $FRONTEND_DIST/index.html" >&2
    exit 2
  fi
  echo "== Static frontend =="
  mkdir -p "$PUBLIC_HTML"
  cp -a "$FRONTEND_DIST/." "$PUBLIC_HTML/"
  cp "$REPO_ROOT/deploy/cpanel/public_html.htaccess" "$PUBLIC_HTML/.htaccess"
  if find "$PUBLIC_HTML" -maxdepth 2 -name '.env*' -print -quit | grep -q .; then
    echo "Refusing to leave environment files in public_html." >&2
    exit 1
  fi
fi

if [[ "$NO_RESTART" -eq 0 ]]; then
  echo "== Passenger restart =="
  touch "$APP_ROOT/tmp/restart.txt"
fi

if [[ -n "$HEALTH_URL" ]]; then
  echo "== Health check =="
  curl --fail --silent --show-error --max-time 30 "$HEALTH_URL"
  echo
fi

echo "Release applied. Run deploy/cpanel/smoke_test.py for authenticated checks."
