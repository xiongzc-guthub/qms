"""质检方案相关模型。

一个质检方案由四部分组成：
1. 方案头（QcPlan）：名称、分类、状态、是否需要序列号等
2. 检验方式（QcPlanMethod）：首检/过程检/巡检/末检/入库检/出库检，各自全检或抽检
3. 检验项目（QcItem）：具体检验什么、标准是什么、用什么工具
4. 触发条件（QcPlan.trigger_config）：什么情况下必须首检

设计取舍：
- 检验项目用 JSON 数组存「适用检验方式」，而不是多对多表。原因是项目数量少（通常十几条），
  用 JSON 可以直接跟着方案一起保存，减少一次关联维护。
- 项目可引用项目库；方案自己的项目名称、标准和工具仍独立保存，不随库更新。
"""
from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from simple_history.models import HistoricalRecords

from .constants import (
    METHOD_CHOICES,
    PLAN_STATUS_CHOICES,
    STANDARD_CHOICES,
    TRIGGER_KEYS,
    default_trigger_config,
)

plan_no_validator = RegexValidator(
    regex=r"^[A-Za-z0-9_\-]{2,32}$",
    message="方案编号只能包含字母、数字、下划线和中划线，长度 2-32",
)


class PlanCategory(models.Model):
    """方案分类。用于给质检方案分组，例如「原料类」「过程类」「出货类」。"""

    name = models.CharField(
        "分类名称", max_length=64, unique=True,
        help_text="如 原料检、过程检、出货检",
    )
    code = models.CharField(
        "分类编码", max_length=32, blank=True,
        help_text="程序内识别用的短编码，可空",
    )
    sort = models.IntegerField("排序", default=0, help_text="数字越小越靠前")
    is_active = models.BooleanField("是否启用", default=True, help_text="停用后新建方案时不可选")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="记录创建时刻")

    class Meta:
        verbose_name = "方案分类"
        verbose_name_plural = "方案分类"
        ordering = ["sort", "id"]
        db_table_comment = "质检方案分类表。用于把方案按业务场景分组"

    def __str__(self):
        return self.name


class QcPlan(models.Model):
    """质检方案头。"""

    plan_no = models.CharField(
        "方案编号", max_length=32, unique=True, validators=[plan_no_validator],
        help_text="全局唯一，只能含字母数字下划线中划线，如 QP-RAW-001",
    )
    name = models.CharField("方案名称", max_length=128, help_text="便于业务人员识别的名称")
    category = models.ForeignKey(
        PlanCategory, verbose_name="方案分类", null=True, blank=True,
        on_delete=models.PROTECT, related_name="plans",
    )
    status = models.CharField(
        "状态", max_length=16, choices=PLAN_STATUS_CHOICES, default="DRAFT",
        help_text="草稿、启用、停用。只有启用的方案才能被检验单引用",
    )
    need_serial = models.BooleanField(
        "填写检验产品序列号", default=False,
        help_text="开启后检验时必须录入产品序列号，用于单件追溯",
    )
    default_unit = models.CharField(
        "默认单位", max_length=16, blank=True,
        help_text="检验数量默认单位，如 Pcs、片、卷",
    )
    guide_file = models.FileField(
        "检验依据", upload_to="qc_guide/%Y/%m/", blank=True,
        help_text="检验指导书文件，支持 PDF、Word、图片",
    )
    trigger_config = models.JSONField(
        "首检触发条件", default=default_trigger_config,
        help_text="键为条件代码，值为是否启用。满足任一启用的条件即需重做首检",
    )
    remark = models.TextField("备注", blank=True, help_text="补充说明，可空")

    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="创建人", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True)
    updated_at = models.DateTimeField("更新时间", auto_now=True)

    history = HistoricalRecords()

    class Meta:
        verbose_name = "质检方案"
        verbose_name_plural = "质检方案"
        ordering = ["-id"]
        db_table_comment = "质检方案主表。定义检什么、怎么检、什么情况要重新做首检"

    def __str__(self):
        return "%s %s" % (self.plan_no, self.name)

    def clean(self):
        """只保留白名单内的触发条件键，防止前端传来未知键污染配置。"""
        from django.core.exceptions import ValidationError

        if not isinstance(self.trigger_config, dict):
            raise ValidationError({"trigger_config": "触发条件必须是对象"})
        unknown = set(self.trigger_config) - set(TRIGGER_KEYS)
        if unknown:
            raise ValidationError({"trigger_config": "存在未知的触发条件键：%s" % ", ".join(sorted(unknown))})

    @property
    def method_labels(self):
        return [m.get_method_display() for m in self.methods.all()]

    def items_total(self):
        """检验项目数量。

        注意：不要写成同名的 item_count 属性。视图里用 annotate(item_count=...) 做统计，
        模型再定义一个同名 property 会与注解冲突，触发
        "property 'item_count' of 'QcPlan' object has no setter"。
        """
        return self.items.count()


class QcPlanMethod(models.Model):
    """方案的检验方式行。同一方案内每种检验方式只允许一行。"""

    plan = models.ForeignKey(
        QcPlan, verbose_name="所属方案", on_delete=models.CASCADE, related_name="methods"
    )
    method = models.CharField(
        "检验方式", max_length=16, choices=METHOD_CHOICES,
        help_text="首检、过程检、巡检、末检、入库检、出库检",
    )
    standard = models.CharField(
        "检验标准", max_length=16, choices=STANDARD_CHOICES, default="SAMPLE",
        help_text="全检或抽检",
    )
    need_inspector = models.BooleanField(
        "质检员检验", default=True,
        help_text="关闭表示由操作工自检，不占用质检员工时",
    )
    extra = models.JSONField(
        "扩展配置", default=dict, blank=True,
        help_text="预留字段，用于存放抽检比例等将来才需要的配置",
    )
    remark = models.CharField("备注", max_length=255, blank=True, help_text="补充说明")
    sort = models.IntegerField("排序", default=0, help_text="同一方案内的显示顺序")

    class Meta:
        verbose_name = "检验方式"
        verbose_name_plural = "检验方式"
        ordering = ["sort", "id"]
        db_table_comment = "质检方案的检验方式表。同一方案内每种检验方式只允许一行"
        constraints = [
            models.UniqueConstraint(fields=["plan", "method"], name="uniq_plan_method"),
        ]

    def __str__(self):
        return "%s-%s" % (self.plan_id, self.get_method_display())


class QcItem(models.Model):
    """检验项目。methods 存适用的检验方式代码列表，如 ["FIRST","PROCESS"]。"""

    plan = models.ForeignKey(
        QcPlan, verbose_name="所属方案", on_delete=models.CASCADE, related_name="items"
    )
    item_library = models.ForeignKey(
        "qc_item.QcItemLibrary", verbose_name="来源检验项目", null=True, blank=True,
        on_delete=models.PROTECT, related_name="plan_items",
        db_comment="来源检验项目库编号；为空表示手录，方案标准不随项目库更新",
        help_text="可选项目库来源；手录项留空。方案名称、标准和工具独立保存。",
    )
    name = models.CharField(
        "检验项目名称", max_length=128,
        help_text="要检的项，如 外观、尺寸、透光率",
    )
    standard = models.CharField(
        "标准", max_length=255,
        help_text="判定依据，如 无划痕、公差±0.05mm",
    )
    tool = models.CharField(
        "工具", max_length=64, blank=True,
        help_text="检验所用工具，如 目视、千分尺",
    )
    methods = models.JSONField(
        "适用检验方式", default=list, blank=True,
        help_text="该项目在哪些检验方式下要检，存检验方式代码数组",
    )
    remark = models.CharField("备注", max_length=255, blank=True, help_text="补充说明")
    sort = models.IntegerField("排序", default=0, help_text="同一方案内的显示顺序")

    class Meta:
        verbose_name = "检验项目"
        verbose_name_plural = "检验项目"
        ordering = ["sort", "id"]
        db_table_comment = "质检方案的检验项目表。定义具体检验内容与判定标准"

    def __str__(self):
        return self.name

    def clean(self):
        from django.core.exceptions import ValidationError

        allowed = {code for code, _ in METHOD_CHOICES}
        if not isinstance(self.methods, list):
            raise ValidationError({"methods": "适用检验方式必须是数组"})
        bad = set(self.methods) - allowed
        if bad:
            raise ValidationError({"methods": "存在非法检验方式：%s" % ", ".join(sorted(bad))})
