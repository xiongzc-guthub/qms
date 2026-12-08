"""采购到货、取样、按检查方法检验及操作审计。"""
from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class ExecutionRecord(models.Model):
    id = models.BigAutoField("主键", primary_key=True, db_comment="系统生成的记录主键")

    class Meta:
        abstract = True


class PurchaseArrival(ExecutionRecord):
    po_number = models.CharField("采购单号", max_length=64, db_comment="到货对应的采购订单编号")
    project_name = models.CharField("项目名称", max_length=128, blank=True, db_comment="采购到货所属项目名称")
    material = models.ForeignKey(
        "masterdata.Material", on_delete=models.PROTECT, related_name="purchase_arrivals",
        verbose_name="物料", db_comment="到货物料的主数据编号",
    )
    supplier_code = models.CharField("供应商编码", max_length=64, db_comment="到货时记录的供应商编码")
    supplier_name = models.CharField("供应商名称", max_length=128, blank=True, db_comment="到货时记录的供应商名称")
    expected_date = models.DateField("预计到货日期", null=True, blank=True, db_comment="预计到货日期；未提供时留空")
    received_qty = models.PositiveIntegerField(
        "实收数量", validators=[MinValueValidator(1)], db_comment="实际到货件数，必须大于零",
    )
    received_at = models.DateTimeField("到货时间", db_comment="实际收到该批物料的时间")
    lot_no = models.CharField("到货批次", max_length=64, blank=True, db_comment="实际收到的物料批次号")
    source_system = models.CharField("来源系统", max_length=32, default="manual", db_comment="到货记录来源，默认手工登记")
    external_id = models.CharField(
        "外部记录标识", max_length=128, blank=True,
        db_comment="来源系统中的到货记录标识；非空时同一来源不可重复",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
        verbose_name="登记人", db_comment="创建到货记录的用户编号",
    )
    created_at = models.DateTimeField("登记时间", auto_now_add=True, db_comment="创建到货记录的时间")

    class Meta:
        verbose_name = "采购到货单"
        verbose_name_plural = verbose_name
        db_table_comment = "采购到货单，保留物料批次、到货数量和来源"
        ordering = ["-received_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(received_qty__gt=0), name="iqce_arrival_qty_positive"),
            models.UniqueConstraint(
                fields=["source_system", "external_id"], condition=~models.Q(external_id=""),
                name="iqce_arrival_external_unique",
            ),
        ]

    def __str__(self):
        return f"{self.po_number} / {self.lot_no}"


class IncomingInspection(ExecutionRecord):
    class Status(models.TextChoices):
        PENDING = "PENDING", "待检验"
        OK = "OK", "合格"
        NG = "NG", "不合格"

    arrival = models.OneToOneField(
        PurchaseArrival, on_delete=models.PROTECT, related_name="inspection",
        verbose_name="采购到货单", db_comment="触发此来料检验的采购到货单编号",
    )
    number = models.CharField("检验单号", max_length=64, unique=True, db_comment="来料检验单号，单据内全局唯一")
    status = models.CharField(
        "检验状态", max_length=16, choices=Status.choices, default=Status.PENDING,
        db_comment="检验状态：待检验、合格或不合格",
    )
    sampled_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
        verbose_name="取样人", db_comment="确认取样的用户编号",
    )
    sampled_at = models.DateTimeField("取样时间", db_comment="确认取样并建立检验方法及样本的时间")
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True, blank=True,
        verbose_name="结单人", db_comment="结单用户编号，未结单时留空",
    )
    completed_at = models.DateTimeField("结单时间", null=True, blank=True, db_comment="检验结单的时间，未结单时留空")

    class Meta:
        verbose_name = "来料检验单"
        verbose_name_plural = verbose_name
        db_table_comment = "来料检验单，记录一张采购到货单的取样及检验结论"
        ordering = ["-sampled_at", "-id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=["PENDING", "OK", "NG"]), name="iqce_inspection_status_valid"),
        ]

    def __str__(self):
        return self.number


class InspectionMethod(ExecutionRecord):
    inspection = models.ForeignKey(
        IncomingInspection, on_delete=models.PROTECT, related_name="methods",
        verbose_name="来料检验单", db_comment="所属的来料检验单编号",
    )
    method_name = models.CharField("检查方法名称", max_length=128, db_comment="取样时采用的检查方法名称快照")
    sample_count = models.PositiveIntegerField(
        "取样数量", validators=[MinValueValidator(1)], db_comment="此检查方法的样本数量，须大于零",
    )
    items = models.JSONField("检验项目", default=list, blank=True, db_comment="取样时冻结的检验项目与判定要求列表")
    scope = models.JSONField("适用范围", default=list, blank=True, db_comment="此方法的检验配置范围快照列表")

    class Meta:
        verbose_name = "来料检查方法"
        verbose_name_plural = verbose_name
        db_table_comment = "来料检查方法执行记录，保存方法、检验项目快照及取样数量"
        ordering = ["id"]
        constraints = [
            models.CheckConstraint(condition=models.Q(sample_count__gt=0), name="iqce_method_sample_count_positive"),
        ]

    def __str__(self):
        return self.method_name


class InspectionSample(ExecutionRecord):
    class Result(models.TextChoices):
        OK = "OK", "合格"
        NG = "NG", "不合格"

    method = models.ForeignKey(
        InspectionMethod, on_delete=models.PROTECT, related_name="samples",
        verbose_name="检查方法", db_comment="执行该样本检验的检查方法记录编号",
    )
    number = models.PositiveIntegerField(
        "样本序号", validators=[MinValueValidator(1)], db_comment="检查方法内从一开始的样本序号",
    )
    results = models.JSONField("项目结果", default=dict, blank=True, db_comment="按检验项目保存的样本录入结果")
    result = models.CharField(
        "样本结论", max_length=2, blank=True, default="", choices=Result.choices,
        db_comment="样本总体结论：未判定、合格或不合格",
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+", null=True, blank=True,
        verbose_name="录入人", db_comment="最近录入样本结果的用户编号，未录入时留空",
    )
    recorded_at = models.DateTimeField("录入时间", null=True, blank=True, db_comment="最近录入样本结果的时间，未录入时留空")

    class Meta:
        verbose_name = "来料检验样本"
        verbose_name_plural = verbose_name
        db_table_comment = "来料检验样本，记录检查方法下单个样本的录入值和判定结论"
        ordering = ["number", "id"]
        constraints = [
            models.UniqueConstraint(fields=["method", "number"], name="iqce_sample_method_number_unique"),
            models.CheckConstraint(condition=models.Q(number__gt=0), name="iqce_sample_number_positive"),
            models.CheckConstraint(condition=models.Q(result__in=["", "OK", "NG"]), name="iqce_sample_result_valid"),
        ]


class InspectionAudit(ExecutionRecord):
    inspection = models.ForeignKey(
        IncomingInspection, on_delete=models.PROTECT, related_name="audit",
        verbose_name="来料检验单", db_comment="被操作的来料检验单编号",
    )
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
        verbose_name="操作人", db_comment="执行检验操作的用户编号",
    )
    action = models.CharField("操作类型", max_length=64, db_comment="执行的业务操作类型")
    before = models.JSONField("操作前快照", default=dict, blank=True, db_comment="业务对象变更前的结构化快照")
    after = models.JSONField("操作后快照", default=dict, blank=True, db_comment="业务对象变更后的结构化快照")
    reason = models.TextField("操作原因", blank=True, db_comment="操作原因；常规操作可留空")
    created_at = models.DateTimeField("操作时间", auto_now_add=True, db_comment="记录该审计操作的时间")

    class Meta:
        verbose_name = "来料检验操作审计"
        verbose_name_plural = verbose_name
        db_table_comment = "来料检验操作审计，保存操作人、时间及变更前后内容"
        ordering = ["-created_at", "-id"]


class InspectionAttachment(ExecutionRecord):
    sample = models.ForeignKey(
        InspectionSample, on_delete=models.PROTECT, related_name="attachments",
        verbose_name="检验样本", db_comment="附件所属的来料检验样本编号",
    )
    item_id = models.PositiveBigIntegerField(
        "冻结项目编号", db_comment="取样时冻结在样本所属检查方法中的点检项目编号，不引用当前配置",
    )
    filename = models.CharField("附件文件名", max_length=255, db_comment="上传时校验过的显示文件名，不是存储路径")
    content_type = models.CharField("文件类型", max_length=128, db_comment="服务端校验后识别的文件媒体类型")
    size = models.PositiveIntegerField("文件大小", db_comment="附件实际字节数，单文件最多 10 MiB")
    sha256 = models.CharField("文件摘要", max_length=64, db_comment="文件内容的 SHA-256 十六进制摘要，用于审计")
    content = models.BinaryField("附件内容", db_comment="私有附件二进制内容，仅可通过授权检验接口下载")
    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+",
        verbose_name="上传人", db_comment="上传附件的用户编号",
    )
    uploaded_at = models.DateTimeField("上传时间", auto_now_add=True, db_comment="上传附件的时间")
    deleted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name="+",
        verbose_name="移除人", db_comment="逻辑移除附件的用户编号；活动附件为空",
    )
    deleted_at = models.DateTimeField("移除时间", null=True, blank=True, db_comment="逻辑移除附件的时间；活动附件为空")

    class Meta:
        verbose_name = "来料检验样本项目附件"
        verbose_name_plural = verbose_name
        db_table_comment = "来料检验单下按样本与冻结点检项目关联的私有附件，移除后仍保留取证记录"
        ordering = ["id"]
        indexes = [models.Index(fields=["sample", "item_id", "deleted_at"], name="iqce_attachment_point_idx")]
        constraints = [
            models.CheckConstraint(condition=models.Q(item_id__gt=0), name="iqce_attachment_item_positive"),
            models.CheckConstraint(condition=models.Q(size__gt=0, size__lte=10 * 1024 * 1024), name="iqce_attachment_size_valid"),
            models.CheckConstraint(condition=(models.Q(deleted_at__isnull=True, deleted_by__isnull=True) |
                                              models.Q(deleted_at__isnull=False, deleted_by__isnull=False)),
                                   name="iqce_attachment_deletion_valid"),
        ]
