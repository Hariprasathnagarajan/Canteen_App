import os
import sys
from datetime import timedelta
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured
from decouple import config
import dj_database_url

BASE_DIR = Path(__file__).resolve().parent.parent

def _safe_bool(val):
    if isinstance(val, bool):
        return val
    s = str(val).strip().lower()
    return s in ('true', '1', 't', 'yes', 'y')

SECRET_KEY = config('SECRET_KEY', default='django-insecure-canteen-app-production-secret-key-change-me')
DEBUG = config('DEBUG', default=True, cast=_safe_bool)

_cmd_line = ' '.join(sys.argv).lower()
_is_dev_cmd = any(cmd in _cmd_line for cmd in ['runserver', 'test'])
_is_render = (os.environ.get('RENDER', '').strip().lower() == 'true') or bool(os.environ.get('RENDER_INSTANCE_ID'))
_is_prod_env = config('ENVIRONMENT', default='development').strip().lower() == 'production'
IS_LOCAL_DEV = _is_dev_cmd or (not _is_render and not _is_prod_env and DEBUG)
IS_PRODUCTION = (_is_render or _is_prod_env or not DEBUG) and not _is_dev_cmd

if not DEBUG and SECRET_KEY == 'django-insecure-canteen-app-production-secret-key-change-me':
    raise ImproperlyConfigured(
        "A secure, unique SECRET_KEY environment variable is mandatory when running in production (DEBUG=False)."
    )


# Hosts configuration
allowed_hosts_env = config(
    'ALLOWED_HOSTS',
    default='localhost,127.0.0.1,0.0.0.0,testserver,canteen-app-l261.onrender.com,.onrender.com'
)
ALLOWED_HOSTS = [h.strip() for h in allowed_hosts_env.split(',') if h.strip()]
for default_host in ['localhost', '127.0.0.1', '0.0.0.0', 'testserver']:
    if default_host not in ALLOWED_HOSTS:
        ALLOWED_HOSTS.append(default_host)

# Render proxy support: Render terminates SSL and forwards via HTTP with X-Forwarded-Proto: https
SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

INSTALLED_APPS = [
    'daphne',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'channels',
    'rest_framework',
    'rest_framework_simplejwt',
    'rest_framework_simplejwt.token_blacklist',
    'corsheaders',
    'api',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'whitenoise.middleware.WhiteNoiseMiddleware',
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'canteen_backend.urls'

# CORS settings
cors_origins_env = config(
    'CORS_ALLOWED_ORIGINS',
    default='https://vcafe.netlify.app,http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173'
)
CORS_ALLOWED_ORIGINS = [o.strip() for o in cors_origins_env.split(',') if o.strip()]
for origin in ['https://vcafe.netlify.app', 'https://canteen-app-l261.onrender.com']:
    if origin not in CORS_ALLOWED_ORIGINS:
        CORS_ALLOWED_ORIGINS.append(origin)

# Regex to allow official Netlify preview/production deploys for vcafe and Render subdomains
CORS_ALLOWED_ORIGIN_REGEXES = [
    r"^https:\/\/([a-zA-Z0-9-]+--)?vcafe\.netlify\.app$",
    r"^https:\/\/canteen-app-[a-zA-Z0-9-]+\.onrender\.com$",
]

CORS_ALLOW_CREDENTIALS = True
CORS_EXPOSE_HEADERS = ['Content-Type', 'X-CSRFToken']
CORS_ALLOW_HEADERS = [
    'accept',
    'accept-encoding',
    'authorization',
    'content-type',
    'dnt',
    'origin',
    'user-agent',
    'x-csrftoken',
    'x-requested-with',
]

# CSRF settings
csrf_origins_env = config(
    'CSRF_TRUSTED_ORIGINS',
    default='https://vcafe.netlify.app,https://canteen-app-l261.onrender.com,http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173'
)
CSRF_TRUSTED_ORIGINS = [o.strip() for o in csrf_origins_env.split(',') if o.strip()]
for wildcard_trusted in ['https://vcafe.netlify.app', 'https://canteen-app-l261.onrender.com']:
    if wildcard_trusted not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(wildcard_trusted)

# Per-deploy-preview CSRF origins — set this in Netlify preview env vars, e.g.:
#   CSRF_TRUSTED_ORIGINS_EXTRA=https://deploy-preview-123--vcafe.netlify.app
# Never set this in production. Never add "*.netlify.app" here.
_extra = config('CSRF_TRUSTED_ORIGINS_EXTRA', default='')
for _origin in _extra.split(','):
    _o = _origin.strip()
    if _o and _o not in CSRF_TRUSTED_ORIGINS:
        CSRF_TRUSTED_ORIGINS.append(_o)

# Cookie & Session settings for cross-site requests (Netlify <-> Render)
# When deployed across domains (e.g. netlify.app -> onrender.com) over HTTPS,
# SameSite must be 'None' and Secure must be True.
# In local development over HTTP, cookies cannot be Secure=True with SameSite=None,
# otherwise browsers reject them.

# Namespaced cookie names: local dev shares the `localhost` domain namespace
# with every other app the developer runs, so generic `sessionid`/`csrftoken`
# cookies collide and break login (HTTP 400) until the browser cache is wiped.
# Scoping the names isolates VDart Cafe from sibling apps.
SESSION_COOKIE_NAME = config('SESSION_COOKIE_NAME', default='vcafe_sessionid')
SESSION_COOKIE_AGE = 1209600  # 2 weeks
SESSION_COOKIE_DOMAIN = config('SESSION_COOKIE_DOMAIN', default=None)
SESSION_COOKIE_PATH = '/'
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SECURE = False if IS_LOCAL_DEV else config('SESSION_COOKIE_SECURE', default=IS_PRODUCTION, cast=_safe_bool)
SESSION_COOKIE_SAMESITE = 'Lax' if (IS_LOCAL_DEV or not SESSION_COOKIE_SECURE) else 'None'

CSRF_COOKIE_NAME = config('CSRF_COOKIE_NAME', default='vcafe_csrftoken')
CSRF_COOKIE_AGE = 31449600  # 1 year
CSRF_COOKIE_DOMAIN = config('CSRF_COOKIE_DOMAIN', default=None)
CSRF_COOKIE_PATH = '/'
CSRF_COOKIE_HTTPONLY = False  # Frontend needs to read csrftoken for X-CSRFToken header
CSRF_COOKIE_SECURE = False if IS_LOCAL_DEV else config('CSRF_COOKIE_SECURE', default=IS_PRODUCTION, cast=_safe_bool)
CSRF_COOKIE_SAMESITE = 'Lax' if (IS_LOCAL_DEV or not CSRF_COOKIE_SECURE) else 'None'
CSRF_USE_SESSIONS = False

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

# Database configuration:
# Supports USE_SQLITE=True for isolated local development/testing, DATABASE_URL
# for managed Render Postgres, or explicit DB_* PostgreSQL variables with SSL.
USE_SQLITE = config('USE_SQLITE', default=False, cast=_safe_bool)
DATABASE_URL = config('DATABASE_URL', default='').strip()
DB_CONN_MAX_AGE = config('DB_CONN_MAX_AGE', default=600, cast=int)
DB_SSLMODE = config('DB_SSLMODE', default='prefer').strip().lower()
DB_CONNECT_TIMEOUT = config('DB_CONNECT_TIMEOUT', default=10, cast=int)

if USE_SQLITE:
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.sqlite3',
            'NAME': BASE_DIR / 'db.sqlite3',
        }
    }
elif DATABASE_URL:
    db_config = dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=DB_CONN_MAX_AGE,
        ssl_require=(DB_SSLMODE == 'require'),
    )
    if 'postgresql' in db_config.get('ENGINE', ''):
        options = dict(db_config.get('OPTIONS') or {})
        options.setdefault('connect_timeout', DB_CONNECT_TIMEOUT)
        if DB_SSLMODE:
            options.setdefault('sslmode', DB_SSLMODE)
        db_config['OPTIONS'] = options
    DATABASES = {'default': db_config}
else:
    pg_options = {
        'connect_timeout': DB_CONNECT_TIMEOUT,
    }
    if DB_SSLMODE:
        pg_options['sslmode'] = DB_SSLMODE
    DATABASES = {
        'default': {
            'ENGINE': 'django.db.backends.postgresql',
            'NAME': config('DB_NAME', default='Cafeteria'),
            'USER': config('DB_USER', default='postgres'),
            'PASSWORD': config('DB_PASSWORD', default='root'),
            'HOST': config('DB_HOST', default='122.187.65.117'),
            'PORT': config('DB_PORT', default='5432'),
            'CONN_MAX_AGE': DB_CONN_MAX_AGE,
            'OPTIONS': pg_options,
        }
    }

AUTH_USER_MODEL = 'api.CustomUser'

# Password strength rules for newly-set passwords. Existing accounts are
# unaffected: set_password() does not validate, only validate_password() does.
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 8},
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

REST_FRAMEWORK = {
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework_simplejwt.authentication.JWTAuthentication',
    ],
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    'DEFAULT_THROTTLE_CLASSES': [
        'rest_framework.throttling.AnonRateThrottle',
        'rest_framework.throttling.UserRateThrottle',
    ],
    'DEFAULT_THROTTLE_RATES': {
        'anon': '120/min',
        'user': '300/min',
        'auth_attempt': '10/min',
    },
}

SIMPLE_JWT = {
    'ACCESS_TOKEN_LIFETIME': timedelta(minutes=60),
    'REFRESH_TOKEN_LIFETIME': timedelta(days=7),
    'ROTATE_REFRESH_TOKENS': True,
    'BLACKLIST_AFTER_ROTATION': True,
    'UPDATE_LAST_LOGIN': True,
    'ALGORITHM': 'HS256',
    'SIGNING_KEY': SECRET_KEY,
    'AUTH_HEADER_TYPES': ('Bearer',),
    'AUTH_HEADER_NAME': 'HTTP_AUTHORIZATION',
    'USER_ID_FIELD': 'id',
    'USER_ID_CLAIM': 'user_id',
    'AUTH_TOKEN_CLASSES': ('rest_framework_simplejwt.tokens.AccessToken',),
    'TOKEN_TYPE_CLAIM': 'token_type',
}

LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Static files & Media (with WhiteNoise for production)
STATIC_URL = '/static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Django 5.1+ configures static file storage via STORAGES; the legacy
# STATICFILES_STORAGE setting was removed and silently had no effect.
STORAGES = {
    'default': {
        'BACKEND': 'django.core.files.storage.FileSystemStorage',
    },
    'staticfiles': {
        'BACKEND': 'whitenoise.storage.CompressedManifestStaticFilesStorage',
    },
}

MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Email settings
EMAIL_BACKEND = config(
    'EMAIL_BACKEND',
    default='django.core.mail.backends.console.EmailBackend' if DEBUG else 'django.core.mail.backends.smtp.EmailBackend'
)
EMAIL_HOST = config('EMAIL_HOST', default='smtp.gmail.com')
EMAIL_PORT = config('EMAIL_PORT', default=587, cast=int)
EMAIL_USE_TLS = config('EMAIL_USE_TLS', default=True, cast=bool)
EMAIL_HOST_USER = config('EMAIL_HOST_USER', default='')
EMAIL_HOST_PASSWORD = config('EMAIL_HOST_PASSWORD', default='')
DEFAULT_FROM_EMAIL = config('DEFAULT_FROM_EMAIL', default='VDart Cafe <noreply@vdart.com>')
FRONTEND_URL = config('FRONTEND_URL', default='https://vcafe.netlify.app')

# ASGI & Channels settings for real-time WebSocket communication
ASGI_APPLICATION = 'canteen_backend.asgi.application'

REDIS_URL = config('REDIS_URL', default=config('CHANNEL_LAYER_REDIS_URL', default=''))
if REDIS_URL:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels_redis.core.RedisChannelLayer',
            'CONFIG': {
                'hosts': [REDIS_URL],
            },
        },
    }
else:
    CHANNEL_LAYERS = {
        'default': {
            'BACKEND': 'channels.layers.InMemoryChannelLayer',
        },
    }

LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'verbose': {
            'format': '%(asctime)s [%(levelname)s] %(name)s: %(message)s',
        },
    },
    'handlers': {
        'console': {
            'class': 'logging.StreamHandler',
            'formatter': 'verbose',
        },
    },
    'root': {
        'handlers': ['console'],
        'level': config('LOG_LEVEL', default='INFO'),
    },
    'loggers': {
        'django.request': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'django.db.backends': {
            'handlers': ['console'],
            'level': 'WARNING',
            'propagate': False,
        },
        'api': {
            'handlers': ['console'],
            'level': config('API_LOG_LEVEL', default='INFO'),
            'propagate': False,
        },
    },
}

