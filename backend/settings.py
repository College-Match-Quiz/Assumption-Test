import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / '.env')

SECRET_KEY = 'django-insecure-key-for-dev'
DEBUG = True
ALLOWED_HOSTS = ['localhost', '127.0.0.1', '[::1]']
SCORECARD_API_KEY = os.environ.get('SCORECARD_API_KEY', '')
AI_API_KEY = os.environ.get('AI_API_KEY') or os.environ.get('OPENAI_API_KEY', '')
_LEGACY_OPENAI_CONFIG = not os.environ.get('AI_API_KEY') and bool(os.environ.get('OPENAI_API_KEY'))
AI_API_BASE_URL = (
    os.environ.get('AI_API_BASE_URL')
    or os.environ.get('OPENAI_BASE_URL')
    or (
        'https://api.openai.com/v1'
        if _LEGACY_OPENAI_CONFIG
        else 'https://generativelanguage.googleapis.com/v1beta/openai'
    )
)
AI_MODEL = (
    os.environ.get('AI_MODEL')
    or os.environ.get('OPENAI_MODEL')
    or ('gpt-4o-mini' if _LEGACY_OPENAI_CONFIG else 'gemini-3.8-flash')
)

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    'rest_framework',
    'corsheaders',

    'api',
    'home',
]

MIDDLEWARE = [
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'backend.urls'
CORS_ALLOW_ALL_ORIGINS = True

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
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

WSGI_APPLICATION = 'backend.wsgi.application'

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': BASE_DIR / 'db.sqlite3',
    }
}

STATIC_URL = 'static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

REST_FRAMEWORK = {
    'DEFAULT_THROTTLE_RATES': {
        'ai_insights': '5/hour',
    },
}