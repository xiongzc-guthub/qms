"""与 MES 对接的集成模型。

W7 联调周启用。设计说明：
- Outbox 保证「不丢」：写业务数据时同事务落一条待发记录。
- Celery 保证「够快」：事务提交后立即投递任务。
- 定时任务保证「兜底」：每分钟扫超时未发的记录重新投递。
"""
from django.db import models


class Outbox(models.Model):
    """事务性发件箱。"""

    STATUS_CHOICES = (
        ("PENDING", "待发送"),
        ("SENT", "已发送"),
        ("FAILED", "失败待重试"),
        ("DEAD", "超过重试上限"),
    )

    topic = models.CharField("主题", max_length=64)
    ref_no = models.CharField("业务单号", max_length=64, db_index=True)
    payload = models.JSONField("报文")
    status = models.CharField("状态", max_length=16, choices=STATUS_CHOICES, default="PENDING")
    retry_count = models.IntegerField("重试次数", default=0)
    next_retry_at = models.DateTimeField("下次重试时间", null=True, blank=True)
    last_error = models.TextField("最近错误", blank=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    class Meta:
        verbose_name = "发件箱"
        verbose_name_plural = "发件箱"
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "next_retry_at"])]

    def __str__(self):
        return "%s %s" % (self.topic, self.ref_no)


class InboundLog(models.Model):
    """MES 送检请求留痕。"""

    request_id = models.CharField("请求ID", max_length=64, unique=True)
    inspection_type = models.CharField("检验类型", max_length=24)
    source_no = models.CharField("来源单号", max_length=64)
    raw_payload = models.JSONField("原始报文")
    result_code = models.IntegerField("返回码", default=0)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "来件日志"
        verbose_name_plural = "来件日志"
        ordering = ["-created_at"]
