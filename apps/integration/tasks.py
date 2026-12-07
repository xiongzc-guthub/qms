"""Celery 任务。W7 联调周实现具体推送逻辑。"""
import logging

from celery import shared_task

logger = logging.getLogger(__name__)


@shared_task(name="apps.integration.tasks.push_pending_outbox")
def push_pending_outbox():
    """兜底任务：扫描超时未发送的 outbox 记录并重投。

    W1 阶段只记录日志，确认定时链路通即可。
    """
    logger.info("push_pending_outbox 被调用（W1 占位，尚未实现推送）")
    return "not-implemented"
