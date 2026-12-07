"""物料主数据模型。

设计说明：
1. 物料分类是树形结构（自关联 parent），支持多级，如「光学元件 > 镜片 > 蓝宝石」。
2. 物料类型与物料分类是两回事：类型决定业务规则（原料做 IQC、成品做 OQC），
   分类决定业务归属。两者正交，所以都保留。
3. 质量属性（是否免检、AQL、保质期等）放在主表上。这个系统独立运行期间
   由 QMS 自己维护；将来对接 ERP 时，基础信息改为只读同步，质量属性仍在本地维护。
4. 编码支持自动生成也允许手改，唯一性由数据库约束保证。
"""
from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from simple_history.models import HistoricalRecords

from .constants import (
    CODE_PREFIX,
    MATERIAL_STATUS_CHOICES,
    MATERIAL_TYPE_CHOICES,
)

material_code_validator = RegexValidator(
    regex=r"^[A-Za-z0-9_\-.]{2,64}$",
    message="物料编码只能包含字母、数字、下划线、中划线和小数点，长度 2-64",
)


class MaterialCategory(models.Model):
    """物料分类。树形结构，支持无限层级。"""

    name = models.CharField("分类名称", max_length=64, help_text="如 光学元件、镜片、蓝宝石")
    code = models.CharField(
        "分类编码", max_length=32, blank=True,
        help_text="程序内识别用的短编码，可空",
    )
    parent = models.ForeignKey(
        "self", verbose_name="上级分类", null=True, blank=True,
        on_delete=models.PROTECT, related_name="children",
        help_text="为空表示顶级分类",
    )
    path_name = models.CharField(
        "层级路径", max_length=255, blank=True,
        help_text="自动维护，如 光学元件/镜片/蓝宝石，便于列表展示与模糊搜索",
    )
    level = models.IntegerField("层级", default=1, help_text="顶级为 1，逐级递增")
    sort = models.IntegerField("排序", default=0, help_text="同一上级下数字越小越靠前")
    is_active = models.BooleanField("是否启用", default=True, help_text="停用后新建物料时不可选")
    remark = models.CharField("备注", max_length=255, blank=True, help_text="补充说明")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="记录创建时刻")
    updated_at = models.DateTimeField("更新时间", auto_now=True, help_text="最后一次修改时刻")

    class Meta:
        verbose_name = "物料分类"
        verbose_name_plural = "物料分类"
        ordering = ["sort", "id"]
        db_table_comment = "物料分类表。树形结构，多级分类，用于物料归类与统计"

    def __str__(self):
        return self.path_name or self.name

    def save(self, *args, **kwargs):
        """保存时自动计算层级与路径，避免手工维护出错。"""
        if self.parent_id:
            try:
                parent = MaterialCategory.objects.get(pk=self.parent_id)
                self.level = parent.level + 1
                self.path_name = "%s/%s" % (parent.path_name or parent.name, self.name)
            except MaterialCategory.DoesNotExist:
                self.level = 1
                self.path_name = self.name
        else:
            self.level = 1
            self.path_name = self.name
        super().save(*args, **kwargs)


class Material(models.Model):
    """物料主数据。覆盖原料、半成品、成品、辅料、包材。"""

    # ---- 标识信息 ----
    code = models.CharField(
        "物料编码", max_length=64, unique=True,
        validators=[material_code_validator],
        help_text="全局唯一。默认按类型自动生成，允许手工改",
    )
    name = models.CharField("物料名称", max_length=200, help_text="如 6 寸蓝宝石晶片")
    material_type = models.CharField(
        "物料类型", max_length=16, choices=MATERIAL_TYPE_CHOICES, default="RAW",
        help_text="决定业务规则：原料做入库检、成品做出库检、辅料通常免检",
    )
    spec = models.CharField(
        "规格型号", max_length=255, blank=True,
        help_text="如 Φ150mm × 0.5mm",
    )
    drawing_no = models.CharField(
        "图号", max_length=64, blank=True,
        help_text="有图纸的填图号，可空",
    )
    category = models.ForeignKey(
        MaterialCategory, verbose_name="物料分类", null=True, blank=True,
        on_delete=models.PROTECT, related_name="materials",
        help_text="树形多级分类，如 光学元件/镜片/蓝宝石",
    )
    brand = models.CharField(
        "品牌/厂牌", max_length=64, blank=True,
        help_text="物料品牌，可空",
    )

    # ---- 计量信息 ----
    unit = models.CharField(
        "基本单位", max_length=16, default="Pcs",
        help_text="最小计量单位，如 Pcs、片、卷、kg",
    )
    unit_convert = models.CharField(
        "单位换算", max_length=128, blank=True,
        help_text="换算关系说明，如 1 卷 = 100 片；可空",
    )
    net_weight = models.DecimalField(
        "净重", max_digits=18, decimal_places=6, null=True, blank=True,
        help_text="单件净重，单位 kg，可空",
    )
    gross_weight = models.DecimalField(
        "毛重", max_digits=18, decimal_places=6, null=True, blank=True,
        help_text="含包装重量，单位 kg，可空",
    )

    # ---- 质量属性 ----
    is_free_pass = models.BooleanField(
        "是否免检", default=False,
        help_text="开启后该物料不需要开检验单，来料直接入库",
    )
    is_key_part = models.BooleanField(
        "是否关键件", default=False,
        help_text="关键件检验不合格时必须走升级处理流程",
    )
    need_serial = models.BooleanField(
        "是否需序列号", default=False,
        help_text="开启后该物料的检验必须录入单件序列号，用于追溯",
    )
    aql_level = models.CharField(
        "AQL 等级", max_length=16, blank=True,
        help_text="抽样检验的可接受质量限，如 0.65、1.0、2.5；可空",
    )
    shelf_life_days = models.IntegerField(
        "保质期天数", null=True, blank=True,
        help_text="有保质期的物料填天数，如胶水填 180；无保质期留空",
    )
    default_plan = models.ForeignKey(
        "qc_plan.QcPlan", verbose_name="默认质检方案", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="default_for_materials",
        help_text="开检验单时自动带出的质检方案，可空",
    )

    # ---- 管理信息 ----
    status = models.CharField(
        "状态", max_length=16, choices=MATERIAL_STATUS_CHOICES, default="ENABLED",
        help_text="启用、停用、草稿。停用后不可用于新建单据",
    )
    effective_date = models.DateField(
        "生效日期", null=True, blank=True,
        help_text="物料启用日期，可空",
    )
    expire_date = models.DateField(
        "失效日期", null=True, blank=True,
        help_text="物料停用日期，用于换版场景，可空",
    )
    remark = models.TextField("备注", blank=True, help_text="补充说明，可空")

    # ---- 审计 ----
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="创建人", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
        help_text="记录是谁新建了这条物料",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="记录创建时刻")
    updated_at = models.DateTimeField("更新时间", auto_now=True, help_text="最后一次修改时刻")

    history = HistoricalRecords()

    class Meta:
        verbose_name = "物料主数据"
        verbose_name_plural = "物料主数据"
        ordering = ["-id"]
        db_table_comment = (
            "物料主数据表。定义全部物料的基础信息与质量属性，"
            "是质检方案与检验单的物料来源"
        )

    def __str__(self):
        return "%s %s" % (self.code, self.name)

    @staticmethod
    def next_code(material_type):
        """按类型生成下一个可用编码。

        规则：前缀 + 6 位流水号，例如原料 MAT-000001。
        生成后仍允许用户手工修改。
        """
        prefix = CODE_PREFIX.get(material_type, "MAT")
        head = "%s-" % prefix
        # 取该前缀下最大的流水号，避免与已有的手工编号冲突
        last = (
            Material.objects.filter(code__startswith=head)
            .order_by("-code")
            .values_list("code", flat=True)
            .first()
        )
        seq = 1
        if last:
            tail = last[len(head):]
            if tail.isdigit():
                seq = int(tail) + 1
        return "%s%06d" % (head, seq)
