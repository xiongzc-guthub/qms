"""生产配置。上线时使用 config.settings.prod。"""
import os

from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F403

DEBUG = False

# 生产环境必须显式提供密钥与允许域名，否则直接启动失败，避免带默认值上线
if not os.environ.get("QMS_SECRET_KEY"):
    raise ImproperlyConfigured("生产环境必须设置环境变量 QMS_SECRET_KEY")

ALLOWED_HOSTS = [h for h in os.environ.get("QMS_ALLOWED_HOSTS", "").split(",") if h]
if not ALLOWED_HOSTS:
    raise ImproperlyConfigured("生产环境必须设置环境变量 QMS_ALLOWED_HOSTS")

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("QMS_DB_NAME", "qms"),
        "USER": os.environ.get("QMS_DB_USER", "qms"),
        "PASSWORD": os.environ.get("QMS_DB_PASSWORD", ""),
        "HOST": os.environ.get("QMS_DB_HOST", "127.0.0.1"),
        "PORT": os.environ.get("QMS_DB_PORT", "5432"),
        "CONN_MAX_AGE": 60,
    }
}

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_HTTPONLY = True

# HTTPS 相关开关。
# 纯内网 HTTP 部署时保持 QMS_HTTPS=0（默认）；
# 一旦前面加了 Nginx 或负载均衡做 HTTPS，把 QMS_HTTPS 设为 1。
# 注意：开启后必须确保 HTTPS 通了再上，否则会把所有请求重定向到 https 导致打不开。
if os.environ.get("QMS_HTTPS", "0") == "1":
    SECURE_SSL_REDIRECT = True
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_HSTS_SECONDS = 31536000
    SECURE_HSTS_INCLUDE_SUBDOMAINS = True
    SECURE_HSTS_PRELOAD = True
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
