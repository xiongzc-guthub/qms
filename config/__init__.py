"""项目包初始化。

Celery 在 W7 才真正使用，未安装 celery 时不影响本地运行，
因此这里做容错导入。
"""
try:
    from .celery import app as celery_app
except Exception:  # pragma: no cover
    celery_app = None

__all__ = ("celery_app",)
