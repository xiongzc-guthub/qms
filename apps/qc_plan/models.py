"""质检方案相关模型。

一个质检方案由四部分组成：
1. 方案头（QcPlan）：名称、分类、状态、是否需要序列号等
2. 检验方式（QcPlanMethod）：首检/过程检/巡检/末检/入库检/出库检，各自全检或抽检
3. 检验项目（QcItem）：具体检验什么、标准是什么、用什么工具
4. 触发条件（QcPlan.trigger_config）：什么情况下必须首检

设计取舍：
- 检验项目用 JSON 数组存「适用检验方式」，而不是多对多表。原因是项目数量少（通常十几条），
  用 JSON 可以直接跟着方案一起保存，减少一次关联维护；将来若需要跨方案复用项目，再拆表。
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

    name = models.CharField("分类名称", max_length=64, unique=True)
    code = models.CharField("分类编码", max_length=32, blank=True)
    sort = models.IntegerField("排序", default=0)
    is_active = models.BooleanField("是否启用", default=True)
    created_at = models.DateTimeField("创建时间", auto_now_add=True)

    class Meta:
        verbose_name = "方案分类"
        verbose_name_plural = "方案分类"
        ordering = ["sort", "id"]

    def __str__(self):
        return self.name


class QcPlan(models.Model):
    """质检方案头。"""

    plan_no = models.CharField(
        "方案编号", max_length=32, unique=True, validators=[plan_no_validator]
    )
    name = models.CharField("方案名称", max_length=128)
    category = models.ForeignKey(
        PlanCategory, verbose_name="方案分类", null=True, blank=True,
        on_delete=models.PROTECT, related_name="plans",
    )
    status = models.CharField(
        "状态", max_length=16, choices=PLAN_STATUS_CHOICES, default="DRAFT"
    )
    need_serial = models.BooleanField("填写检验产品序列号", default=False)
    default_unit = models.CharField("默认单位", max_length=16, blank=True)
    guide_file = models.FileField("检验依据", upload_to="qc_guide/%Y/%m/", blank=True)
    trigger_config = models.JSONField("首检触发条件", default=default_trigger_config)
    remark = models.TextField("备注", blank=True)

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
    method = models.CharField("检验方式", max_length=16, choices=METHOD_CHOICES)
    standard = models.CharField("检验标准", max_length=16, choices=STANDARD_CHOICES, default="SAMPLE")
    need_inspector = models.BooleanField("质检员检验", default=True)
    extra = models.JSONField("扩展配置", default=dict, blank=True)
    remark = models.CharField("备注", max_length=255, blank=True)
    sort = models.IntegerField("排序", default=0)

    class Meta:
        verbose_name = "检验方式"
        verbose_name_plural = "检验方式"
        ordering = ["sort", "id"]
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
    name = models.CharField("检验项目名称", max_length=128)
    standard = models.CharField("标准", max_length=255)
    tool = models.CharField("工具", max_length=64, blank=True)
    methods = models.JSONField("适用检验方式", default=list, blank=True)
    remark = models.CharField("备注", max_length=255, blank=True)
    sort = models.IntegerField("排序", default=0)

    class Meta:
        verbose_name = "检验项目"
        verbose_name_plural = "检验项目"
        ordering = ["sort", "id"]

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
