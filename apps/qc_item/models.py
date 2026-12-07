"""检验项目库模型。

解决的问题：
W2 的校验项目（apps.qc_plan.models.QcItem）是挂在某个质检方案下面的子表，
同一条「外观、无划痕、目视」在不同的方案里要重复录一遍。本模块把检验项目
抽成独立的库，将来方案通过外键引用库里的项目，改一次标准，所有方案一起生效。

与方案内检验项目的关系：
- 本表是「主数据」，方案里的项目是「引用」。目前两者还没建立外键，
  因为方案子表已上线且有数据；等引用改造时再补关联字段。
- 因此两表的命名空间是分开的：本表的 code（如 ITEM-0001）不与方案内项目冲突。

设计取舍：
1. 项目分类、检验工具、单位都存字符串而不是外键。
   这些取值变动频繁、由现场人员口头补充，做成主数据会增加维护负担；
   真正需要管控的是「检验项目」本身。
2. 上/下限只对数值型有意义，因此校验放在序列化器里：非数值类型不强制留空，
   但数值类型时下限不得大于上限。
3. 数据变更留痕：质量判定标准（standard、上/下限）的改动必须可追溯，
   所以挂 HistoricalRecords。
"""
from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from simple_history.models import HistoricalRecords

from .constants import STATUS_CHOICES, VALUE_TYPE_CHOICES

code_validator = RegexValidator(
    regex=r"^[A-Za-z0-9_\-]{2,32}$",
    message="项目编码只能包含字母、数字、下划线和中划线，长度 2-32",
)

CODE_PREFIX = "ITEM"


class QcItemLibrary(models.Model):
    """检验项目库。一行代表一个可跨方案复用的检验项目。"""

    # ---- 标识信息 ----
    code = models.CharField(
        "项目编码", max_length=32, unique=True,
        validators=[code_validator],
        help_text="全局唯一。默认 ITEM-0001 自动生成，允许手工修改",
    )
    name = models.CharField(
        "检验项目名称", max_length=128,
        help_text="要检的项，如 外观、尺寸、透光率",
    )
    category = models.CharField(
        "项目分类", max_length=32, blank=True,
        help_text="自由填写的分组名，如 外观类、尺寸类、性能类；可空",
    )
    status = models.CharField(
        "状态", max_length=16, choices=STATUS_CHOICES, default="ENABLED",
        help_text="启用、停用。停用后新建方案不再可选，历史单据不受影响",
    )

    # ---- 判定信息 ----
    standard = models.CharField(
        "判定标准", max_length=255,
        help_text="判定依据的原文描述，如 无划痕、公差±0.05mm",
    )
    tool = models.CharField(
        "检验工具", max_length=64, blank=True,
        help_text="检验所用工具或量具，如 目视、千分尺、分光光度计；可空",
    )
    method = models.TextField(
        "检验方法说明", blank=True,
        help_text="具体怎么检的操作说明，如 在 D65 光源下距 30cm 目视 10 秒；可空",
    )
    value_type = models.CharField(
        "数据类型", max_length=16, choices=VALUE_TYPE_CHOICES, default="NUMERIC",
        help_text="数值：录数字并与上下限比较；文本：录文本；选项：从候选值里选",
    )
    upper_limit = models.DecimalField(
        "上限", max_digits=18, decimal_places=6, null=True, blank=True,
        help_text="仅数值型有意义，如透光率上限 92.5；无可填上限时留空",
    )
    lower_limit = models.DecimalField(
        "下限", max_digits=18, decimal_places=6, null=True, blank=True,
        help_text="仅数值型有意义，如下限 88.5；无可填下限时留空",
    )
    unit = models.CharField(
        "单位", max_length=16, blank=True,
        help_text="上下限对应的计量单位，如 mm、%、Pcs；文本型可留空",
    )

    # ---- 其他 ----
    is_key = models.BooleanField(
        "是否关键项", default=False,
        help_text="关键项不合格时必须走升级处理，不允许让步接收",
    )
    remark = models.TextField(
        "备注", blank=True,
        help_text="补充说明，可空",
    )

    # ---- 审计 ----
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="创建人", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
        help_text="记录是谁新建了这条检验项目",
    )
    created_at = models.DateTimeField(
        "创建时间", auto_now_add=True,
        help_text="记录创建时刻",
    )
    updated_at = models.DateTimeField(
        "更新时间", auto_now=True,
        help_text="最后一次修改时刻",
    )

    history = HistoricalRecords()

    class Meta:
        verbose_name = "检验项目库"
        verbose_name_plural = "检验项目库"
        ordering = ["code", "id"]
        db_table_comment = (
            "检验项目库表。把检验项目从质检方案里抽出来独立维护，"
            "使同一检验项目可以跨方案复用"
        )
        indexes = [
            models.Index(fields=["category"], name="idx_qc_item_lib_category"),
            models.Index(fields=["status"], name="idx_qc_item_lib_status"),
        ]

    def __str__(self):
        return "%s %s" % (self.code, self.name)

    @staticmethod
    def next_code():
        """生成下一个可用编码。

        规则：ITEM- 前缀 + 4 位流水号，如 ITEM-0001。
        取该前缀下最大的流水号 +1，避免与手工编号冲突；生成后仍允许修改。
        """
        head = "%s-" % CODE_PREFIX
        last = (
            QcItemLibrary.objects.filter(code__startswith=head)
            .order_by("-code")
            .values_list("code", flat=True)
            .first()
        )
        seq = 1
        if last:
            tail = last[len(head):]
            if tail.isdigit():
                seq = int(tail) + 1
        return "%s%04d" % (head, seq)

    @property
    def code_name(self):
        """编码 + 名称，供下拉框与日志里直接显示。"""
        return "%s %s" % (self.code, self.name)