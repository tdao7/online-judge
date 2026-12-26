from urllib.parse import quote

from django.conf import settings
from django.http import HttpResponseRedirect, JsonResponse
from django.urls import reverse

from arena.privacy import get_active_legal_config, has_valid_core_consent


class SecurityHeadersMiddleware:
    """Attach baseline HTTP security headers to all responses (including 403/404/500)."""

    CSP_POLICY = (
        "default-src 'self'; "
        "script-src 'self' 'unsafe-inline' 'unsafe-eval' "
        "https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://accounts.google.com https://static.cloudflareinsights.com; "
        "style-src 'self' 'unsafe-inline' "
        "https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.googleapis.com https://accounts.google.com; "
        "font-src 'self' data: https://cdn.jsdelivr.net https://cdnjs.cloudflare.com https://fonts.gstatic.com; "
        "img-src 'self' data: blob: https:; "
        "connect-src 'self' wss: https://accounts.google.com https://cloudflareinsights.com; "
        "frame-src 'self' https://accounts.google.com; "
        "frame-ancestors 'none'; "
        "base-uri 'self'; "
        "object-src 'none'"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault('X-Content-Type-Options', 'nosniff')
        response.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        response.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()')
        response.setdefault('X-Frame-Options', 'DENY')
        response.setdefault('Cross-Origin-Opener-Policy', 'same-origin-allow-popups')
        response.setdefault('Content-Security-Policy', self.CSP_POLICY)
        is_https = request.is_secure() or (request.META.get('HTTP_X_FORWARDED_PROTO') or '').lower() == 'https'
        if is_https:
            response.setdefault('Strict-Transport-Security', 'max-age=31536000; includeSubDomains; preload')
        return response


class PrivacyReconsentMiddleware:
    EXEMPT_PREFIXES = (
        '/privacy/',
        '/terms/',
        '/cookies/',
        '/arena/reconsent/',
        '/arena/guardian/',
        '/arena/privacy-center/',
        '/arena/api/payments/sepay/webhook/',
        '/i18n/setlang/',
        '/accounts/logout/',
        '/accounts/login/',
        '/accounts/2fa/',
        '/accounts/webauthn/',
        '/accounts/password/',
        '/admin/',
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            path = request.path or '/'
            static_url = settings.STATIC_URL or '/static/'
            media_url = getattr(settings, 'MEDIA_URL', '') or ''
            is_static = bool(static_url and static_url != '/' and path.startswith(static_url))
            is_media = bool(media_url and media_url != '/' and path.startswith(media_url))
            if (
                not is_static
                and not is_media
                and not any(path.startswith(p) for p in self.EXEMPT_PREFIXES)
            ):
                # Wait until 2FA finishes if enabled
                profile = getattr(request, 'profile', None) or getattr(request.user, 'profile', None)
                has_2fa = bool(profile and (profile.is_totp_enabled or profile.is_webauthn_enabled))
                if not (has_2fa and not request.session.get('2fa_passed', False)):
                    cfg = get_active_legal_config()
                    if not has_valid_core_consent(request.user, cfg):
                        reconsent_url = reverse('privacy_reconsent')
                        is_api_or_ajax = (
                            path.startswith('/api/')
                            or path.startswith('/arena/api/')
                            or request.headers.get('X-Requested-With') == 'XMLHttpRequest'
                            or 'application/json' in (request.headers.get('Accept') or '').lower()
                        )
                        if is_api_or_ajax:
                            return JsonResponse(
                                {
                                    'error': 'privacy_consent_required',
                                    'message': 'Personal data policy consent is required.',
                                    'reconsent_url': reconsent_url,
                                },
                                status=403,
                            )
                        return HttpResponseRedirect(f'{reconsent_url}?next={quote(request.get_full_path())}')

        return self.get_response(request)

from django.utils import translation


class GeoLocaleMiddleware:
    """
    Auto-detect UI language before Django LocaleMiddleware when the visitor has not
    explicitly chosen a language cookie:
      - Cloudflare CF-IPCountry == 'VN' -> 'vi'
      - Any other valid CF-IPCountry -> 'en'
      - Fallback (no CF-IPCountry): 'vi' if Accept-Language includes 'vi', else 'en'
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        lang_cookie_name = getattr(settings, 'LANGUAGE_COOKIE_NAME', 'django_language')
        if not request.COOKIES.get(lang_cookie_name):
            cf_country = (request.META.get('HTTP_CF_IPCOUNTRY') or '').strip().upper()
            if cf_country == 'VN':
                detected = 'vi'
            elif cf_country and len(cf_country) == 2 and cf_country not in ('XX', 'T1'):
                detected = 'en'
            else:
                accept = (request.META.get('HTTP_ACCEPT_LANGUAGE') or '').lower()
                detected = 'vi' if 'vi' in accept else 'en'
            request.META['HTTP_ACCEPT_LANGUAGE'] = detected
        return self.get_response(request)


class UserLocalePreferenceMiddleware:
    """
    Runs after AuthenticationMiddleware.
    If an authenticated user has saved an explicit preferred_ui_language on their account,
    apply it automatically across devices. Otherwise keep their active cookie/geo language.
    """
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            priv = getattr(request.user, 'privacy_profile', None)
            pref = (getattr(priv, 'preferred_ui_language', '') or '').strip().lower()
            if pref in ('vi', 'en'):
                translation.activate(pref)
                request.LANGUAGE_CODE = pref
        return self.get_response(request)
