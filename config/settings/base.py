"""公共配置。dev 与 prod 都从这里继承。"""
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = os.environ.get("QMS_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("QMS_DEBUG", "0") == "1"
ALLOWED_HOSTS = [h for h in os.environ.get("QMS_ALLOWED_HOSTS", "127.0.0.1,localhost").split(",") if h]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # 第三方
    "rest_framework",
    "drf_spectacular",
    "corsheaders",
    "django_filters",
    "simple_history",
    # 业务
    "apps.core",
    "apps.business_codes",
    "apps.masterdata",
    "apps.qc_plan",
    "apps.qc_order",
    "apps.qc_defect",
    "apps.qc_item",
    "apps.qc_config",
    "apps.qc_iqc",
    "apps.iqc_execution.apps.IqcExecutionConfig",
    "apps.qc_pqc",
    "apps.qc_scrap",
    "apps.qc_problem",
    "apps.qc_audit",
    "apps.qc_warning",
    "apps.integration",
]

MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "simple_history.middleware.HistoryRequestMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

AUTH_USER_MODEL = "core.User"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 8}},
]

LANGUAGE_CODE = "zh-hans"
TIME_ZONE = "Asia/Shanghai"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ---------- DRF ----------
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        "apps.core.authentication.QmsJWTAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    "DEFAULT_FILTER_BACKENDS": (
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ),
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "PAGE_SIZE": 30,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DATETIME_FORMAT": "%Y-%m-%d %H:%M:%S",
}

SPECTACULAR_SETTINGS = {
    "TITLE": "QMS 质量管理接口",
    "DESCRIPTION": "鲲游光电 QMS 一期接口文档",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
}

# 仅开发环境允许账号管理接口使用通用临时密码；生产必须配置不同口令。

# 系统版本号：页面「版本号」显示用，部署时可用环境变量覆盖。
QMS_APP_VERSION = os.environ.get("QMS_APP_VERSION", "1.0.0")
# 前端包版本，便于对照页面与后端是否同一次发布。
QMS_FRONTEND_VERSION = os.environ.get("QMS_FRONTEND_VERSION", "1.0.0")
# 环境标识：默认按 DEBUG 推断，部署时可显式指定（例如测试服务器设「测试」）。
# 版本接口把它显示在顶栏版本弹窗里，避免测试环境误显示为「生产」。
QMS_ENVIRONMENT = os.environ.get("QMS_ENVIRONMENT") or ("开发" if DEBUG else "生产")

QMS_ACCOUNT_INITIAL_PASSWORD = os.environ.get("QMS_ACCOUNT_INITIAL_PASSWORD")

# 默认 30 条一页，与参考站一致
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": __import__("datetime").timedelta(hours=8),
    "REFRESH_TOKEN_LIFETIME": __import__("datetime").timedelta(days=7),
}

CORS_ALLOWED_ORIGINS = [
    o for o in os.environ.get(
        "QMS_CORS_ORIGINS", "http://127.0.0.1:5173,http://localhost:5173"
    ).split(",") if o
]

# ---------- Celery ----------
CELERY_BROKER_URL = os.environ.get("QMS_REDIS_URL", "redis://127.0.0.1:6379/0")
CELERY_RESULT_BACKEND = CELERY_BROKER_URL
CELERY_TASK_ALWAYS_EAGER = os.environ.get("QMS_CELERY_EAGER", "0") == "1"
CELERY_TASK_EAGER_PROPAGATES = True
CELERY_TIMEZONE = TIME_ZONE

# ---------- 日志 ----------
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "simple": {"format": "[{asctime}] {levelname} {name}: {message}", "style": "{"},
    },
    "handlers": {
        "console": {"class": "logging.StreamHandler", "formatter": "simple"},
    },
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {
        "django.db.backends": {"level": "WARNING", "handlers": ["console"], "propagate": False},
    },
}
