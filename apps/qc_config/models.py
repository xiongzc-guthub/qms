"""IQC/PQC 共用定义以及独立维护的本地工序。"""
from django.db import models


class ConfigEntry(models.Model):
    id = models.BigAutoField("主键", primary_key=True, db_comment="系统生成的主键")
    remark = models.CharField("备注", max_length=255, blank=True, db_comment="补充说明")
    is_active = models.BooleanField(
        "是否启用", default=True, db_comment="是否启用；停用不影响已有引用",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True, db_comment="记录创建时间")
    updated_at = models.DateTimeField("更新时间", auto_now=True, db_comment="最近一次更新时间")

    class Meta:
        abstract = True
        ordering = ["id"]


class NamedEntry(ConfigEntry):
    code = models.CharField("编码", max_length=64, blank=True, db_comment="业务编码；可留空")
    name = models.CharField("名称", max_length=128, unique=True, db_comment="业务名称；唯一且必填")

    class Meta(ConfigEntry.Meta):
        abstract = True
        constraints = [
            models.UniqueConstraint(
                fields=["code"], condition=~models.Q(code=""), name="%(class)s_code_uniq",
            ),
        ]

    def __str__(self):
        return self.name


class InspectionCategory(NamedEntry):
    class Meta(NamedEntry.Meta):
        verbose_name = "检验类别"
        verbose_name_plural = verbose_name
        db_table_comment = "公共检验类别定义；供 IQC、PQC 引用"


class CheckMethod(NamedEntry):
    class Meta(NamedEntry.Meta):
        verbose_name = "检查方法"
        verbose_name_plural = verbose_name
        db_table_comment = "公共检查方法定义；供 IQC、PQC 引用"


class ScrapAttribute(NamedEntry):
    class Meta(NamedEntry.Meta):
        verbose_name = "报废属性"
        verbose_name_plural = verbose_name
        db_table_comment = "报废属性定义；由报废类型引用"


class ScrapMethod(models.TextChoices):
    SINGLE = "SINGLE", "单件"
    BATCH = "BATCH", "批量"
    CHANGEOVER = "CHANGEOVER", "换型"


class ScrapType(NamedEntry):
    scrap_attribute = models.ForeignKey(
        ScrapAttribute, on_delete=models.PROTECT, related_name="scrap_types",
        verbose_name="报废属性", db_comment="关联的报废属性编号",
    )
    scrap_method = models.CharField(
        "历史报废方式", max_length=16, choices=ScrapMethod.choices, blank=True, default="",
        db_comment="历史报废方式；保留已有数据，新配置不再填写",
    )

    class Meta(NamedEntry.Meta):
        verbose_name = "报废类型"
        verbose_name_plural = verbose_name
        db_table_comment = "报废类型定义，记录对应报废属性"


class ProcessStep(NamedEntry):
    code = models.CharField("编码", max_length=64, unique=True, db_comment="本地工序编码；唯一且必填")

    class Meta(NamedEntry.Meta):
        verbose_name = "本地工序"
        verbose_name_plural = verbose_name
        db_table_comment = "QMS 独立维护的本地工序；供过程检验与工序报废规则引用"
        constraints = [models.CheckConstraint(condition=~models.Q(code=""), name="processstep_code_required")]


class ProcessScrapRule(ConfigEntry):
    code = models.CharField("编码", max_length=64, blank=True, default="", db_comment="工序报废规则业务编码")
    process = models.ForeignKey(
        ProcessStep, on_delete=models.PROTECT, related_name="scrap_rules",
        verbose_name="工序", db_comment="关联的本地工序编号",
    )
    scrap_type = models.ForeignKey(
        ScrapType, on_delete=models.PROTECT, related_name="process_rules",
        verbose_name="报废类型", db_comment="关联的报废类型编号；报废属性由类型带出",
    )

    class Meta(ConfigEntry.Meta):
        verbose_name = "工序报废规则"
        verbose_name_plural = verbose_name
        db_table_comment = "工序与允许的报废类型关联规则；不重复存储报废属性"
        constraints = [models.UniqueConstraint(fields=["process", "scrap_type"], name="process_scrap_type_uniq")]

    def __str__(self):
        return f"{self.process} / {self.scrap_type}"
