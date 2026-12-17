#!/usr/bin/env bash
# Run one Humisense scheduled task with file and database overlap guards.
# cPanel cron calls: run_task.sh <task-name> [extra cli args...]
set -u

SITE_ENV="${HUMISENSE_SITE_ENV:-$HOME/.humisense/site.env}"
if [[ -f "$SITE_ENV" ]]; then
  set -a
  # shellcheck disable=SC1090
  . "$SITE_ENV"
  set +a
fi

APP_ROOT="${HUMISENSE_APP_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")/../../backend" && pwd)}"
PYTHON="${HUMISENSE_PYTHON:-$APP_ROOT/.venv/bin/python}"
if [[ ! -x "$PYTHON" ]]; then
  PYTHON="$(command -v python3 || true)"
fi
LOG_DIR="${HUMISENSE_LOG_DIR:-$APP_ROOT/logs}"
LOCK_DIR="${HUMISENSE_LOCK_DIR:-$APP_ROOT/var/locks}"
LOG_FILE="$LOG_DIR/tasks-${1:-unknown}.log"
LOCK_FILE="$LOCK_DIR/${1:-unknown}.lock"
MAX_LOG_BYTES="${HUMISENSE_MAX_LOG_BYTES:-10485760}"
RETRIES="${HUMISENSE_TASK_RETRIES:-2}"
RETRY_DELAY="${HUMISENSE_TASK_RETRY_DELAY:-5}"

if [[ $# -lt 1 ]]; then
  echo "Usage: $0 <task-name> [extra cli args...]" >&2
  exit 2
fi

TASK="$1"
shift
mkdir -p "$LOG_DIR" "$LOCK_DIR"
chmod 700 "$LOG_DIR" "$LOCK_DIR" 2>/dev/null || true
umask 077

if [[ ! -x "$PYTHON" ]]; then
  echo "$(date -u +%FT%TZ) python not executable: $PYTHON" >> "$LOG_FILE"
  exit 1
fi

if [[ -f "$LOG_FILE" ]]; then
  SIZE="$(wc -c < "$LOG_FILE" | tr -d ' ')"
  if [[ "$SIZE" -gt "$MAX_LOG_BYTES" ]]; then
    mv "$LOG_FILE" "$LOG_FILE.1"
  fi
fi

cd "$APP_ROOT" || exit 1
COMMAND=("$PYTHON" -m app.tasks.cli run "$TASK" --retries "$RETRIES" --retry-delay "$RETRY_DELAY" "$@")

{
  echo "=== $(date -u +%FT%TZ) task=$TASK ==="
  if command -v flock >/dev/null 2>&1; then
    exec 9>"$LOCK_FILE"
    if ! flock -n 9; then
      echo "=== $(date -u +%FT%TZ) task=$TASK skipped=locked ==="
      exit 0
    fi
  fi
  # The MySQL GET_LOCK guard inside the task runner also prevents overlap when
  # flock is unavailable or the task is started from another process.
  "${COMMAND[@]}"
  STATUS=$?
  echo "=== $(date -u +%FT%TZ) task=$TASK exit=$STATUS ==="
  exit "$STATUS"
} >> "$LOG_FILE" 2>&1
