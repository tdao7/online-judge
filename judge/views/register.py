# coding=utf-8
from django import forms
from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.password_validation import get_default_password_validators
from django.forms import ChoiceField, ModelChoiceField
from django.shortcuts import render
from django.utils.translation import gettext, gettext_lazy as _, ngettext
from registration.backends.default.views import (ActivationView as OldActivationView,
                                                 RegistrationView as OldRegistrationView)
from registration.forms import RegistrationForm
from sortedm2m.forms import SortedMultipleChoiceField

from judge.models import Language, Organization, Profile, TIMEZONE
from judge.utils.mail import validate_email_domain
from judge.utils.recaptcha import ReCaptchaField, ReCaptchaWidget
from judge.utils.subscription import Subscription, newsletter_id
from judge.widgets import Select2MultipleWidget, Select2Widget


class CustomRegistrationForm(RegistrationForm):
    username = forms.RegexField(regex=r'^\w+$', max_length=30, label=_('Username'),
                                error_messages={'invalid': _('A username must contain letters, '
                                                             'numbers, or underscores.')})
    timezone = ChoiceField(label=_('Timezone'), choices=TIMEZONE,
                           widget=Select2Widget(attrs={'style': 'width:100%'}))
    language = ModelChoiceField(queryset=Language.objects.all(), label=_('Preferred language'), empty_label=None,
                                widget=Select2Widget(attrs={'style': 'width:100%'}))
    organizations = SortedMultipleChoiceField(queryset=Organization.objects.filter(is_open=True),
                                              label=_('Organizations'), required=False,
                                              widget=Select2MultipleWidget(attrs={'style': 'width:100%'}))

    if newsletter_id is not None:
        newsletter = forms.BooleanField(label=_('Subscribe to newsletter?'), initial=True, required=False)

    age_group = ChoiceField(
        label=_('Age group'),
        choices=[('adult_16_plus', 'Từ 16 tuổi trở lên / 16 or older'), ('under_16', 'Dưới 16 tuổi / Under 16')],
        initial='adult_16_plus',
        required=True,
    )
    display_nickname = forms.CharField(label=_('Display nickname'), max_length=40, required=False, widget=forms.TextInput(attrs={'placeholder': 'VD: coder_hsg2026'}))
    school_affiliation = forms.CharField(label=_('School / Club'), max_length=120, required=False, widget=forms.TextInput(attrs={'placeholder': 'VD: THPT Chuyên...'}))
    guardian_confirmed = forms.BooleanField(label=_('Guardian consent confirmed'), required=False)
    guardian_contact_email = forms.EmailField(label=_('Parent / Guardian email'), required=False, widget=forms.EmailInput(attrs={'placeholder': 'phuhuynh@example.com'}))
    accept_legal_core = forms.BooleanField(label=_('Accept Terms & Privacy Policy'), required=True)
    allow_ai_processing = forms.BooleanField(label=_('Allow AI Sensei processing'), required=False, initial=False)
    allow_learning_analytics = forms.BooleanField(label=_('Allow learning analytics'), required=False, initial=False)
    allow_public_leaderboard = forms.BooleanField(label=_('Show on public leaderboard'), required=False, initial=True)
    allow_optional_comms = forms.BooleanField(label=_('Optional event communications'), required=False, initial=False)

    if ReCaptchaField is not None:
        captcha = ReCaptchaField(widget=ReCaptchaWidget())

    def clean(self):
        cleaned = super().clean()
        if cleaned.get('age_group') == 'under_16':
            if not cleaned.get('guardian_confirmed'):
                self.add_error('guardian_confirmed', _('Learners under 16 require parent/guardian confirmation.'))
            if not cleaned.get('guardian_contact_email'):
                self.add_error('guardian_contact_email', _('Parent/guardian email is required for users under 16.'))
        return cleaned

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _ph = {
            'username': 'coder_2026',
            'email': 'you@example.com',
            'password1': '••••••••',
            'password2': '••••••••',
        }
        for fname, ph in _ph.items():
            if fname in self.fields:
                self.fields[fname].widget.attrs.setdefault('placeholder', ph)

    def clean_email(self):
        email = self.cleaned_data['email'].strip()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError(gettext('The email address "%s" is already taken. Only one registration '
                                                'is allowed per address.') % email)
        validate_email_domain(email)
        return email

    def clean_organizations(self):
        organizations = self.cleaned_data.get('organizations') or []
        max_orgs = settings.DMOJ_USER_MAX_ORGANIZATION_COUNT
        if len(organizations) > max_orgs:
            raise forms.ValidationError(ngettext('You may not be part of more than {count} public organization.',
                                                 'You may not be part of more than {count} public organizations.',
                                                 max_orgs).format(count=max_orgs))
        return self.cleaned_data['organizations']


class RegistrationView(OldRegistrationView):
    SEND_ACTIVATION_EMAIL = False
    title = _('Register')
    form_class = CustomRegistrationForm
    template_name = 'registration/registration_form.html'

    def get_context_data(self, **kwargs):
        if 'title' not in kwargs:
            kwargs['title'] = self.title
        kwargs['TIMEZONE_MAP'] = settings.TIMEZONE_MAP
        kwargs['password_validators'] = get_default_password_validators()
        kwargs['tos_url'] = settings.TERMS_OF_SERVICE_URL
        kwargs['has_google_auth'] = bool(
            getattr(settings, 'SOCIAL_AUTH_GOOGLE_OAUTH2_KEY', None) and
            getattr(settings, 'SOCIAL_AUTH_GOOGLE_OAUTH2_SECRET', None)
        )
        kwargs['google_client_id'] = getattr(settings, 'SOCIAL_AUTH_GOOGLE_OAUTH2_KEY', '')
        kwargs['next'] = self.request.GET.get('next') or self.request.POST.get('next') or '/'
        return super(RegistrationView, self).get_context_data(**kwargs)

    def register(self, form):
        from django.contrib.auth import login as auth_login
        user = super(RegistrationView, self).register(form)
        if not user.is_active:
            user.is_active = True
            user.save(update_fields=['is_active'])
        if hasattr(user, 'registrationprofile'):
            user.registrationprofile.activated = True
            user.registrationprofile.save(update_fields=['activated'])
        profile, _ = Profile.objects.get_or_create(user=user, defaults={
            'language': Language.get_default_language(),
        })

        from arena.privacy import apply_consent_choices, log_security_event
        cleaned_data = form.cleaned_data
        profile.timezone = cleaned_data['timezone']
        profile.language = cleaned_data['language']
        profile.organizations.add(*cleaned_data['organizations'])
        profile.save()

        apply_consent_choices(
            user,
            age_group=cleaned_data.get('age_group') or 'adult_16_plus',
            school_affiliation=cleaned_data.get('school_affiliation') or '',
            display_nickname=cleaned_data.get('display_nickname') or '',
            guardian_confirmed=bool(cleaned_data.get('guardian_confirmed')),
            guardian_contact_email=cleaned_data.get('guardian_contact_email') or '',
            allow_ai_processing=bool(cleaned_data.get('allow_ai_processing')),
            allow_learning_analytics=bool(cleaned_data.get('allow_learning_analytics')),
            allow_public_leaderboard=bool(cleaned_data.get('allow_public_leaderboard', True)),
            allow_optional_comms=bool(cleaned_data.get('allow_optional_comms')),
            source='standard_register',
            request=self.request,
            enforce_minor_defaults=True,
        )
        log_security_event('register_standard', request=self.request, user=user)

        if newsletter_id is not None and cleaned_data.get('newsletter'):
            Subscription(user=user, newsletter_id=newsletter_id, subscribed=True).save()

        auth_login(self.request, user, backend='django.contrib.auth.backends.ModelBackend')
        return user

    def get_success_url(self, user=None):
        next_url = self.request.GET.get('next') or self.request.POST.get('next')
        if next_url and next_url.startswith('/'):
            return next_url
        return '/'

    def get_initial(self, *args, **kwargs):
        initial = super(RegistrationView, self).get_initial(*args, **kwargs)
        initial['timezone'] = settings.DEFAULT_USER_TIME_ZONE
        initial['language'] = (
            Language.objects.filter(key=settings.DEFAULT_USER_LANGUAGE).first()
            or Language.get_default_language()
        )
        return initial


class ActivationView(OldActivationView):
    title = _('Activation Key Invalid')
    template_name = 'registration/activate.html'

    def get_context_data(self, **kwargs):
        if 'title' not in kwargs:
            kwargs['title'] = self.title
        return super(ActivationView, self).get_context_data(**kwargs)


def _make_unique_google_username(email, display_name=''):
    from judge.social_auth import slugify_username
    base = slugify_username((email or '').split('@')[0]) or slugify_username(display_name) or 'vcoder'
    base = base[:24]
    candidate = base
    idx = 1
    while User.objects.filter(username__iexact=candidate).exists():
        suffix = str(idx)
        candidate = f'{base[:28 - len(suffix)]}{suffix}'
        idx += 1
    return candidate


def google_token_login(request):
    import json
    import requests
    from django.contrib.auth import login as auth_login
    from django.http import HttpResponseRedirect, JsonResponse
    from django.urls import reverse
    from django.utils.http import url_has_allowed_host_and_scheme
    from judge.social_auth import auto_create_profile

    if request.method != 'POST':
        return JsonResponse({'ok': False, 'error': 'Method not allowed'}, status=405)

    is_ajax = (
        request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        or 'application/json' in (request.content_type or '')
    )

    credential = ''
    access_token = ''
    next_url = '/'
    if 'application/json' in (request.content_type or ''):
        try:
            payload = json.loads(request.body.decode('utf-8') or '{}')
        except Exception:
            payload = {}
        credential = (payload.get('credential') or '').strip()
        access_token = (payload.get('access_token') or '').strip()
        next_url = (payload.get('next') or '/').strip()
    else:
        credential = (request.POST.get('credential') or '').strip()
        access_token = (request.POST.get('access_token') or '').strip()
        next_url = (request.POST.get('next') or '/').strip()

    if not url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()}):
        next_url = '/'

    client_id = getattr(settings, 'SOCIAL_AUTH_GOOGLE_OAUTH2_KEY', '')
    if not client_id:
        msg = 'Google OAuth2 client is not configured.'
        return JsonResponse({'ok': False, 'error': msg}, status=503) if is_ajax else HttpResponseRedirect(
            f"{reverse('social_auth_error')}?message={msg}"
        )

    if not credential and not access_token:
        msg = 'Missing Google token credential.'
        return JsonResponse({'ok': False, 'error': msg}, status=400) if is_ajax else HttpResponseRedirect(
            f"{reverse('social_auth_error')}?message={msg}"
        )

    info = {}
    if access_token:
        try:
            t_resp = requests.get(
                'https://oauth2.googleapis.com/tokeninfo',
                params={'access_token': access_token},
                timeout=8,
            )
            t_info = t_resp.json() if t_resp.status_code == 200 else {}
        except Exception:
            t_info = {}
        aud = t_info.get('aud') or t_info.get('azp')
        if aud == client_id:
            info = dict(t_info)
            try:
                u_resp = requests.get(
                    'https://www.googleapis.com/oauth2/v3/userinfo',
                    headers={'Authorization': f'Bearer {access_token}'},
                    timeout=8,
                )
                if u_resp.status_code == 200:
                    u_info = u_resp.json() or {}
                    info.update({k: v for k, v in u_info.items() if v is not None})
            except Exception:
                pass
    else:
        try:
            resp = requests.get('https://oauth2.googleapis.com/tokeninfo', params={'id_token': credential}, timeout=8)
            t_info = resp.json() if resp.status_code == 200 else {}
        except Exception:
            t_info = {}
        if (t_info.get('aud') or t_info.get('azp')) == client_id:
            info = t_info

    email = (info.get('email') or '').strip()
    email_verified = str(info.get('email_verified', '')).lower() == 'true' or info.get('email_verified') is True
    if not info or not email or not email_verified:
        msg = 'Google token verification failed.'
        return JsonResponse({'ok': False, 'error': msg}, status=401) if is_ajax else HttpResponseRedirect(
            f"{reverse('social_auth_error')}?message={msg}"
        )

    from urllib.parse import quote
    from arena.privacy import get_active_legal_config, log_security_event

    user = User.objects.filter(email__iexact=email).first()
    if user is None:
        # Hold new Google accounts in onboarding until age/guardian/consent are collected
        request.session['pending_google_signup'] = {
            'email': email,
            'sub': info.get('sub', ''),
            'given_name': (info.get('given_name') or '')[:30],
            'family_name': (info.get('family_name') or '')[:150],
            'suggested_username': _make_unique_google_username(email, info.get('name', '')),
            'next_url': next_url,
        }
        request.session.modified = True
        log_security_event('google_onboarding_started', request=request, actor_username=email, status='pending')
        onboarding_url = reverse('google_onboarding')
        if is_ajax:
            return JsonResponse({'ok': True, 'requires_onboarding': True, 'redirect': onboarding_url, 'is_new': True})
        return HttpResponseRedirect(onboarding_url)

    if not user.is_active:
        msg = 'Account is disabled or erased.'
        return JsonResponse({'ok': False, 'error': msg}, status=403) if is_ajax else HttpResponseRedirect(
            f"{reverse('social_auth_error')}?message={quote(msg)}"
        )

    auto_create_profile(
        None,
        user,
        info,
        is_new=False,
        details={'fullname': info.get('name', ''), 'email': email},
    )
    auth_login(request, user, backend='social_core.backends.google.GoogleOAuth2')

    profile = getattr(user, 'profile', None)
    has_2fa = bool(profile and (profile.is_totp_enabled or profile.is_webauthn_enabled))
    if has_2fa:
        request.session['2fa_passed'] = False
        log_security_event('login_2fa_challenge', request=request, user=user, status='pending', metadata={'provider': 'google'})
        target_redirect = f"{reverse('login_2fa')}?next={quote(next_url)}"
        if is_ajax:
            return JsonResponse({'ok': True, 'requires_2fa': True, 'redirect': target_redirect, 'username': user.username, 'is_new': False})
        return HttpResponseRedirect(target_redirect)

    cfg = get_active_legal_config()
    priv = getattr(user, 'privacy_profile', None)
    if priv is None or not priv.onboarding_completed or priv.accepted_policy_version != cfg.policy_version:
        target_redirect = f"{reverse('privacy_reconsent')}?next={quote(next_url)}"
    else:
        target_redirect = next_url

    log_security_event('login_google', request=request, user=user, status='ok')
    if is_ajax:
        return JsonResponse({'ok': True, 'redirect': target_redirect, 'username': user.username, 'is_new': False})
    return HttpResponseRedirect(target_redirect)


def social_auth_error(request):
    from arena.services import t
    return render(request, 'registration/social_error.html', {
        'google_client_id': getattr(settings, 'SOCIAL_AUTH_GOOGLE_OAUTH2_KEY', ''),
        'title': t('Lỗi xác thực tài khoản Google', 'Authentication failure'),
        'message': request.GET.get('message') or t(
            'Không thể hoàn tất đăng nhập qua Google. Vui lòng thử lại hoặc sử dụng tài khoản VCoder.',
            'Could not complete Google authentication. Please try again or sign in with your VCoder credentials.',
        ),
        'callback_url': request.build_absolute_uri('/complete/google-oauth2/'),
    })
