"""采购到货入站：同事务保存业务数据及脱敏幂等凭据。"""
import json
from datetime import UTC
from hashlib import sha256
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password
from django.db import transaction

from apps.iqc_execution.models import PurchaseArrival
from apps.masterdata.models import Material, Supplier

from .inbound_errors import InboundError
from .models import InboundLog, PurchaseArrivalConfig

SOURCE_SYSTEM = "mes"
INSPECTION_TYPE = "IQC_PURCHASE_ARRIVAL"
ACTOR_USERNAME = "qms-mes-purchase-arrival"
ACTOR_NAME = "MES 采购到货服务"


def is_inbound_actor(user):
    return (
        not (user.is_active or user.is_staff or user.is_superuser)
        and user.personnel_id is None
        and not user.has_usable_password()
        and not user.roles.exists()
        and not user.groups.exists()
        and not user.user_permissions.exists()
    )


def current_purchase_arrival_config():
    return PurchaseArrivalConfig.objects.filter(pk=PurchaseArrivalConfig.SINGLETON_ID).first()


def purchase_arrival_unavailable():
    return InboundError(503, 'service_unavailable', '采购到货接收服务尚不可用。')


def purchase_arrival_actor():
    config = current_purchase_arrival_config()
    if not config or not config.enabled:
        raise purchase_arrival_unavailable()
    actor = config.actor
    if actor is None or actor.username != ACTOR_USERNAME or not is_inbound_actor(actor):
        raise purchase_arrival_unavailable()
    return actor


@transaction.atomic
def update_purchase_arrival_config(*, enabled):
    config, _ = PurchaseArrivalConfig.objects.select_for_update().get_or_create(pk=PurchaseArrivalConfig.SINGLETON_ID)
    config.enabled = enabled
    if enabled:
        actor, _ = get_user_model().objects.get_or_create(
            username=ACTOR_USERNAME,
            defaults={'name': ACTOR_NAME, 'is_active': False, 'password': make_password(None)},
        )
        if not is_inbound_actor(actor):
            raise purchase_arrival_unavailable()
        config.actor = actor
    config.save(update_fields=['enabled', 'actor'])
    return config


def _digest(namespace, value):
    return sha256(f"qms:{INSPECTION_TYPE}:{SOURCE_SYSTEM}:{namespace}:v1:{value}".encode()).hexdigest()


def _reference(external_id):
    return _digest("external_id", external_id)


def _fingerprint(data):
    # 冻结规范化后的请求，而不是比较随后可能改名/停用的主数据。
    canonical = {
        **data,
        "received_at": data["received_at"].astimezone(UTC).isoformat(timespec="microseconds"),
        "expected_date": data["expected_date"].isoformat() if data["expected_date"] else None,
    }
    payload = json.dumps(canonical, sort_keys=True, ensure_ascii=True, separators=(",", ":"))
    return _digest("payload", payload)


def log_failure(error, external_id=None):
    """仅存固定错误标识、安全说明和哈希查询引用；不存原报文、请求头或异常文本。"""
    from .inbound_errors import failure_reason
    payload = {"source_system": SOURCE_SYSTEM, "error_code": error.code,
               "error_detail": (error.logged_reason or failure_reason(error))}
    InboundLog.objects.create(
        request_id=_digest("error", uuid4().hex),
        inspection_type=INSPECTION_TYPE,
        source_no=_reference(external_id) if external_id else "",
        raw_payload=payload,
        result_code=error.status,
    )


def _replay(arrival, reference, fingerprint):
    receipt = InboundLog.objects.filter(
        request_id=reference, inspection_type=INSPECTION_TYPE, result_code=0,
    ).values_list("raw_payload", flat=True).first()
    if (
        isinstance(receipt, dict)
        and receipt.get("arrival_id") == arrival.pk
        and receipt.get("fingerprint") == fingerprint
    ):
        return arrival, False
    # 没有可信摘要的历史行也不可覆盖或误认成重试。
    raise InboundError(409, "external_id_conflict", "此外部到货标识已使用，不能提交不同内容。")


@transaction.atomic
def accept_purchase_arrival(data, actor):
    """同一来源标识只创建一行，成功时进入未取样队列，不创建检验单。"""
    key = {"source_system": SOURCE_SYSTEM, "external_id": data["external_id"]}
    reference = _reference(data["external_id"])
    fingerprint = _fingerprint(data)
    arrivals = PurchaseArrival.objects
    if arrival := arrivals.filter(**key).first():
        return _replay(arrival, reference, fingerprint)

    material = Material.objects.filter(code=data["material_code"], status="ENABLED").first()
    # 供应商编码另有公共编码约束；万一存在历史重码，不任取一条。
    suppliers = list(Supplier.objects.filter(code=data["supplier_code"], is_active=True).order_by("pk")[:2])
    fields = {}
    if material is None or material.code != data["material_code"]:
        fields["material_code"] = "未匹配唯一启用的物料编码。"
    if len(suppliers) != 1 or suppliers[0].code != data["supplier_code"]:
        fields["supplier_code"] = "未匹配唯一启用的供应商编码。"
    if fields:
        if arrival := arrivals.filter(**key).first():
            return _replay(arrival, reference, fingerprint)
        raise InboundError(400, "master_data_unavailable", "找不到对应的启用主数据。", fields=fields)

    supplier = suppliers[0]
    # get_or_create 在 PostgreSQL 依靠数据库唯一约束处理同时到达的请求；
    # 获胜者的凭据与到货同事务提交，另一方重新读取后再比较摘要。
    arrival, created = arrivals.get_or_create(**key, defaults={
        "po_number": data["po_number"],
        "material": material,
        "supplier_code": supplier.code,
        "supplier_name": supplier.name,
        "received_qty": data["received_qty"],
        "received_at": data["received_at"],
        "lot_no": data["lot_no"],
        "project_name": data["project_name"],
        "expected_date": data["expected_date"],
        "created_by": actor,
    })
    if not created:
        return _replay(arrival, reference, fingerprint)
    InboundLog.objects.create(
        request_id=reference,
        inspection_type=INSPECTION_TYPE,
        source_no=reference,
        raw_payload={"source_system": SOURCE_SYSTEM, "arrival_id": arrival.pk, "fingerprint": fingerprint},
        result_code=0,
    )
    return arrival, True
