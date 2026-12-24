from urllib.parse import quote

from django.conf import settings
from django.http import HttpResponseRedirect
from django.urls import reverse

from arena.privacy import get_active_legal_config


class PrivacyReconsentMiddleware:
    EXEMPT_PREFIXES = (
        '/privacy/',
        '/terms/',
        '/cookies/',
        '/arena/reconsent/',
        '/arena/guardian/',
        '/arena/privacy-center/',
        '/accounts/logout/',
        '/accounts/login/',
        '/accounts/2fa/',
        '/accounts/webauthn/',
        '/accounts/password/',
        '/admin/',
        '/api/',
        '/widgets/',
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
                and request.headers.get('X-Requested-With') != 'XMLHttpRequest'
            ):
                # Wait until 2FA finishes if enabled
                profile = getattr(request, 'profile', None) or getattr(request.user, 'profile', None)
                has_2fa = bool(profile and (profile.is_totp_enabled or profile.is_webauthn_enabled))
                if not (has_2fa and not request.session.get('2fa_passed', False)):
                    cfg = get_active_legal_config()
                    priv = getattr(request.user, 'privacy_profile', None)
                    needs_reconsent = (
                        priv is None
                        or not priv.onboarding_completed
                        or priv.accepted_policy_version != cfg.policy_version
                    )
                    if needs_reconsent:
                        reconsent_url = reverse('privacy_reconsent')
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
