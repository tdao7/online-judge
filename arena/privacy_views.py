import json
import re
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login, logout as auth_logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.validators import validate_email
from django.db import transaction
from django.http import Http404, HttpResponseForbidden, HttpResponseRedirect, JsonResponse
from django.shortcuts import render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from arena.models import DataSubjectRequest, SecurityAuditLog, UserConsentRecord, UserPrivacyProfile
from arena.privacy import (
    add_business_days,
    anonymize_and_erase_user,
    apply_consent_choices,
    export_user_personal_data,
    get_active_legal_config,
    get_or_create_privacy_profile,
    has_valid_core_consent,
    list_user_sessions,
    log_security_event,
    record_consent,
    revoke_other_user_sessions,
)
from arena.services import t
from judge.models import Language, Profile

USERNAME_RE = re.compile(r'^\w{3,30}$')


def _safe_next(request, candidate=None):
    url = candidate or request.GET.get('next') or request.POST.get('next') or '/'
    if url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        return url
    return '/'


def google_onboarding_view(request):
    pending = request.session.get('pending_google_signup')
    if not pending or not pending.get('email'):
        return HttpResponseRedirect(reverse('auth_login'))

    cfg = get_active_legal_config()
    languages = Language.objects.order_by('id')
    default_lang = (
        Language.objects.filter(key=getattr(settings, 'DEFAULT_USER_LANGUAGE', 'CPP20')).first()
        or Language.get_default_language()
    )

    errors = []
    form_data = {
        'username': pending.get('suggested_username', ''),
        'display_nickname': '',
        'school_affiliation': '',
        'language_id': str(default_lang.id if default_lang else ''),
        'age_group': 'adult_16_plus',
        'guardian_confirmed': False,
        'guardian_contact_email': '',
        'accept_legal_core': False,
        'allow_ai_processing': False,
        'allow_learning_analytics': False,
        'allow_public_leaderboard': True,
        'allow_optional_comms': False,
    }

    if request.method == 'POST':
        form_data = {
            'username': (request.POST.get('username') or '').strip(),
            'display_nickname': (request.POST.get('display_nickname') or '').strip(),
            'school_affiliation': (request.POST.get('school_affiliation') or '').strip(),
            'language_id': (request.POST.get('language_id') or '').strip(),
            'age_group': request.POST.get('age_group') or 'adult_16_plus',
            'guardian_confirmed': request.POST.get('guardian_confirmed') == 'on',
            'guardian_contact_email': (request.POST.get('guardian_contact_email') or '').strip(),
            'accept_legal_core': request.POST.get('accept_legal_core') == 'on',
            'allow_ai_processing': request.POST.get('allow_ai_processing') == 'on',
            'allow_learning_analytics': request.POST.get('allow_learning_analytics') == 'on',
            'allow_public_leaderboard': request.POST.get('allow_public_leaderboard') == 'on',
            'allow_optional_comms': request.POST.get('allow_optional_comms') == 'on',
        }

        uname = form_data['username']
        if not USERNAME_RE.match(uname):
            errors.append(t(
                'Tên đăng nhập dài 3–30 ký tự, chỉ gồm chữ cái, số hoặc dấu gạch dưới (_).',
                'Username must be 3–30 characters (letters, digits, underscores only).',
            ))
        elif User.objects.filter(username__iexact=uname).exists():
            errors.append(t('Tên đăng nhập này đã được sử dụng.', 'This username is already taken.'))

        if User.objects.filter(email__iexact=pending['email']).exists():
            errors.append(t('Email Google này đã có tài khoản trên hệ thống.', 'An account with this Google email already exists.'))

        if not form_data['accept_legal_core']:
            errors.append(t(
                'Bạn cần đồng ý với Điều khoản sử dụng và Chính sách bảo mật dữ liệu cá nhân cơ bản để tạo tài khoản.',
                'You must agree to the Terms of Service and Core Personal Data Policy to create an account.',
            ))

        is_minor = form_data['age_group'] == 'under_16'
        if is_minor:
            if not form_data['guardian_confirmed']:
                errors.append(t(
                    'Người dùng dưới 16 tuổi cần xác nhận có sự đồng ý của cha mẹ hoặc người giám hộ hợp pháp (Luật 91/2025 & NĐ 356/2025).',
                    'Learners under 16 must confirm parent or legal guardian consent.',
                ))
            if not form_data['guardian_contact_email']:
                errors.append(t(
                    'Vui lòng nhập email cha mẹ / người giám hộ để gửi liên kết xác nhận.',
                    'Please provide a parent/guardian email address for verification.',
                ))
            else:
                try:
                    validate_email(form_data['guardian_contact_email'])
                except ValidationError:
                    errors.append(t('Email người giám hộ không hợp lệ.', 'Invalid parent/guardian email address.'))

        if not errors:
            lang_obj = Language.objects.filter(id=form_data['language_id']).first() or default_lang
            with transaction.atomic():
                user = User.objects.create(
                    username=uname,
                    email=pending['email'],
                    first_name=(pending.get('given_name') or '')[:30],
                    last_name=(pending.get('family_name') or '')[:150],
                    is_active=True,
                )
                user.set_unusable_password()
                user.save()

                profile, _ = Profile.objects.get_or_create(
                    user=user,
                    defaults={
                        'language': lang_obj,
                        'timezone': getattr(settings, 'DEFAULT_USER_TIME_ZONE', 'Asia/Ho_Chi_Minh'),
                        'is_unlisted': is_minor or not form_data['allow_public_leaderboard'],
                    },
                )
                profile.language = lang_obj
                profile.save(update_fields=['language'])

                if pending.get('sub'):
                    try:
                        from social_django.models import UserSocialAuth
                        UserSocialAuth.objects.get_or_create(
                            provider='google-oauth2',
                            uid=pending['sub'],
                            defaults={'user': user, 'extra_data': {'email': pending['email']}},
                        )
                    except Exception:
                        pass

                priv = apply_consent_choices(
                    user,
                    age_group=form_data['age_group'],
                    school_affiliation=form_data['school_affiliation'],
                    display_nickname=form_data['display_nickname'],
                    guardian_confirmed=form_data['guardian_confirmed'],
                    guardian_contact_email=form_data['guardian_contact_email'],
                    allow_ai_processing=form_data['allow_ai_processing'],
                    allow_learning_analytics=form_data['allow_learning_analytics'],
                    allow_public_leaderboard=form_data['allow_public_leaderboard'],
                    allow_optional_comms=form_data['allow_optional_comms'],
                    source='google_onboarding',
                    request=request,
                    enforce_minor_defaults=True,
                )

            auth_login(request, user, backend='social_core.backends.google.GoogleOAuth2')
            log_security_event('onboarding_completed', request=request, user=user, metadata={'age_group': priv.age_group})
            next_url = _safe_next(request, pending.get('next_url'))
            request.session.pop('pending_google_signup', None)
            if is_minor and priv.guardian_verify_token:
                messages.info(
                    request,
                    t(
                        'Tài khoản đã được tạo ở chế độ bảo vệ mặc định cho học sinh dưới 16 tuổi. Hãy gửi liên kết xác minh cho phụ huynh tại Trung tâm Quyền riêng tư.',
                        'Account created with Privacy-by-Default for learners under 16. Please share the guardian verification link from Privacy Center.',
                    ),
                )
            return HttpResponseRedirect(next_url)

    return render(request, 'registration/google_onboarding.html', {
        'title': t('Hoàn tất hồ sơ & Đồng thuận dữ liệu', 'Complete Onboarding & Data Consent'),
        'pending': pending,
        'legal': cfg,
        'languages': languages,
        'form_data': form_data,
        'errors': errors,
    })


@login_required
def reconsent_view(request):
    cfg = get_active_legal_config()
    priv = get_or_create_privacy_profile(request.user)
    next_url = _safe_next(request)
    errors = []

    if request.method == 'POST':
        age_group = request.POST.get('age_group') or priv.age_group or 'adult_16_plus'
        school_affiliation = (request.POST.get('school_affiliation') or '').strip()
        display_nickname = (request.POST.get('display_nickname') or '').strip()
        guardian_confirmed = request.POST.get('guardian_confirmed') == 'on'
        guardian_contact_email = (request.POST.get('guardian_contact_email') or '').strip()
        accept_legal_core = request.POST.get('accept_legal_core') == 'on'
        allow_ai = request.POST.get('allow_ai_processing') == 'on'
        allow_analytics = request.POST.get('allow_learning_analytics') == 'on'
        allow_public = request.POST.get('allow_public_leaderboard') == 'on'
        allow_comms = request.POST.get('allow_optional_comms') == 'on'

        if not accept_legal_core:
            errors.append(t(
                'Vui lòng xác nhận đã đọc và đồng ý với Chính sách Bảo vệ Dữ liệu Cá nhân & Điều khoản sử dụng.',
                'Please confirm you agree to the Personal Data Protection Policy & Terms of Service.',
            ))
        if age_group == 'under_16':
            if not guardian_confirmed:
                errors.append(t(
                    'Người dùng dưới 16 tuổi cần xác nhận có sự đồng ý của cha mẹ / người giám hộ hợp pháp.',
                    'Learners under 16 must confirm parent/guardian consent.',
                ))
            if not guardian_contact_email:
                errors.append(t(
                    'Vui lòng nhập email người giám hộ hợp lệ.',
                    'Please provide a valid parent/guardian email address.',
                ))
            else:
                try:
                    validate_email(guardian_contact_email)
                except ValidationError:
                    errors.append(t('Email người giám hộ không hợp lệ.', 'Invalid parent/guardian email address.'))

        if not errors:
            apply_consent_choices(
                request.user,
                age_group=age_group,
                school_affiliation=school_affiliation,
                display_nickname=display_nickname,
                guardian_confirmed=guardian_confirmed,
                guardian_contact_email=guardian_contact_email,
                allow_ai_processing=allow_ai,
                allow_learning_analytics=allow_analytics,
                allow_public_leaderboard=allow_public,
                allow_optional_comms=allow_comms,
                source='reconsent',
                request=request,
                enforce_minor_defaults=(not priv.onboarding_completed),
            )
            log_security_event('reconsent_completed', request=request, user=request.user)
            return HttpResponseRedirect(next_url)

    return render(request, 'arena/reconsent.html', {
        'title': t('Cập nhật đồng thuận dữ liệu cá nhân', 'Update Personal Data Consent'),
        'legal': cfg,
        'priv': priv,
        'next': next_url,
        'errors': errors,
    })


def guardian_verify_view(request, token):
    priv = UserPrivacyProfile.objects.select_related('user').filter(guardian_verify_token=token).first()
    if priv is None:
        raise Http404()

    verified_now = False
    if request.method == 'POST' and not priv.guardian_verified:
        priv.guardian_confirmed = True
        priv.guardian_verified = True
        priv.guardian_verified_at = timezone.now()
        priv.save(update_fields=['guardian_confirmed', 'guardian_verified', 'guardian_verified_at'])
        record_consent(priv.user, 'guardian_consent_under16', True, request=request, source='guardian_verify')
        log_security_event('guardian_verified', request=request, user=priv.user)
        verified_now = True

    return render(request, 'arena/guardian_verify.html', {
        'title': t('Xác nhận đồng thuận của Phụ huynh / Người giám hộ', 'Parent / Guardian Consent Verification'),
        'priv': priv,
        'legal': get_active_legal_config(),
        'verified_now': verified_now,
    })


def privacy_policy_view(request):
    return render(request, 'arena/legal_privacy.html', {
        'title': t('Chính sách Bảo vệ Dữ liệu Cá nhân', 'Personal Data Protection Policy'),
        'legal': get_active_legal_config(),
        'erased': request.GET.get('erased') == '1',
    })


def terms_of_service_view(request):
    return render(request, 'arena/legal_terms.html', {
        'title': t('Điều khoản Sử dụng Nền tảng', 'Terms of Service'),
        'legal': get_active_legal_config(),
    })


def cookie_policy_view(request):
    return render(request, 'arena/legal_cookies.html', {
        'title': t('Chính sách Cookie & Phiên đăng nhập', 'Cookie & Session Policy'),
        'legal': get_active_legal_config(),
    })


@login_required
def privacy_center_view(request):
    cfg = get_active_legal_config()
    priv = get_or_create_privacy_profile(request.user)
    has_core_consent = has_valid_core_consent(request.user, cfg)
    errors = []

    if request.method == 'POST':
        action = request.POST.get('action') or 'update_preferences'
        if action == 'update_preferences':
            if not has_core_consent:
                errors.append(t(
                    'Bạn cần xác nhận Chính sách Bảo vệ Dữ liệu Cá nhân & Điều khoản sử dụng trước khi cập nhật tuỳ chọn tài khoản.',
                    'You must accept the Personal Data Policy & Terms of Service before updating account preferences.',
                ))
            else:
                age_group = request.POST.get('age_group') or priv.age_group
                school_affiliation = (request.POST.get('school_affiliation') or '').strip()
                display_nickname = (request.POST.get('display_nickname') or '').strip()
                guardian_email = (request.POST.get('guardian_contact_email') or '').strip()
                if guardian_email:
                    try:
                        validate_email(guardian_email)
                    except ValidationError:
                        errors.append(t('Email người giám hộ không hợp lệ.', 'Invalid parent/guardian email address.'))
                if not errors:
                    apply_consent_choices(
                        request.user,
                        age_group=age_group,
                        school_affiliation=school_affiliation,
                        display_nickname=display_nickname,
                        guardian_confirmed=priv.guardian_confirmed or (request.POST.get('guardian_confirmed') == 'on'),
                        guardian_contact_email=guardian_email or priv.guardian_contact_email,
                        allow_ai_processing=request.POST.get('allow_ai_processing') == 'on',
                        allow_learning_analytics=request.POST.get('allow_learning_analytics') == 'on',
                        allow_public_leaderboard=request.POST.get('allow_public_leaderboard') == 'on',
                        allow_optional_comms=request.POST.get('allow_optional_comms') == 'on',
                        source='privacy_center',
                        request=request,
                        enforce_minor_defaults=False,
                        accept_core_tos=False,
                    )
                    messages.success(request, t('Đã cập nhật tuỳ chọn quyền riêng tư và ghi nhận nhật ký đồng thuận.', 'Privacy preferences updated and consent log recorded.'))
                    return HttpResponseRedirect(reverse('privacy_center'))

    consent_logs = UserConsentRecord.objects.filter(user=request.user).order_by('-recorded_at')[:30]
    dsars = DataSubjectRequest.objects.filter(user=request.user).order_by('-created_at')[:20]
    guardian_verify_url = (
        request.build_absolute_uri(reverse('guardian_verify', args=[priv.guardian_verify_token]))
        if (priv.age_group == 'under_16' and priv.guardian_verify_token)
        else ''
    )

    return render(request, 'arena/privacy_center.html', {
        'title': t('Trung tâm Quyền riêng tư & Dữ liệu cá nhân', 'Privacy & Personal Data Center'),
        'legal': cfg,
        'priv': priv,
        'has_core_consent': has_core_consent,
        'consent_logs': consent_logs,
        'dsars': dsars,
        'guardian_verify_url': guardian_verify_url,
        'errors': errors,
    })


@login_required
def privacy_export_view(request):
    cfg = get_active_legal_config()
    now = timezone.now()
    payload = export_user_personal_data(request.user)
    DataSubjectRequest.objects.create(
        user=request.user,
        user_email_snapshot=request.user.email or '',
        request_type='access',
        status='completed',
        details='Automated self-service JSON data portability export.',
        sla_due_at=add_business_days(now, cfg.dsar_sla_business_days),
        resolution_note='Fulfilled immediately via self-service export.',
        resolved_at=now,
    )
    log_security_event('data_exported', request=request, user=request.user)
    resp = JsonResponse(payload, json_dumps_params={'ensure_ascii': False, 'indent': 2})
    safe_name = re.sub(r'[^\w.-]+', '_', request.user.username)
    resp['Content-Disposition'] = f'attachment; filename="vcoderlog-personal-data-{safe_name}.json"'
    return resp


@require_POST
@login_required
def privacy_dsar_submit_view(request):
    cfg = get_active_legal_config()
    req_type = request.POST.get('request_type') or 'access'
    valid_types = {k for k, _ in DataSubjectRequest.REQUEST_TYPE_CHOICES}
    if req_type not in valid_types:
        req_type = 'access'
    details = (request.POST.get('details') or '').strip()[:1500]
    now = timezone.now()
    due_at = add_business_days(now, cfg.dsar_sla_business_days)
    priv = get_or_create_privacy_profile(request.user)

    status_val = 'pending'
    resolution_note = ''
    resolved_at = None

    if req_type == 'withdraw':
        priv.allow_ai_processing = False
        priv.allow_learning_analytics = False
        priv.allow_optional_comms = False
        priv.save(update_fields=['allow_ai_processing', 'allow_learning_analytics', 'allow_optional_comms'])
        record_consent(request.user, 'ai_tutor_sensitive', False, request=request, source='dsar_withdraw')
        record_consent(request.user, 'learning_analytics_sensitive', False, request=request, source='dsar_withdraw')
        record_consent(request.user, 'optional_communications', False, request=request, source='dsar_withdraw')
        status_val = 'completed'
        resolution_note = 'Withdrew optional & sensitive consents immediately.'
        resolved_at = now
    elif req_type == 'restrict':
        priv.restriction_requested = True
        priv.restriction_note = details[:250] or 'User requested processing restriction.'
        priv.allow_ai_processing = False
        priv.allow_learning_analytics = False
        priv.allow_public_leaderboard = False
        priv.save()
        if hasattr(request.user, 'profile'):
            request.user.profile.is_unlisted = True
            request.user.profile.save(update_fields=['is_unlisted'])
        status_val = 'completed'
        resolution_note = 'Restricted optional/sensitive processing and unlisted public ranking.'
        resolved_at = now

    dsar = DataSubjectRequest.objects.create(
        user=request.user,
        user_email_snapshot=request.user.email or '',
        request_type=req_type,
        status=status_val,
        details=details,
        sla_due_at=due_at,
        resolution_note=resolution_note,
        resolved_at=resolved_at,
    )
    log_security_event('dsar_submitted', request=request, user=request.user, metadata={'dsar_id': dsar.id, 'type': req_type})
    messages.success(
        request,
        t(
            f'Đã ghi nhận yêu cầu #{dsar.id}. Thời hạn phản hồi tối đa theo NĐ 356/2025: {cfg.dsar_sla_business_days} ngày làm việc.',
            f'Request #{dsar.id} recorded. Maximum SLA under ND 356/2025: {cfg.dsar_sla_business_days} business days.',
        ),
    )
    return HttpResponseRedirect(reverse('privacy_center'))


@require_POST
@login_required
def privacy_delete_account_view(request):
    confirm_username = (request.POST.get('confirm_username') or '').strip()
    if confirm_username != request.user.username:
        messages.error(
            request,
            t(
                'Tên đăng nhập xác nhận không khớp. Tài khoản chưa bị xoá.',
                'Confirmation username did not match. Account was not deleted.',
            ),
        )
        return HttpResponseRedirect(reverse('privacy_center'))

    user = request.user
    auth_logout(request)
    anonymize_and_erase_user(user, request=request)
    return HttpResponseRedirect(reverse('privacy_policy') + '?erased=1')


@login_required
def security_center_view(request):
    user = request.user
    profile = getattr(user, 'profile', None)
    google_links = []
    try:
        google_links = list(user.social_auth.filter(provider='google-oauth2'))
    except Exception:
        pass
    webauthn_creds = []
    if profile is not None:
        try:
            webauthn_creds = list(profile.webauthn_credentials.all())
        except Exception:
            pass
    current_key = request.session.session_key or ''
    sessions = list_user_sessions(user, current_session_key=current_key)
    audit_logs = SecurityAuditLog.objects.filter(user=user).order_by('-created_at')[:25]
    scratch_count = 0
    if profile and profile.scratch_codes:
        try:
            scratch_count = len(json.loads(profile.scratch_codes))
        except Exception:
            scratch_count = 0

    return render(request, 'arena/security_center.html', {
        'title': t('Trung tâm Bảo mật & Xác thực Quốc tế', 'International Security & Auth Center'),
        'legal': get_active_legal_config(),
        'profile': profile,
        'has_password': user.has_usable_password(),
        'google_links': google_links,
        'webauthn_enabled_setting': bool(getattr(settings, 'WEBAUTHN_RP_ID', None)),
        'webauthn_rp_id': getattr(settings, 'WEBAUTHN_RP_ID', ''),
        'webauthn_creds': webauthn_creds,
        'scratch_count': scratch_count,
        'sessions': sessions,
        'audit_logs': audit_logs,
        'google_client_id': getattr(settings, 'SOCIAL_AUTH_GOOGLE_OAUTH2_KEY', ''),
    })


@require_POST
@login_required
def security_revoke_sessions_view(request):
    revoked = revoke_other_user_sessions(request.user, current_session_key=request.session.session_key or '')
    log_security_event('session_revoked', request=request, user=request.user, metadata={'revoked_count': revoked})
    messages.success(
        request,
        t(
            f'Đã đăng xuất {revoked} phiên hoạt động trên thiết bị khác.',
            f'Signed out {revoked} other active session(s).',
        ),
    )
    return HttpResponseRedirect(reverse('security_center'))


@require_POST
@login_required
def security_set_password_view(request):
    pw1 = request.POST.get('new_password1') or ''
    pw2 = request.POST.get('new_password2') or ''
    if pw1 != pw2:
        messages.error(request, t('Mật khẩu xác nhận không khớp.', 'Password confirmation does not match.'))
        return HttpResponseRedirect(reverse('security_center'))
    try:
        validate_password(pw1, user=request.user)
    except ValidationError as exc:
        messages.error(request, ' '.join(exc.messages))
        return HttpResponseRedirect(reverse('security_center'))

    request.user.set_password(pw1)
    request.user.save()
    update_session_auth_hash(request, request.user)
    log_security_event('password_set', request=request, user=request.user)
    messages.success(request, t('Đã thiết lập mật khẩu đăng nhập nội bộ thành công.', 'Local password updated successfully.'))
    return HttpResponseRedirect(reverse('security_center'))


@require_POST
@login_required
def security_disconnect_google_view(request):
    if not request.user.has_usable_password():
        messages.error(
            request,
            t(
                'Vui lòng thiết lập mật khẩu đăng nhập nội bộ trước khi ngắt liên kết Google.',
                'Please set a local password before disconnecting Google Sign-In.',
            ),
        )
        return HttpResponseRedirect(reverse('security_center'))
    deleted, _ = request.user.social_auth.filter(provider='google-oauth2').delete()
    log_security_event('google_disconnected', request=request, user=request.user, metadata={'deleted': deleted})
    messages.success(request, t('Đã ngắt liên kết tài khoản Google khỏi hồ sơ.', 'Disconnected Google account link.'))
    return HttpResponseRedirect(reverse('security_center'))


def custom_set_language_view(request):
    from django.views.i18n import set_language as django_set_language
    resp = django_set_language(request)
    lang = (request.POST.get('language') or request.GET.get('language') or '').strip().lower()
    if lang in ('vi', 'en') and request.user.is_authenticated:
        priv = get_or_create_privacy_profile(request.user)
        if priv.preferred_ui_language != lang:
            priv.preferred_ui_language = lang
            priv.save(update_fields=['preferred_ui_language'])
    return resp
