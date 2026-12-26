#!/usr/bin/env bash
# Idempotent security hardening & incident-response script for arena.vcoderlog.com
# Run on zbook-15 with sudo:
#   sudo bash /home/tdao7/dmoj-judge/site/scripts/security_harden_arena.sh
set -euo pipefail

SITE_DIR="/home/tdao7/dmoj-judge/site"
VENV_PY="${SITE_DIR}/venv/bin/python"
LOCAL_SETTINGS="${SITE_DIR}/dmoj/local_settings.py"
BRIDGE_ENV="${SITE_DIR}/.assessment_bridge.env"
HUB_APP_DIR="/home/tdao7/vcoderlog-platform/apps/vcoderlog_core/vcoderlog_core"
HUB_SITE_CONFIG="/home/tdao7/vcoderlog-platform/sites/hub.vcoderlog.com/site_config.json"
RUN_USER="tdao7"

if [[ $EUID -ne 0 ]]; then
  echo "Please run as root (sudo bash $0)." >&2
  exit 1
fi

echo "[1/6] Pulling latest hardened Arena code from origin/master..."
sudo -u "$RUN_USER" git -C "$SITE_DIR" stash push -u -m "pre-security-harden-$(date +%Y%m%d%H%M%S)" >/dev/null 2>&1 || true
sudo -u "$RUN_USER" git -C "$SITE_DIR" pull --ff-only origin master

echo "[2/6] Configuring Assessment Bridge secret (.assessment_bridge.env)..."
if [[ ! -s "$BRIDGE_ENV" ]]; then
  BRIDGE_SECRET="$(python3 -c 'import secrets; print(secrets.token_urlsafe(36))')"
  umask 077
  printf "VCODERLOG_ASSESSMENT_BRIDGE_SECRET=%s\n" "$BRIDGE_SECRET" > "$BRIDGE_ENV"
  chown "${RUN_USER}:${RUN_USER}" "$BRIDGE_ENV"
  chmod 600 "$BRIDGE_ENV"
  echo "  Created new bridge secret in ${BRIDGE_ENV} (mode 600)."
else
  BRIDGE_SECRET="$(grep '^VCODERLOG_ASSESSMENT_BRIDGE_SECRET=' "$BRIDGE_ENV" | head -n1 | cut -d= -f2- | tr -d '\"'\'' ')"
  chmod 600 "$BRIDGE_ENV"
  chown "${RUN_USER}:${RUN_USER}" "$BRIDGE_ENV"
  echo "  Reusing existing bridge secret from ${BRIDGE_ENV}."
fi

# Sync secret into Hub site_config.json if Hub runs on this same host
if [[ -f "$HUB_SITE_CONFIG" && -n "${BRIDGE_SECRET:-}" ]]; then
  python3 - "$HUB_SITE_CONFIG" "$BRIDGE_SECRET" <<'PY'
import json, sys
cfg_path, secret = sys.argv[1], sys.argv[2]
with open(cfg_path, "r", encoding="utf-8") as fh:
    data = json.load(fh)
data["arena_bridge_secret"] = secret
with open(cfg_path, "w", encoding="utf-8") as fh:
    json.dump(data, fh, indent=1, ensure_ascii=False)
print("  Synced arena_bridge_secret into Hub site_config.json (value not printed).")
PY
elif docker ps --format '{{.Names}}' 2>/dev/null | grep -q '^vcoderlog-platform-backend$'; then
  docker exec -i vcoderlog-platform-backend /home/frappe/frappe-bench/env/bin/python - "$BRIDGE_SECRET" <<'PY'
import json, os, sys
secret = sys.argv[1]
cfg_path = "/home/frappe/frappe-bench/sites/hub.vcoderlog.com/site_config.json"
if os.path.isfile(cfg_path):
    with open(cfg_path, "r", encoding="utf-8") as fh:
        data = json.load(fh)
    data["arena_bridge_secret"] = secret
    with open(cfg_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=1, ensure_ascii=False)
    print("  Synced arena_bridge_secret into Hub container site_config.json.")
PY
fi

echo "[3/6] Hardening dmoj/local_settings.py (DEBUG=False, ALLOWED_HOSTS, cookies, SECRET_KEY)..."
python3 - "$LOCAL_SETTINGS" <<'PY'
import re, secrets, sys

path = sys.argv[1]
with open(path, "r", encoding="utf-8") as fh:
    src = fh.read()

backup_path = path + ".bak.security"
with open(backup_path, "w", encoding="utf-8") as bf:
    bf.write(src)

# DEBUG = False
if re.search(r'^DEBUG\s*=', src, flags=re.M):
    src = re.sub(r'^DEBUG\s*=.*$', 'DEBUG = False', src, flags=re.M)
else:
    src += '\nDEBUG = False\n'

# Tight ALLOWED_HOSTS
allowed_line = "ALLOWED_HOSTS = ['arena.vcoderlog.com', '127.0.0.1', 'localhost', '100.89.37.10', '100.107.199.45']"
if re.search(r'^ALLOWED_HOSTS\s*=', src, flags=re.M):
    src = re.sub(r'^ALLOWED_HOSTS\s*=.*$', allowed_line, src, flags=re.M)
else:
    src += f'\n{allowed_line}\n'

# Rotate weak/default SECRET_KEY
m = re.search(r'^SECRET_KEY\s*=\s*[\'"]([^\'"]*)[\'"]', src, flags=re.M)
if not m or 'dev-secret' in m.group(1) or '5*9f5q57' in m.group(1) or len(m.group(1)) < 32:
    new_key = secrets.token_urlsafe(48)
    if m:
        src = re.sub(r'^SECRET_KEY\s*=.*$', f"SECRET_KEY = '{new_key}'", src, flags=re.M)
    else:
        src += f"\nSECRET_KEY = '{new_key}'\n"
    print("  Rotated weak SECRET_KEY (new value not printed).")
else:
    print("  Existing SECRET_KEY looks strong; leaving intact.")

# Ensure SecurityHeadersMiddleware if local_settings overrides MIDDLEWARE
if re.search(r'^MIDDLEWARE\s*=', src, flags=re.M) and 'arena.middleware.SecurityHeadersMiddleware' not in src:
    src = re.sub(
        r"(MIDDLEWARE\s*=\s*[\(\[]\s*)",
        r"\1\n    'arena.middleware.SecurityHeadersMiddleware',",
        src,
        count=1,
    )
    print("  Injected SecurityHeadersMiddleware into local_settings MIDDLEWARE override.")

# Cookie hardening block (idempotent)
marker = "# === VCODERLOG SECURITY HARDENING ==="
if marker not in src:
    src += f"""
{marker}
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_SAMESITE = 'Lax'
X_FRAME_OPTIONS = 'DENY'
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'strict-origin-when-cross-origin'
"""

with open(path, "w", encoding="utf-8") as fh:
    fh.write(src)
print("  Updated local_settings.py OK (backup saved to local_settings.py.bak.security).")
PY
chown "${RUN_USER}:${RUN_USER}" "$LOCAL_SETTINGS"
chmod 600 "$LOCAL_SETTINGS"

echo "[4/6] Collecting static files for DEBUG=False..."
sudo -u "$RUN_USER" bash -c "cd '${SITE_DIR}' && '${VENV_PY}' manage.py collectstatic --noinput"

echo "[5/6] Incident cleanup: removing probe accounts & revoking all active sessions..."
sudo -u "$RUN_USER" bash -c "cd '${SITE_DIR}' && '${VENV_PY}' manage.py shell" <<'PY'
from django.contrib.auth.models import User
from django.contrib.sessions.models import Session

probe_names = ['zzz_nonexistent_9f3a', 'probe9f3a_68877']
deleted_users = []
for uname in probe_names:
    qs = User.objects.filter(username=uname)
    if qs.exists():
        qs.delete()
        deleted_users.append(uname)
print("  Deleted probe users:", deleted_users or "none found")

sess_count = Session.objects.count()
Session.objects.all().delete()
print(f"  Revoked all {sess_count} active Django sessions.")

admin = User.objects.filter(username='admin').first()
if admin:
    print(f"  admin status: is_active={admin.is_active}, is_superuser={admin.is_superuser}, last_login={admin.last_login}, has_usable_password={admin.has_usable_password()}")
    print("  ACTION REQUIRED: If you have not yet reset admin password, run:")
    print("    cd /home/tdao7/dmoj-judge/site && ./venv/bin/python manage.py changepassword admin")
else:
    print("  admin user not found.")
PY

echo "[6/6] Restarting dmoj-site.service and running live security checks..."
systemctl restart dmoj-site.service
sleep 3
systemctl is-active dmoj-site.service

echo "--- Live verification against https://arena.vcoderlog.com ---"
REG_CODE=$(curl -s -o /dev/null -w "%{http_code}" -A "VCoderLog-SecCheck/1.0" -X POST -d "username=admin&password=test" "https://arena.vcoderlog.com/api/v2/vcoderlog/candidate/register")
RES_CODE=$(curl -s -o /dev/null -w "%{http_code}" -A "VCoderLog-SecCheck/1.0" "https://arena.vcoderlog.com/api/v2/vcoderlog/candidate/admin/results")
USERS_CODE=$(curl -s -o /dev/null -w "%{http_code}" -A "VCoderLog-SecCheck/1.0" "https://arena.vcoderlog.com/api/v2/users")
SUBS_CODE=$(curl -s -o /dev/null -w "%{http_code}" -A "VCoderLog-SecCheck/1.0" "https://arena.vcoderlog.com/api/v2/submissions")
DUEL_CODE=$(curl -s -o /dev/null -w "%{http_code}" -A "VCoderLog-SecCheck/1.0" "https://arena.vcoderlog.com/arena/duels/")
NOTF_BODY=$(curl -s -A "VCoderLog-SecCheck/1.0" "https://arena.vcoderlog.com/zzz-nonexistent-check/")
NOTF_CODE=$(curl -s -o /dev/null -w "%{http_code}" -A "VCoderLog-SecCheck/1.0" "https://arena.vcoderlog.com/zzz-nonexistent-check/")

echo "  POST /api/v2/vcoderlog/candidate/register -> HTTP ${REG_CODE} (expect 401/403)"
echo "  GET  /api/v2/vcoderlog/candidate/admin/results -> HTTP ${RES_CODE} (expect 401)"
echo "  GET  /api/v2/users -> HTTP ${USERS_CODE} (expect 403)"
echo "  GET  /api/v2/submissions -> HTTP ${SUBS_CODE} (expect 403)"
echo "  GET  /arena/duels/ -> HTTP ${DUEL_CODE} (expect 302)"
echo "  GET  /zzz-nonexistent-check/ -> HTTP ${NOTF_CODE} (expect 404)"
if echo "$NOTF_BODY" | grep -q "DEBUG = True"; then
  echo "  [FAIL] 404 still leaks DEBUG = True!" >&2
  exit 1
else
  echo "  [OK] 404 does NOT leak DEBUG = True."
fi
echo "  Security headers on /:"
curl -sI -A "VCoderLog-SecCheck/1.0" "https://arena.vcoderlog.com/" | grep -iE "^(strict-transport-security|content-security-policy|x-content-type-options|referrer-policy|permissions-policy|x-frame-options|cross-origin-opener-policy):" || true
echo "DONE!"
