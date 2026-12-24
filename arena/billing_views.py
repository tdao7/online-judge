"""Views for VCoderLog Arena Membership Upgrade, VietQR Checkout, Order History & SePay Webhook."""

import json

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from arena.billing import (
    create_payment_order,
    format_vnd,
    get_active_plans,
    get_payment_setting,
    get_user_active_membership,
    get_user_badge_info,
    get_user_sensei_daily_limit,
    maybe_sync_sepay_for_order,
    process_sepay_webhook,
)
from arena.models import MembershipPlan, PaymentOrder
from arena.vietqr import build_vietqr_payload, render_vietqr_png_bytes


def _lang_code(request):
    return getattr(request, 'LANGUAGE_CODE', 'vi') or 'vi'


def upgrade_pricing_view(request):
    lang = _lang_code(request)
    plans = get_active_plans(lang=lang)
    setting = get_payment_setting()
    active_membership = get_user_active_membership(request.user) if request.user.is_authenticated else None
    user_badge = get_user_badge_info(request.user, lang=lang) if request.user.is_authenticated else None
    sensei_limit = get_user_sensei_daily_limit(request.user) if request.user.is_authenticated else 20

    return render(request, 'arena/billing_upgrade.html', {
        'plans': plans,
        'payment_setting': setting,
        'active_membership': active_membership,
        'user_badge': user_badge,
        'sensei_limit': sensei_limit,
        'nav_tab': 'roadmap',
        'title': 'Ủng hộ & Đồng hành cùng VCoderLog Arena' if not lang.startswith('en') else 'Support VCoderLog Arena',
    })


@login_required
def billing_history_view(request):
    lang = _lang_code(request)
    active_membership = get_user_active_membership(request.user)
    user_badge = get_user_badge_info(request.user, lang=lang)
    sensei_limit = get_user_sensei_daily_limit(request.user)
    orders = list(
        PaymentOrder.objects.select_related('plan')
        .filter(user=request.user)
        .order_by('-created_at')[:30]
    )
    for o in orders:
        o.amount_formatted = format_vnd(o.expected_amount_vnd)
        o.received_formatted = format_vnd(o.received_amount_vnd)
    return render(request, 'arena/billing_history.html', {
        'active_membership': active_membership,
        'user_badge': user_badge,
        'sensei_limit': sensei_limit,
        'orders': orders,
        'plans': get_active_plans(lang=lang),
        'title': 'Đóng góp & Quyền lợi đồng hành' if not lang.startswith('en') else 'Contributions & Supporter Perks',
    })


@login_required
@require_POST
def create_checkout_view(request):
    plan_code = (request.POST.get('plan_code') or '').strip().upper()
    if not plan_code:
        try:
            body = json.loads(request.body.decode('utf-8') or '{}')
            plan_code = str(body.get('plan_code') or '').strip().upper()
        except Exception:
            plan_code = ''

    plan = MembershipPlan.objects.filter(code=plan_code, is_active=True).first()
    if plan is None:
        return JsonResponse({'error': 'Gói nâng cấp không tồn tại hoặc tạm ngưng.'}, status=404)

    order = create_payment_order(request.user, plan)
    checkout_url = reverse('arena_billing_checkout', args=[order.payment_code])
    is_ajax = (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in (request.headers.get('Accept') or '').lower()
    )
    if is_ajax:
        return JsonResponse({'payment_code': order.payment_code, 'checkout_url': checkout_url})
    return redirect(checkout_url)


def _get_accessible_order(request, payment_code):
    order = get_object_or_404(
        PaymentOrder.objects.select_related('plan', 'user'),
        payment_code=payment_code.upper(),
    )
    if order.user_id != request.user.id and not request.user.is_staff:
        raise Http404('Order not found')
    return order


@login_required
def checkout_detail_view(request, payment_code):
    lang = _lang_code(request)
    order = _get_accessible_order(request, payment_code)
    setting = get_payment_setting()

    if order.status == 'PENDING' and order.expires_at and order.expires_at <= timezone.now():
        order.status = 'EXPIRED'
        order.save(update_fields=['status', 'updated_at'])

    # Backfill QR payload if admin just configured bank account after order creation
    if not order.qr_payload and setting.account_number and order.status in ('PENDING', 'PROOF_SUBMITTED', 'UNDERPAID'):
        order.bank_bin = setting.bank_bin
        order.bank_name = setting.bank_name
        order.account_number = setting.account_number
        order.account_name = (setting.account_name or 'VCODERLOG').upper()
        order.qr_payload = build_vietqr_payload(
            order.bank_bin,
            order.account_number,
            order.expected_amount_vnd,
            order.payment_code,
        )
        order.save(update_fields=['bank_bin', 'bank_name', 'account_number', 'account_name', 'qr_payload', 'updated_at'])

    seconds_left = max(0, int((order.expires_at - timezone.now()).total_seconds())) if order.expires_at else 0
    order.amount_formatted = format_vnd(order.expected_amount_vnd)
    order.received_formatted = format_vnd(order.received_amount_vnd)
    return render(request, 'arena/billing_checkout.html', {
        'order': order,
        'payment_setting': setting,
        'seconds_left': seconds_left,
        'bank_configured': bool(order.account_number and order.qr_payload),
        'nav_tab': 'roadmap',
        'title': f'Ủng hộ qua VietQR • {order.payment_code}' if not lang.startswith('en') else f'Support via VietQR • {order.payment_code}',
    })


@login_required
@require_GET
def vietqr_image_view(request, payment_code):
    order = _get_accessible_order(request, payment_code)
    if not order.qr_payload:
        return HttpResponse('QR not configured', status=404, content_type='text/plain')
    try:
        size = int(request.GET.get('size', 360))
    except (ValueError, TypeError):
        size = 360
    png = render_vietqr_png_bytes(order.qr_payload, size_px=size)
    if not png:
        return HttpResponse('QR render failed', status=500, content_type='text/plain')
    resp = HttpResponse(png, content_type='image/png')
    disposition = 'attachment' if request.GET.get('download') in ('1', 'true') else 'inline'
    resp['Content-Disposition'] = f'{disposition}; filename="vietqr-{order.payment_code}.png"'
    resp['Cache-Control'] = 'no-store'
    return resp


@login_required
@require_GET
def order_status_api(request, payment_code):
    order = _get_accessible_order(request, payment_code)
    if request.GET.get('sync') in ('1', 'true') and order.status in ('PENDING', 'PROOF_SUBMITTED', 'UNDERPAID'):
        maybe_sync_sepay_for_order(order)
        order.refresh_from_db()
    if order.status == 'PENDING' and order.expires_at and order.expires_at <= timezone.now():
        order.status = 'EXPIRED'
        order.save(update_fields=['status', 'updated_at'])

    return JsonResponse({
        'payment_code': order.payment_code,
        'status': order.status,
        'plan_code': order.plan.code,
        'expected_amount_vnd': order.expected_amount_vnd,
        'received_amount_vnd': order.received_amount_vnd,
        'paid_at': order.paid_at.isoformat() if order.paid_at else None,
        'redirect_url': reverse('roadmap') if order.status in ('PAID', 'OVERPAID') else '',
        'billing_url': reverse('arena_billing'),
    })


@login_required
@require_POST
def submit_proof_note_api(request, payment_code):
    order = _get_accessible_order(request, payment_code)
    if order.status in ('PAID', 'OVERPAID'):
        return JsonResponse({'ok': True, 'status': order.status, 'message': 'Đơn hàng đã được xác nhận thanh toán.'})

    note = (request.POST.get('proof_note') or '').strip()
    if not note:
        try:
            body = json.loads(request.body.decode('utf-8') or '{}')
            note = str(body.get('proof_note') or '').strip()
        except Exception:
            note = ''

    order.proof_note = note[:255] or 'Đã chuyển khoản'
    if order.status in ('PENDING', 'EXPIRED'):
        order.status = 'PROOF_SUBMITTED'
    order.save(update_fields=['proof_note', 'status', 'updated_at'])
    return JsonResponse({
        'ok': True,
        'status': order.status,
        'message': 'Đã ghi nhận thông báo chuyển khoản! Hệ thống sẽ tự động kích hoạt ngay khi nhận được tiền (hoặc Admin duyệt trong ít phút).',
    })


@csrf_exempt
@require_POST
def sepay_webhook_view(request):
    status_code, payload = process_sepay_webhook(request)
    return JsonResponse(payload, status=status_code)
