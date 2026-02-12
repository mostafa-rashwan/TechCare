import os
import sys
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent


def load_env_file(path):
    """Copy KEY=value lines from .env into the environment. Real variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            key, value = line.split('=', 1)
            os.environ.setdefault(key.strip(), value.strip())


load_env_file(BASE_DIR / '.env')

SECRET_KEY = os.environ.get('SECRET_KEY', '')
if not SECRET_KEY:
    raise ImproperlyConfigured('SECRET_KEY is missing. Copy .env.example to .env and set it.')

DEBUG = os.environ.get('DEBUG', 'false').lower() == 'true'

ALLOWED_HOSTS = os.environ.get('ALLOWED_HOSTS', 'localhost,127.0.0.1').split(',')
# Render sets this to the address it gives the site.
if os.environ.get('RENDER_EXTERNAL_HOSTNAME'):
    ALLOWED_HOSTS.append(os.environ['RENDER_EXTERNAL_HOSTNAME'])

# The public demo: visitors pick a ready account instead of signing up.
# It sends no emails and keeps no uploaded files.
DEMO = os.environ.get('DEMO', 'false').lower() == 'true'
if DEMO:
    FILE_UPLOAD_HANDLERS = ['accounts.files.SkipUploads']

# Set HTTPS=true only behind a server that adds X-Forwarded-Proto itself, as Render does.
if os.environ.get('HTTPS', 'false').lower() == 'true':
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True


# Application definition

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'rest_framework_simplejwt',
    'drf_spectacular',          # API documentation (Swagger / OpenAPI)
    'api',
    'accounts',
    'bookings',
    'doctor',
    'nurse',
    'pharmacy',
    'donor',
    'wallet',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',  # serves CSS and images when DEBUG is off
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': (
        'accounts.auth.ActiveUserJWTAuthentication',
    ),
    # Phase 7: Standardized pagination
    'DEFAULT_PAGINATION_CLASS': 'wallet.pagination.WalletPageNumberPagination',
    'PAGE_SIZE': 20,
    # Phase 7: Filtering & ordering
    'DEFAULT_FILTER_BACKENDS': [
        'rest_framework.filters.OrderingFilter',
        'rest_framework.filters.SearchFilter',
    ],
    # Phase 4: Default throttling
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'user':            '200/min',
        'auth':            '20/min',
        'wallet_deposit':  '10/min',
        'wallet_withdraw': '5/min',
        'wallet_read':     '60/min',
        'wallet_anon':     '5/min',
    },
    # Phase 8: drf-spectacular schema generation
    'DEFAULT_SCHEMA_CLASS': 'drf_spectacular.openapi.AutoSchema',
}

# ── drf-spectacular (Swagger / OpenAPI) ─────────────────────
SPECTACULAR_SETTINGS = {
    'TITLE':       'TechCare Wallet API',
    'DESCRIPTION': 'Production-grade wallet system for TechCare Medical Portal.',
    'VERSION':     '2.0.0',
    'SERVE_INCLUDE_SCHEMA': False,
    'COMPONENT_SPLIT_REQUEST': True,
    'TAGS': [
        {'name': 'Wallet',        'description': 'Wallet balance and summary'},
        {'name': 'Transactions',  'description': 'Transaction history and filtering'},
        {'name': 'Deposits',      'description': 'Add funds to wallet'},
        {'name': 'Withdrawals',   'description': 'Withdraw funds from wallet'},
        {'name': 'Cards',         'description': 'Saved payment methods'},
        {'name': 'Notifications', 'description': 'Wallet notifications'},
        {'name': 'Analytics',     'description': 'Dashboard analytics and charts'},
        {'name': 'Ledger',        'description': 'Immutable financial ledger'},
    ],
}

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=5),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=1),
    "USER_AUTHENTICATION_RULE": "accounts.auth.may_sign_in",
}



ROOT_URLCONF = 'project.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR /'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'project.navigation.site_nav',
            ],
        },
    },
]

WSGI_APPLICATION = 'project.wsgi.application'


# Database
# https://docs.djangoproject.com/en/6.0/ref/settings/#databases

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
        # SQLite has no row locks. This makes writing transactions wait for each other.
        'OPTIONS': {'transaction_mode': 'IMMEDIATE'},
    }
}


# Password validation
# https://docs.djangoproject.com/en/6.0/ref/settings/#auth-password-validators

AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]


# Internationalization
# https://docs.djangoproject.com/en/6.0/topics/i18n/

LANGUAGE_CODE = 'en-us'

TIME_ZONE = 'Africa/Cairo'

USE_I18N = True

USE_TZ = True


# Static files (CSS, JavaScript, Images)
# https://docs.djangoproject.com/en/6.0/howto/static-files/

STATIC_URL = 'static/'

STATICFILES_DIRS = [
    BASE_DIR / "static",
]

STATIC_ROOT = BASE_DIR / "staticfiles"

STORAGES = {
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'whitenoise.storage.CompressedStaticFilesStorage'},
}

MEDIA_URL = '/media/'

MEDIA_ROOT = BASE_DIR / "media"


# Django hides errors from the terminal when DEBUG is off. This prints them there.
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'handlers': {'terminal': {'class': 'logging.StreamHandler', 'level': 'ERROR'}},
    'loggers': {'django.request': {'handlers': [] if DEBUG else ['terminal']}},
}


# Without SMTP details, emails (including login codes) are printed in the terminal.
EMAIL_HOST_USER = os.environ.get('EMAIL_HOST_USER', '')
EMAIL_HOST_PASSWORD = os.environ.get('EMAIL_HOST_PASSWORD', '')
EMAIL_HOST = os.environ.get('EMAIL_HOST', 'smtp.gmail.com')
EMAIL_PORT = 587
EMAIL_USE_TLS = True
DEFAULT_FROM_EMAIL = EMAIL_HOST_USER or 'techcare@localhost'
EMAIL_BACKEND = (
    'django.core.mail.backends.smtp.EmailBackend'
    if EMAIL_HOST_USER
    else 'django.core.mail.backends.console.EmailBackend'
)


AUTH_USER_MODEL = 'accounts.CustomUser'
AUTHENTICATION_BACKENDS = ['accounts.auth.BlockedUsersBackend']
LOGIN_URL = 'login'

# How long a person has to choose a new password after typing the code.
PASSWORD_RESET_TIMEOUT = 10 * 60

# Real password hashing is slow on purpose. Tests do not need that.
if 'test' in sys.argv:
    PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
