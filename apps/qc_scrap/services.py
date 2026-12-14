"""报废状态机。只写本地 QMS 工作单、审计与模拟出站凭证。"""
from decimal import Decimal
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from .models import ScrapAction, ScrapConfirmation, ScrapDecision, ScrapSimulationReceipt, ScrapStatus, ScrapTransitionAudit


class ScrapTransitionError(Exception):
    def __init__(self, detail, *, code, status_code=400, field=None):
        super().__init__(detail)
        self.code = code
        self.status_code = status_code
        self.field = field


def _record_simulation(order, now):
    """固定本地模拟；无网络、任务队列或库存调用。当前载荷不是实际 MES 契约。"""
    receipt_no = f"SIM-SCRAP-{uuid4().hex}"
    return ScrapSimulationReceipt.objects.create(
        confirmation=order, receipt_no=receipt_no, recorded_at=now,
        payload={
            "schema_version": 1,
            "event_id": receipt_no,
            "mode": ScrapSimulationReceipt.MODE,
            "source_system": order.source_system,
            "scrap_no": order.scrap_no,
            "task_card_no": order.task_card_no,
            "work_order_no": order.work_order_no,
            "product_code": order.product_code,
            "decision": order.decision,
            "declared_quantity": format(order.declared_quantity, ".3f"),
            "confirmed_quantity": (format(order.confirmed_quantity, ".3f")
                                   if order.confirmed_quantity is not None else None),
            "unit": order.unit,
            "reason": order.decision_reason,
            "decided_at": now.isoformat(),
        },
    )


@transaction.atomic
def transition_scrap(*, pk, action, reason, actor, expected_status=None, confirmed_quantity=None):
    """锁工作单行后重验状态；终态审计和模拟回传与业务结果同一事务提交。"""
    reason = reason.strip()
    if not reason or len(reason) > 500:
        raise ScrapTransitionError("请输入 1 至 500 字的处理原因。", code="INVALID_REASON", field="reason")

    try:
        order = ScrapConfirmation.objects.select_for_update().get(pk=pk)
    except ScrapConfirmation.DoesNotExist as exc:
        raise ScrapTransitionError("报废确认工作单不存在。", code="NOT_FOUND", status_code=404) from exc
    before = order.status
    is_confirm = action == ScrapAction.CONFIRM
    if is_confirm and expected_status in (ScrapStatus.PENDING, ScrapStatus.REVIEW):
        allowed_status = expected_status
    elif action == ScrapAction.TRANSFER:
        allowed_status = ScrapStatus.PENDING
    elif action == ScrapAction.REJECT:
        allowed_status = ScrapStatus.REVIEW
    else:
        raise ScrapTransitionError("无效的操作或原状态。", code="INVALID_ACTION")
    if before != allowed_status:
        raise ScrapTransitionError("单据状态已变化，请刷新后重新操作。", code="STATE_CONFLICT", status_code=409)

    if is_confirm and (not isinstance(confirmed_quantity, Decimal) or not confirmed_quantity.is_finite()
                       or not 0 < confirmed_quantity <= order.declared_quantity):
        raise ScrapTransitionError("确认数量必须大于 0 且不得超过申报数量。", code="INVALID_QUANTITY",
                                   field="confirmed_quantity")
    final = action != ScrapAction.TRANSFER
    now = timezone.now()
    order.status = ScrapStatus.COMPLETED if final else ScrapStatus.REVIEW
    if final:
        order.decision = ScrapDecision.CONFIRMED if is_confirm else ScrapDecision.REJECTED
        order.confirmed_quantity = confirmed_quantity if is_confirm else None
        order.decision_reason = reason
        order.completed_at = now
    order.save(update_fields=["status", "decision", "confirmed_quantity", "decision_reason", "completed_at", "updated_at"])
    ScrapTransitionAudit.objects.create(
        confirmation=order, action=action, from_status=before, to_status=order.status, reason=reason,
        confirmed_quantity=order.confirmed_quantity if is_confirm else None,
        actor=actor, operator=(actor.name or actor.username) if actor is not None else "演示数据初始化",
        operator_username=actor.username if actor is not None else "SYNTHETIC_SEED", created_at=now,
    )
    if final:
        _record_simulation(order, now)
    return order
