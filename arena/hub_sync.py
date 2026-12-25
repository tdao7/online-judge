# -*- coding: utf-8 -*-
"""
Non-blocking revenue synchronization from VCoderLog Arena to VCoderLog Hub.
Uses Canonical v2 HMAC-SHA256 signing with timestamp and replay nonce.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import threading
import time
import urllib.error
import urllib.request
import uuid
from typing import Any

from django.conf import settings
from django.utils import timezone

logger = logging.getLogger(__name__)

DEFAULT_ENV_PATH = os.path.join(getattr(settings, 'BASE_DIR', os.path.dirname(os.path.dirname(__file__))), '.hub_revenue.env')


def _read_env_file(path: str = DEFAULT_ENV_PATH) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path or not os.path.isfile(path):
        return values
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            for line in fh:
                raw = line.strip()
                if not raw or raw.startswith('#') or '=' not in raw:
                    continue
                k, v = raw.split('=', 1)
                values[k.strip()] = v.strip().strip('"\'')
    except OSError as exc:
        logger.warning('Could not read Hub revenue env file %s: %s', path, exc)
    return values


def get_hub_revenue_config() -> dict[str, str]:
    file_env = _read_env_file()
    base_url = (os.environ.get('HUB_REVENUE_URL') or file_env.get('HUB_REVENUE_URL') or 'https://hub.vcoderlog.com').strip().rstrip('/')
    api_key = (os.environ.get('HUB_REVENUE_API_KEY') or file_env.get('HUB_REVENUE_API_KEY') or '').strip()
    hmac_secret = (os.environ.get('HUB_REVENUE_HMAC_SECRET') or file_env.get('HUB_REVENUE_HMAC_SECRET') or '').strip()
    system_code = (os.environ.get('HUB_REVENUE_SYSTEM_CODE') or file_env.get('HUB_REVENUE_SYSTEM_CODE') or 'VCODERLOG-ARENA').strip().upper()
    return {
        'base_url': base_url,
        'api_key': api_key,
        'hmac_secret': hmac_secret,
        'system_code': system_code,
    }


def is_configured() -> bool:
    cfg = get_hub_revenue_config()
    return bool(cfg['base_url'] and cfg['api_key'] and cfg['hmac_secret'])


def send_signed_request(
    method: str,
    path_with_query: str,
    payload: dict[str, Any] | None = None,
    timeout: int = 12,
) -> tuple[int, dict[str, Any]]:
    cfg = get_hub_revenue_config()
    if not (cfg['api_key'] and cfg['hmac_secret']):
        return 0, {'ok': False, 'error': 'HUB_REVENUE_NOT_CONFIGURED'}

    method_upper = method.upper()
    if not path_with_query.startswith('/'):
        path_with_query = '/' + path_with_query
    canonical_path = path_with_query.split('?', 1)[0]

    body_bytes = b''
    if payload is not None:
        body_bytes = json.dumps(payload, ensure_ascii=False, separators=(',', ':')).encode('utf-8')

    ts = str(int(time.time()))
    nonce = uuid.uuid4().hex
    body_hash = hashlib.sha256(body_bytes).hexdigest()
    canonical_msg = f'{method_upper}\n{canonical_path}\n{ts}\n{nonce}\n{body_hash}'.encode('utf-8')
    signature = hmac.new(cfg['hmac_secret'].encode('utf-8'), canonical_msg, hashlib.sha256).hexdigest()

    headers = {
        'User-Agent': 'VCoderLog-Arena-Sync/1.0',
        'Accept': 'application/json',
        'X-SaaS-API-Key': cfg['api_key'],
        'X-SaaS-Timestamp': ts,
        'X-SaaS-Nonce': nonce,
        'X-SaaS-Signature': signature,
    }
    if payload is not None:
        headers['Content-Type'] = 'application/json'

    url = f"{cfg['base_url']}{path_with_query}"
    req = urllib.request.Request(
        url,
        data=body_bytes if payload is not None else None,
        headers=headers,
        method=method_upper,
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode('utf-8')
            return resp.status, json.loads(raw)
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode('utf-8', errors='ignore')
        try:
            return exc.code, json.loads(raw)
        except Exception:
            return exc.code, {'ok': False, 'error': f'HTTP_{exc.code}', 'message': raw[:300]}
    except Exception as exc:
        return 500, {'ok': False, 'error': 'NETWORK_ERROR', 'message': str(exc)[:300]}


def build_order_event(order, membership=None) -> dict[str, Any]:
    cfg = get_hub_revenue_config()
    plan = order.plan
    user = order.user
    paid_dt = order.paid_at or timezone.now()
    tx_date = paid_dt.date().isoformat()
    amount_vnd = int(order.received_amount_vnd or order.expected_amount_vnd or 0)

    customer_name = (user.get_full_name() or user.username or '').strip()
    customer_email = (getattr(user, 'email', '') or '').strip().lower()

    payload: dict[str, Any] = {
        'saas_system': cfg['system_code'],
        'external_tx_id': order.provider_tx_id or f'ARENA-{order.payment_code}',
        'transaction_date': tx_date,
        'currency': 'VND',
        'gross_amount': amount_vnd,
        'discount_amount': 0,
        'tax_amount': 0,
        'gateway_fee': 0,
        'product_category': 'Subscription',
        'plan_or_product_code': f'ARENA-{plan.code}',
        'plan_or_product_name': plan.name,
        'customer_name': customer_name,
        'customer_email': customer_email,
        'external_customer_id': f'arena-user-{user.pk}',
        'payment_gateway': 'SePay' if order.provider_tx_id else 'Bank Transfer',
        'payment_reference': order.payment_code,
        'acquisition_channel': 'Arena Web',
        'auto_post_to_erp': True,
    }
    if membership is not None:
        if getattr(membership, 'started_at', None):
            payload['service_start_date'] = membership.started_at.date().isoformat()
        if getattr(membership, 'expires_at', None):
            payload['service_end_date'] = membership.expires_at.date().isoformat()
    return payload


def sync_order_now(order_id: int) -> tuple[bool, int, dict[str, Any]]:
    from arena.models import PaymentOrder, UserMembership

    if not is_configured():
        logger.info('Hub revenue sync skipped (not configured) for order_id=%s', order_id)
        return False, 0, {'ok': False, 'error': 'HUB_REVENUE_NOT_CONFIGURED'}

    order = PaymentOrder.objects.select_related('plan', 'user').filter(pk=order_id).first()
    if order is None:
        return False, 404, {'ok': False, 'error': 'ORDER_NOT_FOUND'}
    if order.status not in ('PAID', 'OVERPAID'):
        return False, 400, {'ok': False, 'error': f'ORDER_NOT_PAID:{order.status}'}

    membership = UserMembership.objects.filter(source_order=order).first()
    payload = build_order_event(order, membership=membership)
    status, resp = send_signed_request('POST', '/api/revenue/events', payload=payload)
    ok = 200 <= status < 300 and resp.get('ok', True) is not False
    if ok:
        logger.info('Synced Arena order %s to Hub (HTTP %s)', order.payment_code, status)
    else:
        logger.warning('Failed to sync Arena order %s to Hub (HTTP %s): %s', order.payment_code, status, resp)
    return ok, status, resp


def enqueue_order_sync(order_id: int) -> None:
    """Dispatch non-blocking background thread to push a paid order to Hub."""
    if not is_configured():
        return

    def _worker():
        try:
            sync_order_now(order_id)
        except Exception as exc:
            logger.exception('Unexpected error syncing Arena order_id=%s to Hub: %s', order_id, exc)

    t = threading.Thread(target=_worker, name=f'hub-sync-{order_id}', daemon=True)
    t.start()


def check_connection() -> tuple[bool, int, dict[str, Any]]:
    if not is_configured():
        return False, 0, {'ok': False, 'error': 'HUB_REVENUE_NOT_CONFIGURED'}
    status, resp = send_signed_request('GET', '/api/revenue/events?limit=1')
    ok = status == 200 and resp.get('ok', True) is not False
    return ok, status, resp
