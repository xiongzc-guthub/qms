"""报废确认工作单、决策留痕以及独立的本地模拟回传凭证。"""
from django.conf import settings
from django.db import models
from django.db.models import F, Q


class ScrapStatus(models.TextChoices):
    PENDING = "PENDING", "待确认"
    REVIEW = "REVIEW", "待复判"
    COMPLETED = "COMPLETED", "已完成"


class ScrapDecision(models.TextChoices):
    CONFIRMED = "CONFIRMED", "确认报废"
    REJECTED = "REJECTED", "驳回报废"


class ScrapAction(models.TextChoices):
    CONFIRM = "CONFIRM", "确认报废"
    TRANSFER = "TRANSFER", "转复判"
    REJECT = "REJECT", "复判驳回"


class ScrapConfirmation(models.Model):
    id = models.BigAutoField("主键", primary_key=True, db_comment="QMS 报废确认工作单主键")
    scrap_no = models.CharField("报废单号", max_length=80, unique=True, db_comment="报废申报记录唯一业务编号")
    source_system = models.CharField("数据来源", max_length=24, default="SYNTHETIC", db_comment="当前只使用 SYNTHETIC 虚构来源")
    task_card_no = models.CharField("任务卡号", max_length=120, db_index=True, db_comment="扫码按此任务卡编号精确匹配；同一任务卡可有多张报废单")
    work_order_no = models.CharField("工单号", max_length=120, blank=True, db_comment="申报时工单编号快照")
    product_code = models.CharField("产品编码", max_length=120, db_comment="申报时产品编码快照")
    product_name = models.CharField("产品名称", max_length=180, db_comment="申报时产品名称快照")
    product_spec = models.CharField("产品规格", max_length=180, blank=True, db_comment="申报时产品规格快照")
    drawing_no = models.CharField("图号", max_length=120, blank=True, db_comment="申报时产品图纸编号快照")
    process_name = models.CharField("工序", max_length=120, db_comment="申报时工序名称快照")
    scrap_type = models.CharField("报废类型", max_length=120, db_comment="申报时的报废类型名称快照")
    declared_quantity = models.DecimalField("申报数量", max_digits=14, decimal_places=3, db_comment="申报报废的原始数量，必须大于零")
    unit = models.CharField("计量单位", max_length=32, db_comment="申报时的数量单位快照")
    declared_reason = models.CharField("申报原因", max_length=500, db_comment="申请报废时填写的原始原因")
    applicant = models.CharField("申请人", max_length=120, db_comment="申报人员显示名称快照")
    declared_at = models.DateTimeField("申报时间", db_comment="申报记录的原始业务时间")
    status = models.CharField("处理状态", max_length=16, choices=ScrapStatus.choices, default=ScrapStatus.PENDING,
                              db_comment="待确认、待复判或已完成")
    decision = models.CharField("最终结论", max_length=16, choices=ScrapDecision.choices, blank=True, default="",
                                db_comment="待处理时为空，完成后为确认或驳回")
    confirmed_quantity = models.DecimalField("确认数量", max_digits=14, decimal_places=3, null=True, blank=True,
                                             db_comment="仅最终确认时写入；不得超过申报数量")
    decision_reason = models.CharField("最终处理原因", max_length=500, blank=True, default="",
                                       db_comment="最终确认或驳回原因；转复判原因保留于操作审计")
    completed_at = models.DateTimeField("完成时间", null=True, blank=True, db_comment="QMS 中作出最终决定的时间")
    updated_at = models.DateTimeField("更新时间", auto_now=True, db_comment="QMS 工作单最近写入时间")

    class Meta:
        verbose_name = "报废确认工作单"
        verbose_name_plural = verbose_name
        db_table_comment = "QMS 报废申报快照及确认结果；不代表 MES 完成或实际库存处置"
        ordering = ["-declared_at", "-id"]
        indexes = [models.Index(fields=["status", "-declared_at", "-id"], name="scrap_status_declared_idx")]
        constraints = [
            models.CheckConstraint(condition=Q(declared_quantity__gt=0), name="scrap_declared_positive"),
            models.CheckConstraint(
                condition=(Q(status__in=[ScrapStatus.PENDING, ScrapStatus.REVIEW], decision="", decision_reason="",
                             confirmed_quantity__isnull=True, completed_at__isnull=True) |
                           (Q(status=ScrapStatus.COMPLETED, completed_at__isnull=False) & ~Q(decision_reason="") &
                            (Q(decision=ScrapDecision.REJECTED, confirmed_quantity__isnull=True) |
                             Q(decision=ScrapDecision.CONFIRMED, confirmed_quantity__isnull=False,
                               confirmed_quantity__gt=0, confirmed_quantity__lte=F("declared_quantity"))))),
                name="scrap_consistent_outcome",
            ),
        ]


class ScrapTransitionAudit(models.Model):
    id = models.BigAutoField("主键", primary_key=True, db_comment="报废状态操作审计记录主键")
    confirmation = models.ForeignKey(ScrapConfirmation, on_delete=models.PROTECT, related_name="audit_history",
                                     verbose_name="报废确认工作单", db_comment="发生操作的报废确认工作单编号")
    action = models.CharField("操作", max_length=16, choices=ScrapAction.choices, db_comment="确认报废、转复判或复判驳回")
    from_status = models.CharField("原状态", max_length=16, choices=ScrapStatus.choices, db_comment="提交成功前的工作单状态")
    to_status = models.CharField("新状态", max_length=16, choices=ScrapStatus.choices, db_comment="提交成功后的工作单状态")
    reason = models.CharField("操作原因", max_length=500, db_comment="操作人提交的必填原因")
    confirmed_quantity = models.DecimalField("本次确认数量", max_digits=14, decimal_places=3, null=True, blank=True,
                                             db_comment="仅确认动作记录数量，其他动作始终为空")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True,
                              related_name="scrap_actions", verbose_name="操作账号", db_comment="操作账号删除后保留显示名和账号快照")
    operator = models.CharField("操作人", max_length=150, db_comment="执行操作时的显示名快照")
    operator_username = models.CharField("操作账号快照", max_length=150, db_comment="执行操作时的登录名快照")
    created_at = models.DateTimeField("操作时间", db_comment="操作提交的业务时间")

    class Meta:
        verbose_name = "报废处理操作审计"
        verbose_name_plural = verbose_name
        db_table_comment = "报废确认状态变化历史，独立于 MES 模拟回传凭证"
        ordering = ["created_at", "id"]
        constraints = [models.UniqueConstraint(fields=["confirmation", "from_status"], name="uq_scrap_audit_from_status")]


class ScrapSimulationReceipt(models.Model):
    MODE = "SIMULATION"
    STATE = "MOCK_RECORDED"

    id = models.BigAutoField("主键", primary_key=True, db_comment="本地模拟回传记录主键")
    confirmation = models.OneToOneField(ScrapConfirmation, on_delete=models.PROTECT, related_name="simulation_receipt",
                                        verbose_name="报废确认工作单", db_comment="每张已形成结论的工作单最多一条模拟回传")
    receipt_no = models.CharField("模拟回执编号", max_length=48, unique=True, db_comment="本地生成的唯一模拟凭证号，也是本次模拟事件的幂等标识")
    mode = models.CharField("回传模式", max_length=16, default=MODE, editable=False, db_comment="固定 SIMULATION，从未发送真实 MES")
    state = models.CharField("模拟状态", max_length=16, default=STATE, editable=False, db_comment="固定 MOCK_RECORDED，仅表示本地模拟载荷已保存")
    payload = models.JSONField("模拟回传载荷", db_comment="本地保存的模拟事件快照，不发送给 MES、不触发库存变更")
    recorded_at = models.DateTimeField("模拟记录时间", db_comment="仅表示本地记录模拟载荷的时间，不是外部签收时间")

    class Meta:
        verbose_name = "报废本地模拟回传凭证"
        verbose_name_plural = verbose_name
        db_table_comment = "报废最终结论的本地模拟出站快照；没有外部传输、MES 确认或库存处理"
        constraints = [models.CheckConstraint(condition=Q(mode="SIMULATION", state="MOCK_RECORDED"),
                                              name="scrap_local_simulation_only")]
