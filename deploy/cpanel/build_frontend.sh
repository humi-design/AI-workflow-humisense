#!/usr/bin/env bash
# Build the production frontend on a build machine. Never run this on cPanel
# unless Node.js is installed there; the resulting dist is static.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
FRONTEND_ROOT="$REPO_ROOT/frontend"
API_URL="${VITE_API_BASE_URL:-}"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --api-url)
      API_URL="${2:?--api-url requires a value}"
      shift 2
      ;;
    --help|-h)
      echo "Usage: $0 --api-url https://api.example.com/api/v1"
      exit 0
      ;;
    *)
      echo "Unknown argument: $1" >&2
      exit 2
      ;;
  esac
done

if [[ -z "$API_URL" ]]; then
  echo "Set VITE_API_BASE_URL or pass --api-url." >&2
  exit 2
fi

cd "$FRONTEND_ROOT"
if [[ ! -f package-lock.json ]]; then
  echo "package-lock.json is required for a reproducible build." >&2
  exit 1
fi
npm ci
printf 'VITE_API_BASE_URL=%s\n' "$API_URL" > .env.production
npm run build

if [[ ! -f dist/index.html ]]; then
  echo "Build did not produce dist/index.html." >&2
  exit 1
fi

cp "$REPO_ROOT/deploy/cpanel/public_html.htaccess" dist/.htaccess
if find dist -name '.env*' -print -quit | grep -q .; then
  echo "Refusing to publish environment files in dist." >&2
  exit 1
fi

echo "Frontend build ready: $FRONTEND_ROOT/dist"
echo "API base URL: $API_URL"
echo "Upload the CONTENTS of dist to public_html; do not upload the dist directory."
