# -*- coding: utf-8 -*-
"""
VCoderLog Assessment Bridge API for DMOJ Arena (Hardened).
Endpoints:
1. POST /api/v2/vcoderlog/candidate/register
   Creates a NEW Arena student account (never overwrites existing users/passwords).
   Requires either a valid X-VCoderLog-Bridge-Secret header (server-to-server)
   or an authenticated staff/superuser session passing CSRF verification.
2. GET /api/v2/vcoderlog/candidate/<username>/results
   Retrieves candidate's live contest scores for authorized bridge, staff, or owner.
"""

import hmac
import json
import logging
import os
import re

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import validate_password
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import JsonResponse
from django.middleware.csrf import CsrfViewMiddleware
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt

from judge.models import Contest, ContestParticipation, ContestProblem, Profile, Submission

logger = logging.getLogger('arena.security')

USERNAME_RE = re.compile(r'^[a-z0-9_.-]{3,30}$')
RESERVED_USERNAMES = frozenset({
    'admin', 'root', 'administrator', 'system', 'staff', 'superuser', 'moderator',
})
REGISTER_RATE_LIMIT = 20
REGISTER_RATE_WINDOW_SECONDS = 600


def _read_bridge_secret_from_file(path):
    if not path or not os.path.isfile(path):
        return ''
    try:
        with open(path, 'r', encoding='utf-8') as fh:
            for line in fh:
                raw = line.strip()
                if not raw or raw.startswith('#') or '=' not in raw:
                    continue
                k, v = raw.split('=', 1)
                if k.strip() == 'VCODERLOG_ASSESSMENT_BRIDGE_SECRET':
                    return v.strip().strip('"\'')
    except OSError:
        return ''
    return ''


def _get_bridge_secret():
    secret = (os.environ.get('VCODERLOG_ASSESSMENT_BRIDGE_SECRET') or '').strip()
    if secret:
        return secret
    secret = (getattr(settings, 'VCODERLOG_ASSESSMENT_BRIDGE_SECRET', '') or '').strip()
    if secret:
        return secret
    base_dir = getattr(settings, 'BASE_DIR', '')
    for env_path in (
        os.path.join(base_dir, '.assessment_bridge.env') if base_dir else '',
        '/home/tdao7/dmoj-judge/site/.assessment_bridge.env',
    ):
        if env_path:
            secret = _read_bridge_secret_from_file(env_path)
            if secret:
                return secret
    return ''


def _is_valid_bridge_request(request):
    configured = _get_bridge_secret()
    # Fail-closed when secret is missing or too short
    if not configured or len(configured) < 16:
        return False
    provided = (request.headers.get('X-VCoderLog-Bridge-Secret') or '').strip()
    if not provided:
        return False
    return hmac.compare_digest(configured.encode('utf-8'), provided.encode('utf-8'))


def _enforce_csrf(request):
    middleware = CsrfViewMiddleware(lambda r: None)
    return middleware.process_view(request, None, (), {})


def _extract_client_ip(request):
    cf_ip = (request.META.get('HTTP_CF_CONNECTING_IP') or '').strip()
    if cf_ip:
        return cf_ip
    xff = (request.META.get('HTTP_X_FORWARDED_FOR') or '').strip()
    if xff:
        return xff.split(',')[0].strip()
    return (request.META.get('REMOTE_ADDR') or 'unknown').strip()


def _is_rate_limited(cache_key, limit=REGISTER_RATE_LIMIT, window=REGISTER_RATE_WINDOW_SECONDS):
    try:
        current = cache.get(cache_key)
        if current is None:
            cache.set(cache_key, 1, window)
            return False
        if int(current) >= limit:
            return True
        try:
            cache.incr(cache_key)
        except ValueError:
            cache.set(cache_key, int(current) + 1, window)
        return False
    except Exception:
        return False


def _is_staff_user(user):
    return bool(user and user.is_authenticated and (user.is_staff or user.is_superuser))


@csrf_exempt
def register_candidate(request):
    if request.method != 'POST':
        return JsonResponse({'success': False, 'error': 'Method not allowed. Use POST.'}, status=405)

    is_bridge = _is_valid_bridge_request(request)
    client_ip = _extract_client_ip(request)

    if not is_bridge:
        csrf_failure = _enforce_csrf(request)
        if csrf_failure is not None:
            logger.warning('candidate_register_csrf_denied ip=%s', client_ip)
            return JsonResponse({'success': False, 'error': 'CSRF verification failed.'}, status=403)
        if not request.user.is_authenticated:
            logger.warning('candidate_register_unauth ip=%s', client_ip)
            return JsonResponse({'success': False, 'error': 'Authentication required.'}, status=401)
        if not _is_staff_user(request.user):
            logger.warning('candidate_register_forbidden ip=%s user=%s', client_ip, request.user.username)
            return JsonResponse({'success': False, 'error': 'Forbidden.'}, status=403)

    actor_label = 'bridge' if is_bridge else request.user.username
    rate_key = f'vc_cand_reg:{actor_label}:{client_ip}'
    if _is_rate_limited(rate_key):
        logger.warning('candidate_register_ratelimited actor=%s ip=%s', actor_label, client_ip)
        return JsonResponse({'success': False, 'error': 'Too many requests. Please try again later.'}, status=429)

    try:
        if (request.content_type or '').startswith('application/json'):
            payload = json.loads(request.body.decode('utf-8'))
            if not isinstance(payload, dict):
                return JsonResponse({'success': False, 'error': 'JSON body must be an object.'}, status=400)
        else:
            payload = request.POST.dict()
    except Exception:
        return JsonResponse({'success': False, 'error': 'Invalid request payload.'}, status=400)

    username = str(payload.get('username') or '').strip().lower()
    password = str(payload.get('password') or '')
    display_name = str(payload.get('display_name') or '').strip()
    email = str(payload.get('email') or '').strip().lower()
    contest_key = str(payload.get('contest_key') or '').strip()

    if not username or not USERNAME_RE.match(username):
        return JsonResponse(
            {'success': False, 'error': 'Username must be 3-30 characters of a-z, 0-9, ., _, or -.'},
            status=400,
        )
    if username in RESERVED_USERNAMES:
        return JsonResponse({'success': False, 'error': 'This username is reserved.'}, status=400)
    if not password:
        return JsonResponse({'success': False, 'error': 'password is required.'}, status=400)

    # Never overwrite existing accounts or passwords through this endpoint
    if User.objects.filter(username__iexact=username).exists():
        logger.warning('candidate_register_conflict actor=%s ip=%s username=%s', actor_label, client_ip, username)
        return JsonResponse({'success': False, 'error': 'Account already exists.'}, status=409)

    final_email = email or f'{username}@vcoderlog.edu.vn'
    candidate_user = User(username=username, email=final_email, first_name=display_name[:30])
    try:
        validate_password(password, user=candidate_user)
    except ValidationError as exc:
        return JsonResponse({'success': False, 'error': ' '.join(exc.messages)}, status=400)

    try:
        with transaction.atomic():
            if User.objects.filter(username__iexact=username).exists():
                return JsonResponse({'success': False, 'error': 'Account already exists.'}, status=409)

            user = User.objects.create_user(
                username=username,
                email=final_email,
                password=password,
                first_name=display_name[:30],
            )
            user.is_staff = False
            user.is_superuser = False
            user.is_active = True
            user.save(update_fields=['is_staff', 'is_superuser', 'is_active'])

            profile, _ = Profile.objects.get_or_create(
                user=user,
                defaults={'display_rank': 'user', 'timezone': 'Asia/Ho_Chi_Minh'},
            )
            if display_name:
                profile.username_display_override = display_name[:120]
                profile.save(update_fields=['username_display_override'])

            contest = None
            contest_registered = False
            if contest_key:
                contest = Contest.objects.filter(key=contest_key).first()
                if contest is not None:
                    ContestParticipation.objects.get_or_create(
                        contest=contest,
                        user=profile,
                        defaults={
                            'real_start': timezone.now(),
                            'cumtime': 0,
                        },
                    )
                    contest_registered = True

        logger.warning(
            'candidate_register_created actor=%s ip=%s username=%s contest=%s registered=%s',
            actor_label, client_ip, username, contest_key or '-', contest_registered,
        )
        return JsonResponse({
            'success': True,
            'message': 'Candidate account provisioned successfully.',
            'created': True,
            'username': username,
            'display_name': profile.display_name,
            'email': user.email,
            'contest_key': contest_key if contest_registered else '',
            'contest_name': contest.name if (contest and contest_registered) else '',
            'contest_registered': contest_registered,
            'contest_url': f'/contest/{contest_key}' if contest_registered else '',
            'login_url': '/accounts/login/',
        }, status=201)
    except Exception:
        logger.exception('candidate_register_error actor=%s ip=%s username=%s', actor_label, client_ip, username)
        return JsonResponse({'success': False, 'error': 'Failed to register candidate.'}, status=500)


def get_candidate_results(request, username):
    if request.method != 'GET':
        return JsonResponse({'success': False, 'error': 'Method not allowed. Use GET.'}, status=405)

    target_username = str(username or '').strip().lower()
    is_bridge = _is_valid_bridge_request(request)

    # Authenticate & authorize BEFORE any database lookup to eliminate username oracle
    if not is_bridge:
        if not request.user.is_authenticated:
            return JsonResponse({'success': False, 'error': 'Authentication required.'}, status=401)
        if not (_is_staff_user(request.user) or request.user.username.lower() == target_username):
            return JsonResponse({'success': False, 'error': 'Forbidden.'}, status=403)

    contest_key = str(request.GET.get('contest_key') or 'chuyentin90').strip()

    try:
        profile = Profile.objects.select_related('user').get(user__username__iexact=target_username)
    except Profile.DoesNotExist:
        return JsonResponse({'success': False, 'error': 'Result not found.'}, status=404)

    contest = Contest.objects.filter(key=contest_key).first()
    if not contest:
        return JsonResponse({'success': False, 'error': 'Result not found.'}, status=404)

    contest_problems = ContestProblem.objects.filter(contest=contest).select_related('problem').order_by('order')

    problem_results = {}
    total_earned_score = 0.0
    total_max_score = 0.0

    for cp in contest_problems:
        prob = cp.problem
        max_pts = float(cp.points or prob.points)
        total_max_score += max_pts

        subs = Submission.objects.filter(user=profile, problem=prob).order_by('-case_points', '-id')
        sub_count = subs.count()
        best_sub = subs.first()

        if best_sub:
            earned = float(best_sub.case_points if best_sub.case_points is not None else 0.0)
            verdict = best_sub.result
            sub_id = best_sub.id
            sub_time = best_sub.time
            sub_mem = best_sub.memory
            sub_lang = best_sub.language.key if best_sub.language else ''
            sub_date = best_sub.date.isoformat() if best_sub.date else ''
        else:
            earned = 0.0
            verdict = 'UNSUBMITTED'
            sub_id = None
            sub_time = None
            sub_mem = None
            sub_lang = None
            sub_date = None

        total_earned_score += earned

        problem_results[prob.code] = {
            'order': cp.order,
            'code': prob.code,
            'name': prob.name,
            'score': round(earned, 2),
            'max_score': max_pts,
            'verdict': verdict,
            'submissions_count': sub_count,
            'best_submission_id': sub_id,
            'time': sub_time,
            'memory': sub_mem,
            'language': sub_lang,
            'submitted_at': sub_date,
        }

    return JsonResponse({
        'success': True,
        'username': profile.user.username,
        'contest_key': contest.key,
        'contest_name': contest.name,
        'total_coding_score': round(total_earned_score, 2),
        'max_coding_score': round(total_max_score, 2),
        'problems': problem_results,
    })
