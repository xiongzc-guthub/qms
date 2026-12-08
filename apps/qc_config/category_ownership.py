"""检验类别归属：按真实关联推断，不按名称、编码猜测。"""
from functools import cached_property

from django.apps import apps
from django.db.models import Exists, OuterRef, Q

from .models import InspectionCategory

WorkType = InspectionCategory.WorkType

# 既有专用类别授权行及其反向关联。PQC 配置也保存这些专用作业的标准，不能据此判为过程检。
DEDICATED_ASSIGNMENTS = (
    (WorkType.LAST_PIECE, "LastPieceCategory", "last_piece_assignment"),
    (WorkType.FINISHED_RECEIPT, "FinishedReceiptCategory", "finished_receipt_assignment"),
    (WorkType.SHIPMENT, "ShipmentCategory", "shipment_assignment"),
    (WorkType.TRANSFER, "TransferCategory", "transfer_assignment"),
    (WorkType.SALES_RETURN, "SalesReturnCategory", "sales_return_assignment"),
    (WorkType.PRODUCTION_RETURN, "ProductionReturnCategory", "production_return_assignment"),
)


def _configuration_sources():
    return (
        ("_iqc_group", "qc_iqc", "IqcContentGroup", "category_id"),
        ("_iqc_ratio", "qc_iqc", "IqcSamplingRatio", "category_id"),
        ("_pqc_content", "qc_pqc", "PqcInspectionContent", "inspection_category_id"),
        ("_pqc_setting", "qc_pqc", "PqcCategorySetting", "inspection_category_id"),
    )


def annotate_category_references(queryset):
    sources = _configuration_sources() + tuple(
        (f"_{relation}", "qc_order", model, "inspection_category_id")
        for _, model, relation in DEDICATED_ASSIGNMENTS
    )
    try:
        apps.get_model("qc_pqc", "PqcInspectionContentGroup")
    except LookupError:
        pass
    else:
        sources += (("_pqc_group", "qc_pqc", "PqcInspectionContentGroup", "inspection_category_id"),)
    return queryset.annotate(**{
        flag: Exists(apps.get_model(app, model).objects.filter(**{field: OuterRef("pk")}))
        for flag, app, model, field in sources
    })


class CategoryReferences:
    def __init__(self, category):
        self.category = category

    @cached_property
    def candidates(self):
        # 写入侧在持锁后重新查询，读取侧复用列表的 EXISTS 注解。
        category = self.category
        if not hasattr(category, "_iqc_group"):
            category = annotate_category_references(
                InspectionCategory.objects.using(category._state.db).filter(pk=category.pk)
            ).get()
        special = {kind for kind, _, relation in DEDICATED_ASSIGNMENTS if getattr(category, f"_{relation}")}
        executed = set(apps.get_model("qc_order", "ProcessExecutionOrder").objects.using(category._state.db).filter(
            standard_snapshot__scope__inspection_category_id=category.pk,
        ).order_by().values_list("source__inspection_type", flat=True).distinct())
        candidates = special | executed
        if category._iqc_group or category._iqc_ratio:
            candidates.add(WorkType.INCOMING)
        # 新版显式归属的非来料类别，其 PQC 标准就是该归属的引用（不仅限过程检）。
        if category._pqc_content or category._pqc_setting or getattr(category, "_pqc_group", False):
            if not special:
                candidates.add(category.work_type if category.work_type not in ("", WorkType.INCOMING)
                               else WorkType.PROCESS)
        return [value for value in WorkType.values if value in candidates]


def legacy_iqc_category_filter(prefix=""):
    """明确归属或旧版来料可见范围；未归属项仍按既有专用排除规则展示。"""
    return Q(**{f"{prefix}work_type": WorkType.INCOMING}) | Q(**{
        f"{prefix}work_type": "",
        **{f"{prefix}{relation}__isnull": True for kind, _, relation in DEDICATED_ASSIGNMENTS
           if kind not in (WorkType.LAST_PIECE, WorkType.FINISHED_RECEIPT)},
    })
