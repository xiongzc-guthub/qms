"""PQC 配置，不触发质检单。范围为空物料时是独立的通用范围。"""
from django.core.exceptions import ValidationError
from django.db import models, router, transaction
from django.db.models.functions import Lower, Trim

from apps.qc_config.models import InspectionCategory
from apps.qc_item.constants import VALUE_TYPE_CHOICES


SCOPE_FIELDS = ("material", "process_step", "inspection_category")
GROUP_SCOPE_FIELDS = (*SCOPE_FIELDS, "check_method")
_PROCESS_STEP_REQUIRED = "过程检类别必须选择工序。"
_OPTIONAL_STEP_COMMENT = "适用的工序；仅过程检类别必填，其他类别为空匹配无工序范围"


def missing_required_process_step(category, step_id):
    return step_id is None and category is not None and category.work_type == InspectionCategory.WorkType.PROCESS


def _validate_process_step(scope):
    if scope.process_step_id is None and scope.inspection_category_id and missing_required_process_step(
        scope.inspection_category, scope.process_step_id,
    ):
        raise ValidationError({"process_step": _PROCESS_STEP_REQUIRED})


class PqcConfiguration(models.Model):
    id = models.BigAutoField("主键", primary_key=True, db_comment="主键")
    code = models.CharField("编码", max_length=64, blank=True, default="", db_comment="过程检验配置业务编码")
    remark = models.CharField("备注", max_length=255, blank=True, db_comment="备注")
    is_active = models.BooleanField("是否启用", default=True, db_comment="配置自身的启用开关")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, db_comment="创建时间")
    updated_at = models.DateTimeField("更新时间", auto_now=True, db_comment="更新时间")

    class Meta:
        abstract = True


class PqcScope(PqcConfiguration):
    material = models.ForeignKey(
        "masterdata.Material", verbose_name="产品物料", on_delete=models.PROTECT,
        null=True, blank=True, related_name="+", db_comment="产品物料；空表示通用范围",
    )
    process_step = models.ForeignKey(
        "qc_config.ProcessStep", verbose_name="工序", on_delete=models.PROTECT,
        related_name="+", db_comment="适用的工序",
    )
    inspection_category = models.ForeignKey(
        "qc_config.InspectionCategory", verbose_name="检验类别", on_delete=models.PROTECT,
        related_name="+", db_comment="适用的检验类别",
    )

    class Meta:
        abstract = True

    @property
    def scope(self):
        return self.material_id, self.process_step_id, self.inspection_category_id

    @property
    def is_effective(self):
        return (
            self.is_active
            and (self.material_id is None or self.material.status == "ENABLED")
            and self.step_is_effective
            and self.inspection_category.is_active
        )

    @property
    def step_is_effective(self):
        return self.process_step.is_active


class PqcInspectionContentGroup(models.Model):
    id = models.BigAutoField("主键", primary_key=True, db_comment="记录唯一标识")
    material = models.ForeignKey(
        "masterdata.Material", verbose_name="产品物料", on_delete=models.PROTECT,
        null=True, blank=True, related_name="+", db_comment="适用的产品物料；为空表示通用范围",
    )
    process_step = models.ForeignKey(
        "qc_config.ProcessStep", verbose_name="工序", on_delete=models.PROTECT,
        null=True, blank=True, related_name="+", db_comment=_OPTIONAL_STEP_COMMENT,
    )
    inspection_category = models.ForeignKey(
        "qc_config.InspectionCategory", verbose_name="检验类别", on_delete=models.PROTECT,
        related_name="+", db_comment="适用的检验类别",
    )
    check_method = models.ForeignKey(
        "qc_config.CheckMethod", verbose_name="检查方法", on_delete=models.PROTECT,
        related_name="+", db_comment="组内检验项目采用的检查方法",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True, db_comment="记录创建时间")
    updated_at = models.DateTimeField("更新时间", auto_now=True, db_comment="记录最后修改时间")

    class Meta:
        verbose_name = "过程检验内容配置组"
        verbose_name_plural = verbose_name
        db_table_comment = "过程检验内容配置主表，按产品（空为通用）、工序、检验类别和检查方法组织项目；不控制启用状态"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=GROUP_SCOPE_FIELDS, condition=models.Q(material__isnull=False),
                name="pqc_group_unique_material",
            ),
            models.UniqueConstraint(
                fields=GROUP_SCOPE_FIELDS[1:], condition=models.Q(material__isnull=True),
                name="pqc_group_unique_common",
            ),
            models.UniqueConstraint(
                fields=("material", "inspection_category", "check_method"),
                condition=models.Q(material__isnull=False, process_step__isnull=True),
                name="pqc_group_unique_material_no_step",
            ),
            models.UniqueConstraint(
                fields=("inspection_category", "check_method"),
                condition=models.Q(material__isnull=True, process_step__isnull=True),
                name="pqc_group_unique_common_no_step",
            ),
        ]

    def clean(self):
        super().clean()
        _validate_process_step(self)

    def save(self, *args, **kwargs):
        _validate_process_step(self)
        return super().save(*args, **kwargs)


class PqcInspectionContent(PqcScope):
    process_step = models.ForeignKey(
        "qc_config.ProcessStep", verbose_name="工序", on_delete=models.PROTECT,
        null=True, blank=True, related_name="+", db_comment=_OPTIONAL_STEP_COMMENT,
    )
    group = models.ForeignKey(
        PqcInspectionContentGroup, verbose_name="检验内容配置组", on_delete=models.PROTECT,
        related_name="contents", db_comment="所属过程检验内容配置组；明细兼容字段与组范围一致",
    )
    item_library = models.ForeignKey(
        "qc_item.QcItemLibrary", verbose_name="来源库项目", on_delete=models.PROTECT,
        null=True, blank=True, related_name="+", db_comment="兼容旧接口的来源项目，判定信息保存在本行",
    )
    legacy_item_code = models.CharField("来源项目编码快照", max_length=32, blank=True, db_comment="首次引用时记录的库项目编码")
    legacy_name_conflict = models.BooleanField(
        "历史重名标记", default=False, editable=False,
        db_comment="迁移中已重名且保留原状的记录；改名或迁移范围后按新规则查重",
    )
    item_name = models.CharField("检验项目名称", max_length=128, db_comment="本配置内的检验项目名称")
    value_type = models.CharField("数据类型", max_length=16, choices=VALUE_TYPE_CHOICES, db_comment="数值、文本或选项")
    tool = models.CharField("检验工具", max_length=64, blank=True, db_comment="本配置采用的工具或量具")
    standard = models.CharField("判定标准", max_length=255, db_comment="本配置内生效的判定依据")
    upper_limit = models.DecimalField("上限", max_digits=18, decimal_places=6, null=True, blank=True, db_comment="数值型检验上限")
    lower_limit = models.DecimalField("下限", max_digits=18, decimal_places=6, null=True, blank=True, db_comment="数值型检验下限")
    unit = models.CharField("计量单位", max_length=16, blank=True, db_comment="检验结果的计量单位")
    is_key = models.BooleanField("是否关键项", default=False, db_comment="是否属于关键检验项目")
    check_method = models.ForeignKey(
        "qc_config.CheckMethod", verbose_name="检查方法", on_delete=models.PROTECT,
        related_name="+", db_comment="执行本项目采用的检查方法",
    )
    standard_override = models.CharField(
        "覆写判定标准", max_length=255, blank=True,
        db_comment="旧写接口的覆写原文；当前判定统一使用本行标准",
    )
    sort_order = models.PositiveIntegerField("排序", default=0, db_comment="数字越小越靠前")

    class Meta:
        verbose_name = "过程检验内容"
        verbose_name_plural = verbose_name
        db_table_comment = "过程检验内容明细，所属组定义适用范围及检查方法；保留平铺范围以兼容控制计划和作业解析"
        ordering = ["sort_order", "id"]
        constraints = [
            models.UniqueConstraint(
                Lower(Trim("item_name")), *SCOPE_FIELDS,
                condition=models.Q(material__isnull=False, legacy_name_conflict=False),
                name="pqc_content_unique_name_material",
            ),
            models.UniqueConstraint(
                Lower(Trim("item_name")), *SCOPE_FIELDS[1:],
                condition=models.Q(material__isnull=True, legacy_name_conflict=False),
                name="pqc_content_unique_name_common",
            ),
            models.UniqueConstraint(
                Lower(Trim("item_name")), "material", "inspection_category",
                condition=models.Q(material__isnull=False, process_step__isnull=True, legacy_name_conflict=False),
                name="pqc_content_unique_name_material_no_step",
            ),
            models.UniqueConstraint(
                Lower(Trim("item_name")), "inspection_category",
                condition=models.Q(material__isnull=True, process_step__isnull=True, legacy_name_conflict=False),
                name="pqc_content_unique_name_common_no_step",
            ),
        ]

    def clean(self):
        super().clean()
        _validate_process_step(self.group if self.group_id else self)

    def save(self, *args, **kwargs):
        # 旧调用仍可用平铺范围创建；显式组则是范围的唯一来源。
        scope_names = {name for field in ("group", *GROUP_SCOPE_FIELDS) for name in (field, f"{field}_id")}
        updated = kwargs.get("update_fields")
        if updated is not None and not scope_names.intersection(updated):
            return super().save(*args, **kwargs)
        alias = kwargs.get("using") or router.db_for_write(type(self), instance=self)
        groups = PqcInspectionContentGroup.objects.using(alias)
        with transaction.atomic(using=alias):
            if not self.group_id:
                selection = {f"{field}_id": getattr(self, f"{field}_id") for field in GROUP_SCOPE_FIELDS}
                group, _ = groups.get_or_create(**selection)
                self.group = group
            group = groups.select_for_update().get(pk=self.group_id)
            _validate_process_step(group)
            for field in GROUP_SCOPE_FIELDS:
                setattr(self, f"{field}_id", getattr(group, f"{field}_id"))
            if updated is not None:
                kwargs["update_fields"] = set(updated) | {"group", *GROUP_SCOPE_FIELDS}
            return super().save(*args, **kwargs)

    @property
    def is_effective(self):
        return super().is_effective and self.check_method.is_active

    @property
    def step_is_effective(self):
        if self.process_step_id is None:
            return not missing_required_process_step(self.inspection_category, None)
        return super().step_is_effective

    @property
    def effective_standard(self):
        return self.standard

    def __str__(self):
        return self.item_name


class PqcCategorySetting(PqcScope):
    class Meta:
        verbose_name = "过程检验类别配置"
        verbose_name_plural = verbose_name
        db_table_comment = "过程检验类别配置表，按产品和工序维护适用的检验类别"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=SCOPE_FIELDS, condition=models.Q(material__isnull=False),
                name="pqc_category_unique_material",
            ),
            models.UniqueConstraint(
                fields=SCOPE_FIELDS[1:], condition=models.Q(material__isnull=True),
                name="pqc_category_unique_common",
            ),
        ]

    def __str__(self):
        return self.inspection_category.name


class PqcControlPlan(PqcConfiguration):
    class Frequency(models.TextChoices):
        PER_BATCH = "per_batch", "每批"
        PER_SHIFT = "per_shift", "每班"
        PER_HOURS = "per_hours", "每隔指定小时数"
        PER_UNITS = "per_units", "每生产指定件数"

    category_setting = models.ForeignKey(
        PqcCategorySetting, verbose_name="检验类别配置", on_delete=models.PROTECT,
        related_name="control_plans", db_comment="关联同范围的检验类别配置",
    )
    content = models.ForeignKey(
        PqcInspectionContent, verbose_name="检验内容", on_delete=models.PROTECT,
        related_name="control_plans", db_comment="关联同范围的过程检验内容",
    )
    frequency_type = models.CharField(
        "检验频次类型", max_length=16, choices=Frequency.choices, db_comment="每批、每班、按小时或按件数",
    )
    frequency_interval = models.PositiveIntegerField(
        "频次间隔", default=1, db_comment="每批或每班固定为一；按小时或按件数时表示间隔数量",
    )
    sample_size = models.PositiveIntegerField("抽样量", db_comment="每次检验抽取的件数，须大于零")

    class Meta:
        verbose_name = "过程检验控制计划"
        verbose_name_plural = verbose_name
        db_table_comment = "过程检验控制计划表，维护同范围检验内容的频次和每次抽样量，不自动生成检验单"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["category_setting", "content", "frequency_type"], name="pqc_control_unique_frequency",
            ),
            models.CheckConstraint(
                condition=models.Q(frequency_interval__gte=1, sample_size__gte=1),
                name="pqc_control_positive_counts",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(frequency_type__in=["per_batch", "per_shift"], frequency_interval=1)
                    | models.Q(frequency_type="per_hours")
                    | models.Q(frequency_type="per_units", sample_size__lte=models.F("frequency_interval"))
                ),
                name="pqc_control_valid_frequency",
            ),
        ]

    @property
    def is_effective(self):
        return (
            self.is_active
            and self.category_setting.scope == self.content.scope
            and self.category_setting.is_effective
            and self.content.is_effective
        )

    def __str__(self):
        return f"{self.content} / {self.get_frequency_type_display()}"
