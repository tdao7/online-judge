import hashlib
import html
from urllib.parse import quote

from django.contrib.auth.models import AbstractUser

from judge.models import Profile
from arena.privacy import user_affiliation_label
from arena.billing import get_user_badge_info
from . import registry

_PALETTES = (
    ('#EA580C', '#FFF7ED'),
    ('#2563EB', '#EFF6FF'),
    ('#059669', '#ECFDF5'),
    ('#7C3AED', '#F5F3FF'),
    ('#DB2777', '#FDF2F8'),
    ('#0D9488', '#F0FDFA'),
    ('#D97706', '#FFFBEB'),
    ('#4F46E5', '#EEF2FF'),
)


def _extract_label_and_seed(target):
    if isinstance(target, Profile):
        u = target.user
        display = (target.username_display_override or '').strip() or u.username
        seed = f'user:{u.id}:{u.username}'
        return display, seed
    if isinstance(target, AbstractUser):
        profile = getattr(target, 'profile', None)
        display = (getattr(profile, 'username_display_override', '') or '').strip() or target.username
        seed = f'user:{target.id}:{target.username}'
        return display, seed
    raw = str(target or 'VC').strip()
    if '@' in raw:
        local = raw.split('@', 1)[0] or 'VC'
        return local, f'email-local:{local.lower()}'
    return raw or 'VC', f'raw:{raw.lower()}'


def _initials(label):
    parts = [p for p in label.replace('_', ' ').replace('-', ' ').split() if p]
    if len(parts) >= 2:
        return (parts[0][0] + parts[-1][0]).upper()
    clean = ''.join(ch for ch in label if ch.isalnum())
    if len(clean) >= 2:
        return clean[:2].upper()
    if clean:
        return clean[0].upper()
    return 'VC'


@registry.function
def gravatar(email, size=80, default=None):
    # Note: zero third-party gravatar.com requests or MD5 email hash leakage.
    label, seed = _extract_label_and_seed(email)
    if isinstance(email, Profile) and default is None and email.mute:
        label, seed = 'Muted', 'muted'

    digest = hashlib.sha256(seed.encode('utf-8')).digest()
    fg, bg = _PALETTES[digest[0] % len(_PALETTES)]
    ring = fg
    letters = html.escape(_initials(label))
    s = int(size or 80)
    font_size = max(12, int(s * 0.42))
    r = s / 2.0
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{s}" height="{s}" viewBox="0 0 {s} {s}">'
        f'<circle cx="{r}" cy="{r}" r="{r}" fill="{bg}"/>'
        f'<circle cx="{r}" cy="{r}" r="{max(2.0, r - 1.5)}" fill="none" stroke="{ring}" stroke-opacity="0.28" stroke-width="2"/>'
        f'<text x="50%" y="53%" dominant-baseline="middle" text-anchor="middle" '
        f'font-family="Inter,system-ui,-apple-system,sans-serif" font-weight="700" '
        f'font-size="{font_size}" fill="{fg}">{letters}</text>'
        f'</svg>'
    )
    return 'data:image/svg+xml;utf8,' + quote(svg)


@registry.function
def user_affiliation(profile_or_user, lang='vi'):
    return user_affiliation_label(profile_or_user, lang=lang)


@registry.function
def user_tier_badge(profile_or_user, lang='vi'):
    return get_user_badge_info(profile_or_user, lang=lang)
