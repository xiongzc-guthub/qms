"""本地开发配置。

数据库二选一：
- QMS_DB=postgres（默认，正式姿势）
- QMS_DB=sqlite（仅用于没装 PostgreSQL 时的冒烟验证）

配置来源优先级：环境变量 > 项目根目录 .env 文件 > 代码默认值
（.env 从 .env.example 复制而来，不要提交到代码库）
"""
import os
from pathlib import Path

# 自动读取项目根目录的 .env（装了 python-dotenv 才生效）
try:
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent.parent / ".env")
except Exception:  # pragma: no cover
    pass

from .base import *  # noqa: F403

DEBUG = True
ALLOWED_HOSTS = ["*"]

if os.environ.get("QMS_DB", "postgres") == "sqlite":
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",  # noqa: F405
        }
    }
else:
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

# 本地默认把 Celery 任务同步执行，避免必须先装 Redis
CELERY_TASK_ALWAYS_EAGER = os.environ.get("QMS_CELERY_EAGER", "1") == "1"

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
