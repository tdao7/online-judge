#!/usr/bin/env bash
# ============================================================================
# Standardized Production Deploy Script — VCoderLog Arena
# Ensures Git (origin/master) is the single source of truth.
# Usage: ./scripts/deploy_prod.sh
# ============================================================================

set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
SSH_HOST="${ARENA_SSH_HOST:-tdao7@100.89.37.10}"
REMOTE_DIR="${ARENA_REMOTE_DIR:-/home/tdao7/dmoj-judge/site}"
HEALTH_BASE="${ARENA_HEALTH_BASE:-https://arena.vcoderlog.com}"

cd "$REPO_DIR"

# 1. Enforce clean master branch
CURRENT_BRANCH="$(git rev-parse --abbrev-ref HEAD)"
if [ "$CURRENT_BRANCH" != "master" ]; then
  echo "ERROR: Must deploy from 'master' branch (currently on '$CURRENT_BRANCH')." >&2
  exit 1
fi

if [ -n "$(git status --porcelain)" ]; then
  echo "ERROR: Working tree is dirty. Commit or stash all changes before deploying." >&2
  git status -sb >&2
  exit 1
fi

# 2. Ensure origin/master is up to date
echo "[1/4] Pushing master to origin..."
git push origin master

LOCAL_SHA="$(git rev-parse HEAD)"
echo "Target commit: $LOCAL_SHA"

# 3. Pull, check, collectstatic, and gracefully reload Gunicorn on server
echo "[2/4] Updating production server ($SSH_HOST:$REMOTE_DIR)..."
ssh -o BatchMode=yes "$SSH_HOST" bash -s -- "$REMOTE_DIR" "$LOCAL_SHA" << 'EOF'
set -euo pipefail
REMOTE_DIR="$1"
EXPECTED_SHA="$2"

cd "$REMOTE_DIR"

git fetch origin
git pull --ff-only origin master

REMOTE_SHA="$(git rev-parse HEAD)"
if [ "$REMOTE_SHA" != "$EXPECTED_SHA" ]; then
  echo "ERROR: Server HEAD ($REMOTE_SHA) != expected ($EXPECTED_SHA)" >&2
  exit 1
fi

echo "Running Django system check..."
venv/bin/python manage.py check

echo "Collecting static files..."
venv/bin/python manage.py collectstatic --noinput

MAIN_PID="$(systemctl show -p MainPID --value dmoj-site.service)"
if [ -z "$MAIN_PID" ] || [ "$MAIN_PID" = "0" ]; then
  echo "ERROR: dmoj-site.service MainPID not found." >&2
  exit 1
fi

echo "Gracefully reloading Gunicorn (PID=$MAIN_PID)..."
kill -HUP "$MAIN_PID"
sleep 2

SERVICE_STATE="$(systemctl is-active dmoj-site.service)"
echo "dmoj-site.service: $SERVICE_STATE"
if [ "$SERVICE_STATE" != "active" ]; then
  echo "ERROR: dmoj-site.service is not active!" >&2
  exit 1
fi
EOF

# 4. Smoke test live HTTP endpoints
echo "[3/4] Running HTTP health checks against $HEALTH_BASE..."
for path in "/" "/contest/chuyentin10-qn-2627" "/problem/nenxau10qn"; do
  CODE="$(curl -sS -o /dev/null -w '%{http_code}' "${HEALTH_BASE}${path}")"
  echo "  GET ${path} -> HTTP ${CODE}"
  if [ "$CODE" != "200" ]; then
    echo "ERROR: Health check failed for ${path} (HTTP ${CODE})" >&2
    exit 1
  fi
done

echo "[4/4] Deploy complete and verified at commit ${LOCAL_SHA}."
