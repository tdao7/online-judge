import os
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'dmoj.settings')

try:
    import MySQLdb  # noqa: F401, imported for side effect
except ImportError:
    import pymysql

    pymysql.install_as_MySQLdb()

from django.core.wsgi import get_wsgi_application  # noqa: E402, django must be imported here
application = get_wsgi_application()

try:
    from django.conf import settings  # noqa: E402
    from whitenoise import WhiteNoise  # noqa: E402

    static_url = getattr(settings, 'STATIC_URL', '/static/').lstrip('/')
    static_root = getattr(settings, 'STATIC_ROOT', None)
    if static_root and os.path.isdir(static_root):
        application = WhiteNoise(
            application,
            root=static_root,
            prefix=static_url,
            autorefresh=True,
            max_age=3600,
        )
        for extra_dir in getattr(settings, 'STATICFILES_DIRS', ()):
            if isinstance(extra_dir, str) and os.path.isdir(extra_dir):
                application.add_files(extra_dir, prefix=static_url)
except ImportError:
    pass
