import datetime
import hashlib
import json
import secrets
from zoneinfo import ZoneInfo

from django.conf import settings
from django.db import transaction
from django.utils import timezone

VN_TZ = ZoneInfo('Asia/Ho_Chi_Minh')


def get_active_legal_config():
    from arena.models import LegalConfig
    cfg = LegalConfig.objects.filter(is_active=True).order_by('-effective_date', '-id').first()
    if cfg is not None:
        return cfg
    cfg, _ = LegalConfig.objects.get_or_create(
        policy_version='2026.1-ND356',
        defaults={
            'site_brand': 'VCoderLog Arena',
            'controller_name': 'VCoderLog Education Platform',
            'dpo_title': 'Data Protection Officer (DPO)',
            'contact_email': 'privacy@vcoderlog.com',
            'support_email': 'support@vcoderlog.com',
            'jurisdiction': 'Vietnam',
            'effective_date': datetime.date(2026, 1, 1),
            'dsar_sla_business_days': 2,
            'breach_notify_hours': 72,
            'is_active': True,
        },
    )
    return cfg


def get_client_ip(request):
    if request is None:
        return ''
    xff = request.META.get('HTTP_X_FORWARDED_FOR') or ''
    if xff:
        return xff.split(',')[0].strip()
    return (request.META.get('REMOTE_ADDR') or '').strip()


def hash_ip(request):
    ip = get_client_ip(request)
    if not ip:
        return ''
    salt = (getattr(settings, 'SECRET_KEY', 'vcoder') or 'vcoder')[:32]
    return hashlib.sha256(f'{salt}:{ip}'.encode('utf-8')).hexdigest()[:32]


def get_client_ua(request):
    if request is None:
        return ''
    return (request.META.get('HTTP_USER_AGENT') or '')[:250]


def add_business_days(start_dt, business_days=2):
    dt = timezone.localtime(start_dt, VN_TZ) if timezone.is_aware(start_dt) else timezone.make_aware(start_dt, VN_TZ)
    added = 0
    while added < max(1, int(business_days or 2)):
        dt += datetime.timedelta(days=1)
        if dt.weekday() < 5:  # Mon-Fri
            added += 1
    return dt


def has_valid_core_consent(user, cfg=None):
    if not user or not getattr(user, 'is_authenticated', False):
        return False
    if cfg is None:
        cfg = get_active_legal_config()
    try:
        priv = user.privacy_profile
    except Exception:
        priv = None
    return bool(
        priv is not None
        and priv.onboarding_completed
        and priv.accepted_policy_version == cfg.policy_version
    )


def get_or_create_privacy_profile(user):
    from arena.models import UserPrivacyProfile
    obj, _ = UserPrivacyProfile.objects.get_or_create(user=user)
    return obj


def record_consent(user, purpose, granted, request=None, source='web', policy_version=None):
    from arena.models import UserConsentRecord
    if policy_version is None:
        policy_version = get_active_legal_config().policy_version
    return UserConsentRecord.objects.create(
        user=user,
        user_identifier=user.username if user else 'anonymous',
        purpose=purpose,
        granted=bool(granted),
        policy_version=policy_version,
        source=source,
        ip_hash=hash_ip(request),
        user_agent=get_client_ua(request),
    )


def log_security_event(event_type, request=None, user=None, actor_username='', status='ok', metadata=None):
    from arena.models import SecurityAuditLog
    uname = actor_username or (user.username if user and getattr(user, 'username', None) else '')
    return SecurityAuditLog.objects.create(
        user=user if (user and getattr(user, 'pk', None)) else None,
        actor_username=uname[:150],
        event_type=event_type[:48],
        status=status[:20],
        ip_hash=hash_ip(request),
        user_agent=get_client_ua(request),
        metadata_json=json.dumps(metadata or {}, ensure_ascii=False),
    )


@transaction.atomic
def apply_consent_choices(
    user,
    *,
    age_group='adult_16_plus',
    school_affiliation='',
    display_nickname='',
    guardian_confirmed=False,
    guardian_contact_email='',
    allow_ai_processing=False,
    allow_learning_analytics=False,
    allow_public_leaderboard=True,
    allow_optional_comms=False,
    source='web',
    request=None,
    enforce_minor_defaults=True,
    accept_core_tos=True,
):
    cfg = get_active_legal_config()
    priv = get_or_create_privacy_profile(user)
    is_minor = age_group == 'under_16'

    if enforce_minor_defaults and is_minor:
        # Privacy-by-Default for <16 (Law 91/2025/QH15 & ND 356/2025): private by default unless explicitly verified/enabled later
        effective_public = False
    else:
        effective_public = bool(allow_public_leaderboard)

    priv.age_group = 'under_16' if is_minor else 'adult_16_plus'
    if display_nickname is not None:
        priv.display_nickname = display_nickname.strip()[:40]
    if school_affiliation is not None:
        priv.school_affiliation = school_affiliation.strip()[:120]

    priv.guardian_confirmed = bool(guardian_confirmed) if is_minor else False
    priv.guardian_contact_email = (guardian_contact_email or '').strip() if is_minor else ''
    if is_minor and priv.guardian_contact_email and not priv.guardian_verify_token:
        priv.guardian_verify_token = secrets.token_urlsafe(24)

    priv.allow_ai_processing = bool(allow_ai_processing)
    priv.allow_learning_analytics = bool(allow_learning_analytics)
    priv.allow_public_leaderboard = effective_public
    priv.allow_optional_comms = bool(allow_optional_comms)
    if accept_core_tos:
        priv.accepted_policy_version = cfg.policy_version
        priv.accepted_terms_at = timezone.now()
        priv.onboarding_completed = True
    priv.save()

    profile = getattr(user, 'profile', None)
    if profile is not None:
        updates = []
        if profile.is_unlisted != (not effective_public):
            profile.is_unlisted = not effective_public
            updates.append('is_unlisted')
        if priv.display_nickname and profile.username_display_override != priv.display_nickname:
            profile.username_display_override = priv.display_nickname
            updates.append('username_display_override')
        elif is_minor and not priv.display_nickname and profile.username_display_override:
            # Never auto-leak Google legal full name for minors
            profile.username_display_override = ''
            updates.append('username_display_override')
        if updates:
            profile.save(update_fields=updates)

    purposes = [
        ('ai_tutor_sensitive', bool(allow_ai_processing)),
        ('learning_analytics_sensitive', bool(allow_learning_analytics)),
        ('public_leaderboard', effective_public),
        ('optional_communications', bool(allow_optional_comms)),
    ]
    if accept_core_tos:
        purposes.insert(0, ('core_account_tos', True))
    if is_minor:
        purposes.append(('guardian_consent_under16', bool(guardian_confirmed)))
    for purpose, granted in purposes:
        record_consent(user, purpose, granted, request=request, source=source, policy_version=cfg.policy_version)

    log_security_event(
        'consent_recorded',
        request=request,
        user=user,
        status='ok',
        metadata={'source': source, 'policy_version': cfg.policy_version, 'age_group': priv.age_group},
    )
    return priv


def user_affiliation_label(profile_or_user, lang='vi'):
    if profile_or_user is None:
        return ''
    user_obj = getattr(profile_or_user, 'user', profile_or_user)
    profile_obj = getattr(user_obj, 'profile', profile_or_user if hasattr(profile_or_user, 'organizations') else None)

    if profile_obj is not None and hasattr(profile_obj, 'organizations'):
        first_org = profile_obj.organizations.first()
        if first_org is not None:
            return first_org.name

    try:
        priv = user_obj.privacy_profile
        if priv and priv.school_affiliation:
            return priv.school_affiliation
    except Exception:
        pass

    if user_obj is not None and hasattr(user_obj, 'groups'):
        if user_obj.groups.filter(name='VCoderLog Student').exists():
            return 'Học viên VCoderLog' if lang == 'vi' else 'VCoderLog Student'

    return 'Thành viên tự do' if lang == 'vi' else 'Independent Learner'


def export_user_personal_data(user):
    from arena.models import (
        AISenseiLog,
        DataSubjectRequest,
        SecurityAuditLog,
        UserConsentRecord,
        UserProblemNote,
        UserStreak,
    )
    cfg = get_active_legal_config()
    priv = get_or_create_privacy_profile(user)
    profile = getattr(user, 'profile', None)

    social_providers = []
    try:
        social_providers = list(user.social_auth.values('provider', 'uid'))
    except Exception:
        pass

    try:
        streak = profile.arena_streak if profile is not None else None
        if streak is not None:
            streak_data = {
                'current_streak': streak.current_streak,
                'longest_streak': streak.longest_streak,
                'last_ac_date': streak.last_ac_date.isoformat() if streak.last_ac_date else None,
                'total_xp': streak.total_xp,
                'battle_elo': streak.battle_elo,
            }
        else:
            streak_data = None
    except Exception:
        streak_data = None

    sensei_logs = []
    notes = []
    submissions = []
    if profile is not None:
        sensei_logs = [
            {
                'problem': log.problem.code,
                'mode': log.mode,
                'verdict': log.verdict,
                'language': log.language,
                'response_md': log.response_md,
                'created_at': log.created_at.isoformat(),
            }
            for log in AISenseiLog.objects.filter(profile=profile).select_related('problem').order_by('-created_at')[:200]
        ]
        notes = [
            {
                'problem': n.problem.code,
                'note_md': n.note_md,
                'is_bookmarked': n.is_bookmarked,
                'needs_review': n.needs_review,
                'updated_at': n.updated_at.isoformat(),
            }
            for n in UserProblemNote.objects.filter(profile=profile).select_related('problem')[:200]
        ]
        submissions = [
            {
                'id': s.id,
                'problem': s.problem.code,
                'result': s.result,
                'points': s.points,
                'date': s.date.isoformat(),
            }
            for s in profile.submission_set.select_related('problem').order_by('-date')[:200]
        ]

    consents = [
        {
            'purpose': c.purpose,
            'granted': c.granted,
            'policy_version': c.policy_version,
            'source': c.source,
            'recorded_at': c.recorded_at.isoformat(),
        }
        for c in UserConsentRecord.objects.filter(user=user).order_by('-recorded_at')[:200]
    ]
    dsars = [
        {
            'id': d.id,
            'request_type': d.request_type,
            'status': d.status,
            'sla_due_at': d.sla_due_at.isoformat(),
            'created_at': d.created_at.isoformat(),
            'resolved_at': d.resolved_at.isoformat() if d.resolved_at else None,
        }
        for d in DataSubjectRequest.objects.filter(user=user).order_by('-created_at')[:100]
    ]
    sec_logs = [
        {
            'event_type': s.event_type,
            'status': s.status,
            'created_at': s.created_at.isoformat(),
        }
        for s in SecurityAuditLog.objects.filter(user=user).order_by('-created_at')[:100]
    ]

    return {
        'exported_at': timezone.now().isoformat(),
        'legal_framework': 'Vietnam Law 91/2025/QH15 & Decree 356/2025/ND-CP',
        'policy_version': cfg.policy_version,
        'account': {
            'id': user.id,
            'username': user.username,
            'email': user.email,
            'first_name': user.first_name,
            'last_name': user.last_name,
            'date_joined': user.date_joined.isoformat(),
            'last_login': user.last_login.isoformat() if user.last_login else None,
            'social_auth': social_providers,
        },
        'judge_profile': {
            'display_name': profile.username_display_override if profile else '',
            'timezone': str(profile.timezone) if profile else '',
            'language': profile.language.key if (profile and profile.language) else '',
            'points': profile.points if profile else 0,
            'problem_count': profile.problem_count if profile else 0,
            'is_unlisted': profile.is_unlisted if profile else False,
            'is_totp_enabled': profile.is_totp_enabled if profile else False,
            'is_webauthn_enabled': profile.is_webauthn_enabled if profile else False,
            'organizations': list(profile.organizations.values_list('name', flat=True)) if profile else [],
        },
        'privacy_profile': {
            'age_group': priv.age_group,
            'display_nickname': priv.display_nickname,
            'school_affiliation': priv.school_affiliation,
            'guardian_confirmed': priv.guardian_confirmed,
            'guardian_contact_email': priv.guardian_contact_email,
            'guardian_verified': priv.guardian_verified,
            'allow_ai_processing': priv.allow_ai_processing,
            'allow_learning_analytics': priv.allow_learning_analytics,
            'allow_public_leaderboard': priv.allow_public_leaderboard,
            'allow_optional_comms': priv.allow_optional_comms,
            'accepted_policy_version': priv.accepted_policy_version,
            'accepted_terms_at': priv.accepted_terms_at.isoformat() if priv.accepted_terms_at else None,
        },
        'streak': streak_data,
        'consent_records': consents,
        'dsar_requests': dsars,
        'security_audit_logs': sec_logs,
        'ai_sensei_logs': sensei_logs,
        'problem_notes': notes,
        'recent_submissions': submissions,
    }


@transaction.atomic
def anonymize_and_erase_user(user, request=None):
    from django.contrib.sessions.models import Session
    from arena.models import AISenseiLog, DataSubjectRequest, UserConsentRecord, UserProblemNote

    uid = user.id
    old_email = user.email
    old_username = user.username
    now = timezone.now()

    log_security_event(
        'account_erased',
        request=request,
        user=None,
        actor_username=f'erased:{uid}',
        status='ok',
        metadata={'erased_user_id': uid},
    )

    priv = get_or_create_privacy_profile(user)
    priv.display_nickname = ''
    priv.school_affiliation = ''
    priv.guardian_confirmed = False
    priv.guardian_contact_email = ''
    priv.guardian_verified = False
    priv.guardian_verify_token = ''
    priv.allow_ai_processing = False
    priv.allow_learning_analytics = False
    priv.allow_public_leaderboard = False
    priv.allow_optional_comms = False
    priv.restriction_requested = True
    priv.erasure_requested_at = now
    priv.save()

    profile = getattr(user, 'profile', None)
    if profile is not None:
        AISenseiLog.objects.filter(profile=profile).delete()
        UserProblemNote.objects.filter(profile=profile).delete()
        try:
            profile.webauthn_credentials.all().delete()
        except Exception:
            pass
        profile.organizations.clear()
        profile.username_display_override = ''
        profile.about = ''
        profile.api_token = None
        profile.is_totp_enabled = False
        profile.totp_key = None
        profile.scratch_codes = None
        profile.is_webauthn_enabled = False
        profile.is_unlisted = True
        profile.save()

    try:
        user.social_auth.all().delete()
    except Exception:
        pass

    try:
        for s in Session.objects.filter(expire_date__gte=now):
            try:
                if str(s.get_decoded().get('_auth_user_id')) == str(uid):
                    s.delete()
            except Exception:
                continue
    except Exception:
        pass

    UserConsentRecord.objects.filter(user=user).update(user_identifier=f'erased:{uid}')
    DataSubjectRequest.objects.create(
        user=None,
        user_email_snapshot='',
        request_type='erasure',
        status='completed',
        details=f'Self-service erasure completed for anonymized account id={uid}',
        sla_due_at=now,
        resolution_note='Automated self-service anonymization & erasure completed under ND 356/2025.',
        resolved_at=now,
    )

    user.is_active = False
    user.username = f'deleted_{uid}'
    user.email = f'erased-{uid}@anonymized.invalid'
    user.first_name = ''
    user.last_name = ''
    user.set_unusable_password()
    user.save()
    return {'erased_id': uid, 'old_username': old_username, 'had_email': bool(old_email)}


def list_user_sessions(user, current_session_key=''):
    from django.contrib.sessions.models import Session
    now = timezone.now()
    rows = []
    for s in Session.objects.filter(expire_date__gte=now).order_by('-expire_date')[:200]:
        try:
            data = s.get_decoded()
        except Exception:
            continue
        if str(data.get('_auth_user_id')) == str(user.id):
            rows.append({
                'session_key': s.session_key,
                'key_preview': (s.session_key or '')[:8] + '...',
                'expire_date': s.expire_date,
                'is_current': bool(current_session_key and s.session_key == current_session_key),
                'two_fa_passed': bool(data.get('2fa_passed', False)),
            })
    rows.sort(key=lambda r: (not r['is_current'], r['expire_date']), reverse=False)
    return rows


def revoke_other_user_sessions(user, current_session_key=''):
    from django.contrib.sessions.models import Session
    now = timezone.now()
    revoked = 0
    for s in Session.objects.filter(expire_date__gte=now):
        if current_session_key and s.session_key == current_session_key:
            continue
        try:
            data = s.get_decoded()
        except Exception:
            continue
        if str(data.get('_auth_user_id')) == str(user.id):
            s.delete()
            revoked += 1
    return revoked
