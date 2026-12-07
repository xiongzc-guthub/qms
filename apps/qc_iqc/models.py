"""独立维护的来料检验配置，不依赖 MES 在线接口。"""
from decimal import Decimal

from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q

from apps.qc_item.constants import VALUE_TYPE_CHOICES


class IqcDefinition(models.Model):
    id = models.BigAutoField("主键", primary_key=True, db_comment="记录唯一标识")
    code = models.CharField("编码", max_length=64, blank=True, default="", db_comment="来料检验配置业务编码")
    is_active = models.BooleanField("是否启用", default=True, db_comment="是否启用此来料检验配置")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, db_comment="记录创建时间")
    updated_at = models.DateTimeField("更新时间", auto_now=True, db_comment="记录最后修改时间")

    class Meta:
        abstract = True


class IqcContentGroup(IqcDefinition):
    material = models.ForeignKey(
        "masterdata.Material", on_delete=models.PROTECT, null=True, blank=True, verbose_name="物料",
        db_comment="来料检验内容配置适用物料，为空表示通用配置",
    )
    category = models.ForeignKey(
        "qc_config.InspectionCategory", on_delete=models.PROTECT, verbose_name="检验类别",
        db_comment="检验类别定义标识",
    )
    check_method = models.ForeignKey(
        "qc_config.CheckMethod", on_delete=models.PROTECT, verbose_name="检查方法",
        db_comment="检查方法定义标识",
    )
    remark = models.TextField("备注", blank=True, db_comment="来料检验配置的补充说明")
    is_required = models.BooleanField("是否必检", default=True, db_comment="该配置是否要求必须检验")

    class Meta:
        verbose_name = "来料检验内容配置"
        verbose_name_plural = "来料检验内容配置"
        db_table_comment = "来料检验配置主表，按物料、检验类别及检查方法维护；物料为空表示通用"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["material", "category", "check_method"], name="uq_iqc_group_selection"),
            models.UniqueConstraint(
                fields=["category", "check_method"], condition=Q(material__isnull=True), name="uq_iqc_group_general",
            ),
        ]


class IqcContent(IqcDefinition):
    group = models.ForeignKey(
        IqcContentGroup, on_delete=models.PROTECT, related_name="contents", verbose_name="来料检验内容配置",
        db_comment="所属来料检验内容配置主表标识",
    )
    item = models.ForeignKey(
        "qc_item.QcItemLibrary", on_delete=models.PROTECT, verbose_name="检验项目", null=True, blank=True,
        db_comment="原检验项目库标识，仅为兼容和追溯历史来源；本地定义时为空",
    )
    item_code = models.CharField(
        "来源项目编码", max_length=32, blank=True, null=True, db_comment="引用时的项目库编码快照，本地定义时为空",
    )
    item_name = models.CharField("点检项目", max_length=128, db_comment="本配置独立维护的点检项目名称")
    value_type = models.CharField(
        "判定方式", max_length=16, choices=VALUE_TYPE_CHOICES, default="NUMERIC", db_comment="本配置的结果判定数据类型",
    )
    tool = models.CharField("检验工具", max_length=64, blank=True, db_comment="本配置的检查工具")
    standard = models.CharField("判定标准", max_length=255, blank=True, db_comment="本配置的点检判定标准")
    upper_limit = models.DecimalField(
        "上限", max_digits=18, decimal_places=6, blank=True, null=True, db_comment="数值判定的上限，可留空",
    )
    lower_limit = models.DecimalField(
        "下限", max_digits=18, decimal_places=6, blank=True, null=True, db_comment="数值判定的下限，可留空",
    )
    unit = models.CharField("单位", max_length=16, blank=True, db_comment="本配置点检结果的计量单位")
    is_key = models.BooleanField("是否关键项", default=False, db_comment="此点检项目是否为关键项")
    inspection_requirement = models.TextField(
        "检验要求覆写", blank=True,
        help_text="可填写该物料的特殊要求，留空则使用本配置的判定标准。",
        db_comment="当前物料检验要求的覆写文本，空值表示使用本配置判定标准",
    )

    enabled_at = models.DateTimeField(
        "启用时间", null=True, blank=True,
        help_text="留空表示未指定；此字段仅作记录，不自动改动启用状态。",
        db_comment="点检项目启用时间记录，为空表示未指定，不改变启用状态",
    )

    class Meta:
        verbose_name = "来料检验内容"
        verbose_name_plural = "来料检验内容"
        db_table_comment = "来料检验内容明细，按配置组维护点检项目和检验要求"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["group", "item"], name="uq_iqc_content_group_item"),
        ]

    @property
    def material(self):
        return self.group.material

    @property
    def category(self):
        return self.group.category

    @property
    def check_method(self):
        return self.group.check_method

    @property
    def effective_inspection_requirement(self):
        return self.inspection_requirement or self.standard


class IqcSamplingRatio(IqcDefinition):
    material = models.ForeignKey(
        "masterdata.Material", on_delete=models.PROTECT, null=True, blank=True, verbose_name="物料",
        help_text="留空表示该检验类别的通用规则；启用的物料专用规则优先。",
        db_comment="抽检规则适用的物料主数据标识，为空表示通用规则",
    )
    category = models.ForeignKey(
        "qc_config.InspectionCategory", on_delete=models.PROTECT, verbose_name="检验类别",
        db_comment="抽检规则适用的检验类别定义标识",
    )
    ratio_percent = models.DecimalField(
        "抽检比例（%）", max_digits=5, decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01")), MaxValueValidator(Decimal("100"))],
        help_text="填写百分数，例如 10 表示抽检 10%；范围 0.01～100.00。",
        db_comment="固定抽检百分数，大于零且不超过百分之百",
    )
    aql_mark = models.CharField(
        "AQL 标记", max_length=32, blank=True,
        help_text="仅作记录，不等于标准抽样方案，不据此计算样本量或接收、拒收数。",
        db_comment="可选的 AQL 参考标记，不代表执行标准抽样方案",
    )

    class Meta:
        verbose_name = "来料抽检比例"
        verbose_name_plural = "来料抽检比例"
        db_table_comment = "来料固定比例抽检配置，支持物料专用规则与按类别回退的通用规则"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["material", "category"], name="uq_iqc_sampling_material_category"),
            models.UniqueConstraint(
                fields=["category"], condition=Q(material__isnull=True), name="uq_iqc_sampling_general_category",
            ),
            models.CheckConstraint(
                condition=Q(ratio_percent__gt=0, ratio_percent__lte=100), name="ck_iqc_sampling_ratio_percent",
            ),
        ]

    @classmethod
    def resolve_for(cls, *, material_id, category_id):
        """给定物料与类别，返回启用的专用规则；找不到时回退到通用规则。"""
        active = cls.objects.filter(category_id=category_id, is_active=True)
        if material_id is not None:
            specific = active.filter(material_id=material_id).first()
            if specific is not None:
                return specific
        return active.filter(material__isnull=True).first()


class IqcMaterialAttribute(IqcDefinition):
    material = models.ForeignKey(
        "masterdata.Material", on_delete=models.PROTECT, verbose_name="物料",
        db_comment="原材料检验属性适用的物料主数据标识",
    )
    name = models.CharField("检验属性名称", max_length=128, db_comment="同一物料下唯一的检验属性名称")
    remark = models.TextField("备注", blank=True, db_comment="检验属性的补充说明")

    class Meta:
        verbose_name = "原材料检验属性"
        verbose_name_plural = "原材料检验属性"
        db_table_comment = "原材料检验属性配置，按物料记录属性名称及备注"
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["material", "name"], name="uq_iqc_material_attribute"),
        ]
