"""Celery 应用配置。

W7 联调周启用。职责：
1. 消费质检结果推送任务（实时）
2. 每分钟兜底扫描 outbox 表中超时未发送的记录
"""
import os

from celery import Celery
from celery.schedules import crontab

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")

app = Celery("qms")
app.config_from_object("django.conf:settings", namespace="CELERY")
app.autodiscover_tasks()

app.conf.beat_schedule = {
    "push-outbox-fallback": {
        "task": "apps.integration.tasks.push_pending_outbox",
        "schedule": crontab(minute="*"),
    },
}
