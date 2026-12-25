"""Billing, community-supporter entitlements, exclusive badges, and SePay Webhook + API v2 sync."""

import hashlib
import hmac
import json
import re
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.cache import cache
from django.db import OperationalError, ProgrammingError, transaction
from django.db.models import Q
from django.utils import timezone

from arena.models import (
    MembershipPlan,
    PaymentOrder,
    PaymentSetting,
    PaymentTransaction,
    PaymentWebhookLog,
    SecurityAuditLog,
    UserMembership,
)
from arena.vietqr import build_vietqr_payload

VCODERLOG_STUDENT_GROUP = 'VCoderLog Student'
_CODE_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def format_vnd(amount):
    return f'{int(amount or 0):,}'.replace(',', '.') + 'đ'


def get_payment_setting():
    obj, _ = PaymentSetting.objects.get_or_create(
        setting_key='DEFAULT',
        defaults={
            'bank_name': 'TPBank',
            'bank_bin': '970423',
            'account_number': '',
            'account_name': 'VCODERLOG',
            'display_name': 'TPBank - VCoderLog Arena',
            'payment_code_prefix': 'VCAR',
            'qr_enabled': True,
            'support_zalo': '083.55.28.228',
            'sepay_enabled': False,
            'auto_confirm_enabled': True,
            'webhook_auth_mode': 'API_KEY',
        },
    )
    return obj


def parse_plan_features(plan, lang='vi'):
    try:
        raw = json.loads(plan.features_json or '[]')
    except Exception:
        raw = []
    out = []
    key = 'en' if (lang or '').lower().startswith('en') else 'vi'
    for item in raw:
        if isinstance(item, dict):
            out.append(item.get(key) or item.get('vi') or '')
        elif isinstance(item, str):
            out.append(item)
    return [x for x in out if x]


def get_active_plans(lang='vi'):
    try:
        plans = list(MembershipPlan.objects.filter(is_active=True).order_by('sort_order', 'price_vnd'))
    except (OperationalError, ProgrammingError):
        return []
    is_en = (lang or '').lower().startswith('en')
    for p in plans:
        p.display_name = (p.name_en or p.name) if is_en else p.name
        p.display_tagline = (p.tagline_en or p.tagline) if is_en else p.tagline
        p.display_features = parse_plan_features(p, lang=lang)
        p.price_formatted = format_vnd(p.price_vnd)
        p.original_price_formatted = format_vnd(p.original_price_vnd) if p.original_price_vnd else ''
        p.discount_pct = (
            round((1 - p.price_vnd / p.original_price_vnd) * 100)
            if p.original_price_vnd and p.original_price_vnd > p.price_vnd
            else 0
        )
    return plans


def _resolve_user(user_or_profile):
    if user_or_profile is None:
        return None
    if hasattr(user_or_profile, 'user') and getattr(user_or_profile, 'user', None) is not None:
        return user_or_profile.user
    return user_or_profile


def get_user_active_membership(user_or_profile):
    user = _resolve_user(user_or_profile)
    if not user or not getattr(user, 'is_authenticated', False):
        return None
    now = timezone.now()
    try:
        return (
            UserMembership.objects.select_related('plan')
            .filter(user=user, status='ACTIVE')
            .filter(Q(is_lifetime=True) | Q(expires_at__gt=now))
            .order_by('-is_lifetime', '-expires_at', '-created_at')
            .first()
        )
    except (OperationalError, ProgrammingError):
        return None


def _is_group_student(user):
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    return user.groups.filter(name=VCODERLOG_STUDENT_GROUP).exists()


def has_roadmap_pro_access(user_or_profile):
    user = _resolve_user(user_or_profile)
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if getattr(user, 'is_superuser', False) or getattr(user, 'is_staff', False):
        return True
    if _is_group_student(user):
        return True
    return get_user_active_membership(user) is not None


def get_user_sensei_daily_limit(user_or_profile):
    base_limit = int(getattr(settings, 'ARENA_SENSEI_DAILY_LIMIT', 20))
    user = _resolve_user(user_or_profile)
    if not user or not getattr(user, 'is_authenticated', False):
        return base_limit
    membership = get_user_active_membership(user)
    if membership is not None:
        return max(base_limit, int(membership.plan.ai_daily_limit or 60))
    if getattr(user, 'is_superuser', False) or getattr(user, 'is_staff', False) or _is_group_student(user):
        return max(base_limit, 60)
    return base_limit


def get_user_badge_info(user_or_profile, lang='vi'):
    """Return exclusive community-supporter badge metadata for navbar, profile, and leaderboard."""
    user = _resolve_user(user_or_profile)
    if not user or not getattr(user, 'is_authenticated', False):
        return None
    is_en = (lang or '').lower().startswith('en')
    membership = get_user_active_membership(user)
    if membership is not None:
        tier = membership.plan.badge_tier or ('legend' if membership.is_lifetime else 'pro')
        if tier == 'legend' or membership.is_lifetime:
            return {
                'tier': 'legend',
                'label': membership.plan.badge_label or 'PATRON',
                'title': 'VCoderLog Arena Patron (Lifetime)' if is_en else 'Nhà bảo trợ VCoderLog Arena (Trọn đời)',
                'icon': membership.plan.badge_icon or 'fa-trophy',
                'css_class': 'arena-tier-legend',
                'avatar_ring': 'arena-avatar-ring-legend',
                'is_lifetime': True,
                'expires_at': None,
            }
        return {
            'tier': 'pro',
            'label': membership.plan.badge_label or 'SUPPORTER',
            'title': 'VCoderLog Arena Supporter' if is_en else 'Người đồng hành VCoderLog Arena',
            'icon': membership.plan.badge_icon or 'fa-heart',
            'css_class': 'arena-tier-pro',
            'avatar_ring': 'arena-avatar-ring-pro',
            'is_lifetime': False,
            'expires_at': membership.expires_at,
        }
    try:
        if _is_group_student(user):
            return {
                'tier': 'student',
                'label': 'Student' if is_en else 'Học viên',
                'title': 'VCoderLog Student' if is_en else 'Học viên VCoderLog',
                'icon': 'fa-graduation-cap',
                'css_class': 'arena-tier-student',
                'avatar_ring': 'arena-avatar-ring-student',
                'is_lifetime': False,
                'expires_at': None,
            }
    except (OperationalError, ProgrammingError):
        return None
    return None


def _log_audit(user, event_type, status='ok', meta=None):
    try:
        SecurityAuditLog.objects.create(
            user=user,
            actor_username=getattr(user, 'username', '') if user else 'system',
            event_type=event_type,
            status=status,
            metadata_json=json.dumps(meta or {}, ensure_ascii=False),
        )
    except Exception:
        pass


def generate_payment_code(prefix='VCAR'):
    clean_prefix = re.sub(r'[^A-Za-z0-9]', '', (prefix or 'VCAR')).upper()[:8] or 'VCAR'
    for _ in range(20):
        suffix = ''.join(secrets.choice(_CODE_ALPHABET) for _ in range(6))
        code = f'{clean_prefix}{suffix}'
        if not PaymentOrder.objects.filter(payment_code=code).exists():
            return code
    return f'{clean_prefix}{secrets.token_hex(4).upper()}'


def create_payment_order(user, plan):
    setting = get_payment_setting()
    now = timezone.now()

    recent_cutoff = now - timedelta(minutes=10)
    existing = (
        PaymentOrder.objects.filter(
            user=user,
            plan=plan,
            status='PENDING',
            expected_amount_vnd=plan.price_vnd,
            account_number=setting.account_number or '',
            expires_at__gt=now + timedelta(minutes=5),
            created_at__gte=recent_cutoff,
        )
        .order_by('-created_at')
        .first()
    )
    if existing:
        if not existing.qr_payload and existing.account_number:
            existing.qr_payload = build_vietqr_payload(
                existing.bank_bin,
                existing.account_number,
                existing.expected_amount_vnd,
                existing.payment_code,
            )
            existing.save(update_fields=['qr_payload', 'updated_at'])
        return existing

    code = generate_payment_code(setting.payment_code_prefix)
    qr_payload = ''
    if setting.account_number:
        qr_payload = build_vietqr_payload(
            setting.bank_bin,
            setting.account_number,
            plan.price_vnd,
            code,
        )

    order = PaymentOrder.objects.create(
        payment_code=code,
        user=user,
        plan=plan,
        expected_amount_vnd=plan.price_vnd,
        received_amount_vnd=0,
        bank_bin=setting.bank_bin,
        bank_name=setting.bank_name,
        account_number=setting.account_number or '',
        account_name=(setting.account_name or 'VCODERLOG').upper(),
        qr_payload=qr_payload,
        status='PENDING',
        expires_at=now + timedelta(minutes=30),
    )
    _log_audit(user, 'PAYMENT_ORDER_CREATED', 'ok', {
        'payment_code': code,
        'plan': plan.code,
        'amount_vnd': plan.price_vnd,
    })
    return order


def activate_membership_for_order(order, verified_by=None, note='', provider_tx_id=''):
    """Atomically mark order PAID/OVERPAID and grant or extend UserMembership (idempotent)."""
    with transaction.atomic():
        locked = PaymentOrder.objects.select_for_update().select_related('plan', 'user').get(pk=order.pk)
        existing_mem = UserMembership.objects.filter(source_order=locked).first()
        if existing_mem is not None:
            return existing_mem

        now = timezone.now()
        if locked.received_amount_vnd < locked.expected_amount_vnd:
            locked.received_amount_vnd = locked.expected_amount_vnd
        locked.status = 'OVERPAID' if locked.received_amount_vnd > locked.expected_amount_vnd else 'PAID'
        locked.paid_at = locked.paid_at or now
        if verified_by is not None:
            locked.verified_by = verified_by
        if provider_tx_id:
            locked.provider_tx_id = provider_tx_id[:128]
        if note:
            locked.note = (f'{locked.note}\n{note}'.strip())[:2000]
        locked.save()

        plan = locked.plan
        active_qs = UserMembership.objects.select_for_update().filter(
            user=locked.user,
            status='ACTIVE',
        ).filter(Q(is_lifetime=True) | Q(expires_at__gt=now))

        if plan.is_lifetime:
            active_qs.update(status='REPLACED', updated_at=now)
            membership = UserMembership.objects.create(
                user=locked.user,
                plan=plan,
                status='ACTIVE',
                is_lifetime=True,
                started_at=now,
                expires_at=None,
                source_order=locked,
                granted_by=verified_by,
                note=note or f'Activated via {locked.payment_code}',
            )
        else:
            existing_active = active_qs.order_by('-is_lifetime', '-expires_at').first()
            if existing_active and existing_active.is_lifetime:
                membership = existing_active
            elif existing_active and existing_active.expires_at and existing_active.expires_at > now:
                base_end = existing_active.expires_at
                existing_active.expires_at = base_end + timedelta(days=plan.duration_days or 365)
                existing_active.source_order = locked
                existing_active.note = (f'{existing_active.note}\nExtended +{plan.duration_days}d via {locked.payment_code}'.strip())[:2000]
                existing_active.save()
                membership = existing_active
            else:
                membership = UserMembership.objects.create(
                    user=locked.user,
                    plan=plan,
                    status='ACTIVE',
                    is_lifetime=False,
                    started_at=now,
                    expires_at=now + timedelta(days=plan.duration_days or 365),
                    source_order=locked,
                    granted_by=verified_by,
                    note=note or f'Activated via {locked.payment_code}',
                )

        _log_audit(locked.user, 'MEMBERSHIP_ACTIVATED', 'ok', {
            'payment_code': locked.payment_code,
            'plan': plan.code,
            'is_lifetime': membership.is_lifetime,
            'verified_by': getattr(verified_by, 'username', 'sepay') if verified_by else 'sepay',
        })
        from arena.hub_sync import enqueue_order_sync
        order_pk = locked.pk
        transaction.on_commit(lambda oid=order_pk: enqueue_order_sync(oid))
        return membership


def _extract_client_ip(request):
    cf_ip = (request.META.get('HTTP_CF_CONNECTING_IP') or '').strip()
    if cf_ip:
        return cf_ip
    xff = (request.META.get('HTTP_X_FORWARDED_FOR') or '').strip()
    if xff:
        return xff.split(',')[0].strip()
    return (request.META.get('REMOTE_ADDR') or '').strip()


def _is_ip_allowed(whitelist: str, remote_ip: str) -> bool:
    if not whitelist or not whitelist.strip():
        return True
    if not remote_ip:
        return False
    tokens = [t.strip() for t in re.split(r'[,;\s]+', whitelist) if t.strip()]
    return remote_ip in tokens


def _verify_sepay_auth(request, setting, raw_body: bytes):
    mode = (setting.webhook_auth_mode or 'API_KEY').upper()
    secret = (setting.webhook_secret or '').strip()
    if not secret:
        return 503, False, 'Webhook secret not configured'

    auth_header = (request.META.get('HTTP_AUTHORIZATION') or '').strip()
    x_api_key = (request.META.get('HTTP_X_API_KEY') or '').strip()
    provided_key = ''
    if auth_header.lower().startswith('apikey '):
        provided_key = auth_header[7:].strip()
    elif auth_header.lower().startswith('bearer '):
        provided_key = auth_header[7:].strip()
    elif x_api_key:
        provided_key = x_api_key

    sig_header = (
        request.META.get('HTTP_X_SEPAY_SIGNATURE')
        or request.META.get('HTTP_X_SIGNATURE')
        or ''
    ).strip()
    if sig_header.lower().startswith('sha256='):
        sig_header = sig_header[7:].strip()

    key_ok = bool(provided_key) and hmac.compare_digest(provided_key, secret)
    expected_sig = hmac.new(secret.encode('utf-8'), raw_body, hashlib.sha256).hexdigest()
    sig_ok = bool(sig_header) and hmac.compare_digest(sig_header.lower(), expected_sig.lower())

    if mode == 'HMAC_SHA256':
        return (200, True, 'OK') if sig_ok else (401, False, 'Invalid HMAC signature')
    if mode == 'BOTH':
        return (200, True, 'OK') if (key_ok and sig_ok) else (401, False, 'API key and HMAC signature required')
    return (200, True, 'OK') if key_ok else (401, False, 'Invalid API key')


def compute_dedup_fingerprint(provider, account_number, transfer_type, amount_vnd, tx_date_raw, reference_code, content):
    def _norm(val):
        return re.sub(r'\s+', ' ', (val or '').strip()).upper()

    ref_or_content = _norm(reference_code) if (reference_code or '').strip() else _norm(content)
    raw = '|'.join([
        (provider or 'SEPAY').upper(),
        _norm(account_number),
        (transfer_type or 'in').lower(),
        str(max(0, int(amount_vnd or 0))),
        _norm(tx_date_raw),
        ref_or_content,
    ])
    return hashlib.sha256(raw.encode('utf-8')).hexdigest()


def _save_webhook_log(http_status, auth_mode, sig_valid, remote_ip, provider_tx_id, processing_status, error_msg, raw_body):
    try:
        preview = (raw_body or b'').decode('utf-8', errors='replace')[:1200]
        PaymentWebhookLog.objects.create(
            provider='SEPAY',
            http_status=http_status,
            auth_mode=(auth_mode or '')[:32],
            signature_valid=bool(sig_valid),
            remote_ip=(remote_ip or '')[:64],
            provider_tx_id=str(provider_tx_id or '')[:128],
            processing_status=(processing_status or '')[:48],
            error_message=(error_msg or '')[:1000],
            payload_preview=preview,
        )
    except Exception:
        pass


def _reconcile_incoming_tx(
    setting,
    provider_tx_id,
    gateway,
    account_number,
    amount_vnd,
    tx_date,
    reference_code,
    content,
    explicit_code='',
    raw_json='',
    source='SEPAY_WEBHOOK',
):
    """Shared deduplication & order matching engine for both SePay Webhook and API v2 Sync."""
    try:
        amount_vnd = int(amount_vnd or 0)
    except (ValueError, TypeError):
        amount_vnd = 0
    if amount_vnd <= 0:
        return 'INVALID_AMOUNT', ''

    fp = compute_dedup_fingerprint('SEPAY', account_number, 'in', amount_vnd, tx_date, reference_code, content)
    if PaymentTransaction.objects.filter(dedup_fingerprint=fp).exists():
        return 'DUPLICATE_IGNORED', ''

    prefix = re.sub(r'[^A-Za-z0-9]', '', (setting.payment_code_prefix or 'VCAR')).upper() or 'VCAR'
    combined_text = f'{explicit_code} {content} {reference_code}'.upper()
    match = re.search(rf'({re.escape(prefix)}[A-Z0-9]{{6,12}})', combined_text)
    matched_code = match.group(1) if match else ''

    now = timezone.now()
    with transaction.atomic():
        order = None
        if matched_code:
            order = (
                PaymentOrder.objects.select_for_update()
                .select_related('plan', 'user')
                .filter(payment_code=matched_code)
                .first()
            )

        tx = PaymentTransaction.objects.create(
            provider='SEPAY',
            provider_tx_id=str(provider_tx_id or '')[:128],
            dedup_fingerprint=fp,
            order=order,
            gateway=(gateway or '')[:64],
            account_number=(account_number or '')[:48],
            transfer_type='in',
            amount_vnd=amount_vnd,
            reference_code=(reference_code or '')[:128],
            content=(content or '')[:2000],
            transaction_date=(tx_date or '')[:64],
            raw_payload_json=(raw_json or '')[:4000],
            reconciled_at=now if order else None,
        )

        if source == 'SEPAY_WEBHOOK':
            setting.last_webhook_at = now
            setting.save(update_fields=['last_webhook_at'])

        if order is None:
            return 'UNMATCHED', matched_code
        if order.status in ('PAID', 'OVERPAID'):
            return 'ORDER_ALREADY_PAID', matched_code

        order.received_amount_vnd = int(order.received_amount_vnd or 0) + amount_vnd
        if provider_tx_id:
            order.provider_tx_id = str(provider_tx_id)[:128]
        order.save(update_fields=['received_amount_vnd', 'provider_tx_id', 'updated_at'])

        if order.received_amount_vnd >= order.expected_amount_vnd:
            if setting.auto_confirm_enabled:
                activate_membership_for_order(
                    order,
                    verified_by=None,
                    note=f'Auto-reconciled via {source} tx={tx.provider_tx_id or tx.reference_code} (+{format_vnd(amount_vnd)})',
                    provider_tx_id=str(provider_tx_id or ''),
                )
                return 'MATCHED_AND_ACTIVATED', matched_code
            order.status = 'PROOF_SUBMITTED'
            order.note = (f'{order.note}\n{source} received {format_vnd(amount_vnd)}, awaiting manual approval'.strip())[:2000]
            order.save(update_fields=['status', 'note', 'updated_at'])
            return 'MATCHED_PENDING_APPROVAL', matched_code

        order.status = 'UNDERPAID'
        order.note = (f'{order.note}\n{source} partial {format_vnd(amount_vnd)} ({format_vnd(order.received_amount_vnd)}/{format_vnd(order.expected_amount_vnd)})'.strip())[:2000]
        order.save(update_fields=['status', 'note', 'updated_at'])
        return 'UNDERPAID', matched_code


def process_sepay_webhook(request):
    """Process incoming SePay webhook safely with auth verification, dedup, and auto-reconciliation."""
    raw_body = request.body or b''
    remote_ip = _extract_client_ip(request)
    setting = get_payment_setting()
    auth_mode = setting.webhook_auth_mode or 'API_KEY'

    if not setting.sepay_enabled:
        _save_webhook_log(503, auth_mode, False, remote_ip, '', 'DISABLED', 'SePay webhook is disabled', raw_body)
        return 503, {'success': False, 'error': 'SePay webhook is disabled'}

    if not _is_ip_allowed(setting.webhook_ip_whitelist, remote_ip):
        _save_webhook_log(403, auth_mode, False, remote_ip, '', 'IP_FORBIDDEN', f'Blocked IP: {remote_ip}', raw_body)
        return 403, {'success': False, 'error': 'Forbidden IP'}

    auth_status, sig_valid, auth_msg = _verify_sepay_auth(request, setting, raw_body)
    if not sig_valid:
        _save_webhook_log(auth_status, auth_mode, False, remote_ip, '', 'AUTH_FAILED', auth_msg, raw_body)
        return auth_status, {'success': False, 'error': auth_msg}

    try:
        payload = json.loads(raw_body.decode('utf-8'))
    except Exception as exc:
        _save_webhook_log(400, auth_mode, True, remote_ip, '', 'INVALID_JSON', str(exc), raw_body)
        return 400, {'success': False, 'error': 'Invalid JSON payload'}

    provider_tx_id = str(payload.get('id') or '')
    transfer_type = str(payload.get('transferType') or 'in').lower()
    if transfer_type != 'in':
        _save_webhook_log(200, auth_mode, True, remote_ip, provider_tx_id, 'IGNORED_OUTGOING', '', raw_body)
        return 200, {'success': True, 'status': 'IGNORED_OUTGOING'}

    proc_status, matched_code = _reconcile_incoming_tx(
        setting=setting,
        provider_tx_id=provider_tx_id,
        gateway=str(payload.get('gateway') or ''),
        account_number=str(payload.get('accountNumber') or ''),
        amount_vnd=payload.get('transferAmount') or 0,
        tx_date=str(payload.get('transactionDate') or ''),
        reference_code=str(payload.get('referenceCode') or ''),
        content=str(payload.get('content') or payload.get('description') or ''),
        explicit_code=str(payload.get('code') or ''),
        raw_json=raw_body.decode('utf-8', errors='replace'),
        source='SEPAY_WEBHOOK',
    )
    _save_webhook_log(200, auth_mode, True, remote_ip, provider_tx_id, proc_status, '', raw_body)
    return 200, {'success': True, 'status': proc_status, 'payment_code': matched_code}


def sepay_test_connection(setting):
    """Test SePay API v2 connectivity via /v2/bank-accounts (mirrors mysteries' SePayProvider)."""
    import requests

    token = (setting.api_token or '').strip()
    if not token:
        return False, 'Chưa nhập API Token SePay.', []
    base = (setting.api_base_url or 'https://userapi.sepay.vn').rstrip('/')
    headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json'}
    try:
        resp = requests.get(f'{base}/v2/bank-accounts?per_page=100', headers=headers, timeout=10)
        if resp.status_code == 401:
            return False, 'SePay từ chối API Token (HTTP 401).', []
        if resp.status_code == 404:
            resp = requests.get(f'{base}/userapi/bankaccounts/list', headers=headers, timeout=10)
        resp.raise_for_status()
        data = resp.json()
        accounts = data.get('data') or data.get('bankaccounts') or []
        return True, f'Kết nối SePay thành công! Tìm thấy {len(accounts)} tài khoản ngân hàng.', accounts
    except Exception as exc:
        return False, f'Lỗi kết nối SePay API: {str(exc)[:200]}', []


def sync_sepay_transactions(setting, limit=50):
    """Actively pull recent incoming SePay API v2 transactions and reconcile via shared engine."""
    import requests

    token = (setting.api_token or '').strip()
    if not token:
        return {'ok': False, 'synced': 0, 'matched': 0, 'error': 'Chưa nhập API Token SePay.'}
    base = (setting.api_base_url or 'https://userapi.sepay.vn').rstrip('/')
    safe_limit = max(1, min(100, int(limit or 50)))
    headers = {'Authorization': f'Bearer {token}', 'Accept': 'application/json'}
    try:
        resp = requests.get(f'{base}/v2/transactions?per_page={safe_limit}', headers=headers, timeout=12)
        if resp.status_code == 404:
            resp = requests.get(f'{base}/userapi/transactions/list?limit={safe_limit}', headers=headers, timeout=12)
        resp.raise_for_status()
        data = resp.json()
        items = data.get('data') or data.get('transactions') or []
    except Exception as exc:
        return {'ok': False, 'synced': 0, 'matched': 0, 'error': str(exc)[:200]}

    synced = 0
    matched = 0
    for item in items:
        if not isinstance(item, dict):
            continue
        # Handle both SePay v2 (amount_in / transaction_content) and webhook-style fields
        t_type = str(item.get('transferType') or '').lower()
        amt_raw = item.get('amount_in')
        if amt_raw is None:
            if t_type == 'out':
                continue
            amt_raw = item.get('transferAmount') or 0
        try:
            amount_vnd = int(round(float(amt_raw)))
        except (ValueError, TypeError):
            amount_vnd = 0
        if amount_vnd <= 0:
            continue

        proc_status, _ = _reconcile_incoming_tx(
            setting=setting,
            provider_tx_id=str(item.get('id') or ''),
            gateway=str(item.get('bank_brand_name') or item.get('gateway') or ''),
            account_number=str(item.get('account_number') or item.get('accountNumber') or ''),
            amount_vnd=amount_vnd,
            tx_date=str(item.get('transaction_date') or item.get('transactionDate') or ''),
            reference_code=str(item.get('reference_number') or item.get('referenceCode') or ''),
            content=str(item.get('transaction_content') or item.get('content') or item.get('description') or ''),
            explicit_code=str(item.get('code') or ''),
            raw_json=json.dumps(item, ensure_ascii=False),
            source='SEPAY_SYNC',
        )
        synced += 1
        if proc_status in ('MATCHED_AND_ACTIVATED', 'MATCHED_PENDING_APPROVAL', 'UNDERPAID'):
            matched += 1
    return {'ok': True, 'synced': synced, 'matched': matched, 'error': ''}


def maybe_sync_sepay_for_order(order):
    """Rate-limited SePay API v2 sync (15s global cooldown) when user checks payment status."""
    if not order or order.status not in ('PENDING', 'PROOF_SUBMITTED', 'UNDERPAID'):
        return None
    setting = get_payment_setting()
    if not (setting.sepay_enabled and (setting.api_token or '').strip()):
        return None
    cache_key = 'arena_sepay_sync_cooldown'
    if not cache.add(cache_key, '1', timeout=15):
        return None
    return sync_sepay_transactions(setting, limit=30)
