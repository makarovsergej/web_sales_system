from pathlib import Path
import os
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("SALES_DATA_DIR", BASE_DIR))
secret = DATA_DIR / ".session-key"
if not secret.exists():
    try:
        with os.fdopen(os.open(secret, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as f:
            f.write(get_random_secret_key())
    except FileExistsError:
        pass
SECRET_KEY = secret.read_text().strip()
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver"]
SALES_HOST = os.environ.get("SALES_HOST")
if SALES_HOST:
    ALLOWED_HOSTS = [SALES_HOST, "127.0.0.1"]
    # Only Caddy can reach Gunicorn. Caddy sets X-Forwarded-Proto itself.
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 86400
ROOT_URLCONF = "config.urls"
INSTALLED_APPS = ["django.contrib.auth", "django.contrib.contenttypes", "django.contrib.sessions", "django.contrib.staticfiles", "desk"]
MIDDLEWARE = ["django.middleware.security.SecurityMiddleware", "django.contrib.sessions.middleware.SessionMiddleware", "django.middleware.csrf.CsrfViewMiddleware", "django.contrib.auth.middleware.AuthenticationMiddleware"]
MIDDLEWARE.append("django.middleware.clickjacking.XFrameOptionsMiddleware")
TEMPLATES = [{"BACKEND": "django.template.backends.django.DjangoTemplates", "APP_DIRS": True, "OPTIONS": {"context_processors": ["django.template.context_processors.request", "desk.views.nav"]}}]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": os.environ.get("SALES_DB", DATA_DIR/"sales.sqlite3"), "OPTIONS": {"transaction_mode": "IMMEDIATE", "timeout": 12}, "TEST": {"NAME": DATA_DIR/"test-sales.sqlite3"}}}
STATIC_URL = "/static/"
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
LANGUAGE_CODE = "ru"
TIME_ZONE = "Europe/Moscow"
USE_TZ = True
LOGIN_URL = "/login/"
