"""缺陷原因库模型：缺陷分类（树形）+ 缺陷原因。

设计说明：
1. 缺陷分类是树形结构（自关联 parent），支持多级，如「外观缺陷 > 划伤 > 细微划痕」。
   写法与 apps/masterdata 里的 MaterialCategory 完全一致：path_name 与 level 在 save() 里
   自动算，避免手工维护出错。成环检测放在 serializer 的 validate_parent 里。
2. 缺陷原因挂在分类下，分类可空（有些偶发缺陷一时归不了类，不允许归不了类就录不进系统）。
   分类与原因都用 PROTECT 删除策略：被引用的分类不允许物理删除，防止历史检验单指向空分类。
3. DefectReason 挂 HistoricalRecords：缺陷名称、严重程度、可能原因这些是质量分析结论，
   改了必须留痕，谁在什么时候把「严重」改成「轻微」要查得到。
4. 编码支持自动生成也允许手改，唯一性由数据库约束保证。
"""
from django.conf import settings
from django.core.validators import RegexValidator
from django.db import models
from simple_history.models import HistoricalRecords

from .constants import CODE_PREFIX, SEVERITY_CHOICES

defect_code_validator = RegexValidator(
    regex=r"^[A-Za-z0-9_\-.]{2,64}$",
    message="缺陷编码只能包含字母、数字、下划线、中划线和小数点，长度 2-64",
)


class DefectCategory(models.Model):
    """缺陷分类。树形结构，支持无限层级。"""

    name = models.CharField(
        "分类名称", max_length=64,
        help_text="如 外观缺陷、尺寸偏差、性能不良",
    )
    code = models.CharField(
        "分类编码", max_length=32, blank=True,
        help_text="程序内识别用的短编码，可空；为空时列表里只显示名称",
    )
    parent = models.ForeignKey(
        "self", verbose_name="上级分类", null=True, blank=True,
        on_delete=models.PROTECT, related_name="children",
        help_text="为空表示顶级分类；被引用的分类不允许删除",
    )
    path_name = models.CharField(
        "层级路径", max_length=255, blank=True,
        help_text="自动维护，如 外观缺陷/划伤，便于列表展示与模糊搜索",
    )
    level = models.IntegerField("层级", default=1, help_text="顶级为 1，逐级递增")
    sort = models.IntegerField("排序", default=0, help_text="同一上级下数字越小越靠前")
    is_active = models.BooleanField(
        "是否启用", default=True,
        help_text="停用后新建缺陷原因时不可选，已挂在该分类下的原因不受影响",
    )
    remark = models.CharField("备注", max_length=255, blank=True, help_text="补充说明，可空")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="记录创建时刻")
    updated_at = models.DateTimeField("更新时间", auto_now=True, help_text="最后一次修改时刻")

    class Meta:
        verbose_name = "缺陷分类"
        verbose_name_plural = "缺陷分类"
        ordering = ["sort", "id"]
        db_table_comment = (
            "缺陷分类表。树形结构多级分类，用于把缺陷原因按现象归类，"
            "供检验单与报废单按分类统计缺陷"
        )

    def __str__(self):
        return self.path_name or self.name

    def save(self, *args, **kwargs):
        """保存时自动计算层级与路径，避免手工维护出错。"""
        if self.parent_id:
            try:
                parent = DefectCategory.objects.get(pk=self.parent_id)
                self.level = parent.level + 1
                self.path_name = "%s/%s" % (parent.path_name or parent.name, self.name)
            except DefectCategory.DoesNotExist:
                self.level = 1
                self.path_name = self.name
        else:
            self.level = 1
            self.path_name = self.name
        super().save(*args, **kwargs)


class DefectReason(models.Model):
    """缺陷原因。一条记录描述一种具体缺陷现象及其原因与处理建议。"""

    # ---- 标识信息 ----
    code = models.CharField(
        "缺陷编码", max_length=64, unique=True,
        validators=[defect_code_validator],
        help_text="全局唯一。默认自动生成 DEF-0001，允许手工改",
    )
    name = models.CharField(
        "缺陷名称", max_length=128,
        help_text="具体缺陷现象，如 表面划痕、尺寸超差、透光率不足",
    )
    category = models.ForeignKey(
        DefectCategory, verbose_name="缺陷分类", null=True, blank=True,
        on_delete=models.PROTECT, related_name="reasons",
        help_text="树形多级分类，如 外观缺陷/划伤；可空，表示暂未归类",
    )
    severity = models.CharField(
        "严重程度", max_length=16, choices=SEVERITY_CHOICES, default="MAJOR",
        help_text="致命必须升级处理，严重需开不合格品处理单，轻微可评估放行",
    )

    # ---- 缺陷描述 ----
    description = models.TextField(
        "缺陷描述", blank=True,
        help_text="该缺陷长什么样、在哪道工序容易发现，便于新人识别，可空",
    )

    # ---- 原因与措施 ----
    cause_analysis = models.TextField(
        "可能原因", blank=True,
        help_text="产生该缺陷的常见原因（人机料法环），可空",
    )
    responsible_dept = models.CharField(
        "责任部门", max_length=64, blank=True,
        help_text="通常的担责部门，如 生产部、工艺部；可空",
    )
    suggest_action = models.TextField(
        "建议处理措施", blank=True,
        help_text="针对该缺陷的纠正与预防措施建议，可空",
    )

    # ---- 管理信息 ----
    is_active = models.BooleanField(
        "是否启用", default=True,
        help_text="停用后新建检验单时不可选，历史单据不受影响",
    )
    remark = models.TextField("备注", blank=True, help_text="补充说明，可空")

    # ---- 审计 ----
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="创建人", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="+",
        help_text="记录是谁新建了这条缺陷原因",
    )
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="记录创建时刻")
    updated_at = models.DateTimeField("更新时间", auto_now=True, help_text="最后一次修改时刻")

    history = HistoricalRecords()

    class Meta:
        verbose_name = "缺陷原因"
        verbose_name_plural = "缺陷原因"
        ordering = ["-id"]
        db_table_comment = (
            "缺陷原因库表。维护缺陷现象、严重程度、可能原因与建议措施，"
            "是检验单录入不良项与报废单填写报废原因的取值来源"
        )

    def __str__(self):
        return "%s %s" % (self.code, self.name)

    @staticmethod
    def next_code():
        """生成下一个可用编码。

        规则：前缀 DEF- + 4 位流水号，例如 DEF-0001。
        取当前前缀下最大流水号加一，避开已有的手工编号；生成后仍允许用户手工修改。
        """
        head = "%s-" % CODE_PREFIX
        last = (
            DefectReason.objects.filter(code__startswith=head)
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