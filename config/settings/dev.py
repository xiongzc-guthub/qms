"""本地开发配置。

数据库只用 PostgreSQL。2026-12-07 起不再支持切换到 SQLite：
早期留的 QMS_DB=sqlite 开关会静默连到一个空的 db.sqlite3，
表现为「系统里一条质检方案都没有」，极易误判为代码故障，因此移除。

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

# 只保留 PostgreSQL。故意不提供 SQLite 分支，避免连到空库后产生误判
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ.get("QMS_DB_NAME", "qms"),
        "USER": os.environ.get("QMS_DB_USER", "qms"),
        "PASSWORD": os.environ.get("QMS_DB_PASSWORD", ""),
        "HOST": os.environ.get("QMS_DB_HOST", "127.0.0.1"),
        # 本机 5432 被 Docker 占用，便携版 PostgreSQL 跑在 5433
        "PORT": os.environ.get("QMS_DB_PORT", "5433"),
        "CONN_MAX_AGE": 60,
    }
}

# 本地默认把 Celery 任务同步执行，避免必须先装 Redis
CELERY_TASK_ALWAYS_EAGER = os.environ.get("QMS_CELERY_EAGER", "1") == "1"

EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
