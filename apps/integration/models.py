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

    topic = models.CharField(
        "主题", max_length=64,
        help_text="消息类型标识，如 QC_RESULT_PUSH",
    )
    ref_no = models.CharField(
        "业务单号", max_length=64, db_index=True,
        help_text="对应的质检单号，用于去重与追踪",
    )
    payload = models.JSONField("报文", help_text="要推送给 MES 的完整 JSON 内容")
    status = models.CharField(
        "状态", max_length=16, choices=STATUS_CHOICES, default="PENDING",
        help_text="待发送、已发送、失败待重试、超过重试上限",
    )
    retry_count = models.IntegerField("重试次数", default=0, help_text="已尝试发送的次数")
    next_retry_at = models.DateTimeField(
        "下次重试时间", null=True, blank=True,
        help_text="定时任务据此判断何时重新投递",
    )
    last_error = models.TextField("最近错误", blank=True, help_text="最后一次失败的报错信息")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="消息生成时刻")
    updated_at = models.DateTimeField("更新时间", auto_now=True, help_text="最后一次状态变更时刻")

    class Meta:
        verbose_name = "发件箱"
        verbose_name_plural = "发件箱"
        ordering = ["-created_at"]
        db_table_comment = "发件箱表。与 MES 对接时的待发消息，保证业务数据推送不丢"
        indexes = [models.Index(fields=["status", "next_retry_at"])]

    def __str__(self):
        return "%s %s" % (self.topic, self.ref_no)


class InboundLog(models.Model):
    """MES 送检请求留痕。"""

    request_id = models.CharField(
        "请求ID", max_length=64, unique=True,
        help_text="MES 侧生成的请求唯一标识，用于幂等去重",
    )
    inspection_type = models.CharField(
        "检验类型", max_length=24,
        help_text="MES 请求的检验业务类型代码",
    )
    source_no = models.CharField(
        "来源单号", max_length=64,
        help_text="MES 侧触发本次送检的单据号",
    )
    raw_payload = models.JSONField("原始报文", help_text="收到的完整请求体，便于事后排查")
    result_code = models.IntegerField("返回码", default=0, help_text="0 表示处理成功")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="收到请求的时刻")

    class Meta:
        verbose_name = "来件日志"
        verbose_name_plural = "来件日志"
        ordering = ["-created_at"]
        db_table_comment = "来件日志表。MES 每次送检请求的留痕，用于对账与排查"
