"""过程检与末件检业务服务：只操作 QMS 本地数据，不自动派单、判项或回写 MES。"""

from collections.abc import Mapping, Sequence
from decimal import Decimal, InvalidOperation
from hmac import compare_digest
import re

from django.core.exceptions import ValidationError
from django.core.validators import DecimalValidator
from django.db import transaction
from django.utils import timezone

from apps.masterdata.models import Material
from apps.qc_config.models import InspectionCategory

from .execution_models import (
    MAX_SAMPLE_QUANTITY, ProcessExecutionJudgement, ProcessExecutionOrder, ProcessExecutionResult,
    ProcessExecutionResultAudit, ProcessExecutionSample,
)
from .models import MANUAL_SOURCE_RELATIONS, ProcessSamplingItem
from .process_standards import ProcessStandardScope, get_process_standard_preview


MAX_RESULT_POINTS = 50_000
_MAX_LOCAL_ID = 2**63 - 1
_DECIMAL_TEXT = re.compile(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)')
_FINGERPRINT = re.compile(r'[0-9a-f]{64}')


class ProcessExecutionError(ValueError):
    """可直接显示给操作者的业务校验失败，code 用于接口区分。"""

    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.code = code


def _valid_id(value):
    return type(value) is int and 1 <= value <= _MAX_LOCAL_ID


def _actor_required(actor):
    if not getattr(actor, 'is_authenticated', False) or getattr(actor, 'pk', None) is None or actor._state.adding:
        raise ProcessExecutionError('请使用已保存的 QMS 用户执行操作', code='invalid_actor')


def _source(source_id, *, inspection_type, lock):
    if not _valid_id(source_id):
        raise ProcessExecutionError('待取样来源编号无效', code='source_not_found')
    sources = ProcessSamplingItem.objects.filter(inspection_type=inspection_type)
    if lock:
        sources = sources.select_for_update()
    try:
        source = sources.get(pk=source_id)
        relation = MANUAL_SOURCE_RELATIONS.get(inspection_type)
        # 在锁住来源后再取得本地登记，既不尝试读取 MES 字段，也不锁外连接。
        if relation is not None and getattr(source, relation, None) is None:
            raise ProcessSamplingItem.DoesNotExist
    except ProcessSamplingItem.DoesNotExist as exc:
        raise ProcessExecutionError('未找到本类型待取样来源', code='source_not_found') from exc
    if ProcessExecutionOrder.objects.filter(source_id=source.pk).exists():
        raise ProcessExecutionError('这条待取样来源已经建单，请到检验作业查看', code='source_already_taken')
    return source


def _preview(source, scope, *, inspection_type, lock_category=False):
    if not isinstance(scope, ProcessStandardScope) or not _valid_id(scope.inspection_category_id) or any(
        value is not None and not _valid_id(value) for value in (scope.material_id, scope.process_step_id)
    ):
        raise ProcessExecutionError('请选择有效的 QMS 工序、类别及产品范围', code='invalid_scope')
    if scope.process_step_id is None and inspection_type == ProcessSamplingItem.InspectionType.PROCESS:
        raise ProcessExecutionError('过程检必须选择工序', code='invalid_scope')
    # 专用范围应属于当前来源产品；通用由操作者明确选择，既不合并也不回退。
    if scope.material_id is not None:
        relation = MANUAL_SOURCE_RELATIONS.get(inspection_type)
        if relation is not None:
            matches = scope.material_id == getattr(source, relation).material_id
        else:
            matches = source.product_code and Material.objects.filter(pk=scope.material_id, code=source.product_code).exists()
        if not matches:
            raise ProcessExecutionError('所选专用标准与待取样记录的产品不一致', code='material_mismatch')
    # 与类别分配命令串行，避免类别归属调整与建单竞态。
    if lock_category:
        InspectionCategory.objects.select_for_update().filter(pk=scope.inspection_category_id).first()
    try:
        return get_process_standard_preview(scope, inspection_type=inspection_type)
    except ValueError as exc:
        raise ProcessExecutionError(str(exc), code='standard_unavailable') from exc


def preview_process_execution(*, inspection_type: ProcessSamplingItem.InspectionType,
                              source_id: int, scope: ProcessStandardScope) -> dict:
    """预览只读；完全采用显式选择的 QMS 工序，而非 MES 来源工序。"""
    source = _source(source_id, inspection_type=inspection_type, lock=False)
    return _preview(source, scope, inspection_type=inspection_type)


def _submitted_quantity(value):
    try:
        if isinstance(value, Decimal):
            quantity = value
        elif type(value) is int or (
            isinstance(value, str) and len(value) <= 64 and _DECIMAL_TEXT.fullmatch(value.strip())
        ):
            quantity = Decimal(value)
        else:
            raise ValueError
        if not quantity.is_finite() or quantity <= 0:
            raise ValueError
        DecimalValidator(max_digits=18, decimal_places=6)(quantity)
    except (InvalidOperation, ValueError, ValidationError) as exc:
        raise ProcessExecutionError('送检量须为正十进制数，最多 12 位整数、6 位小数', code='invalid_submitted_quantity') from exc
    return quantity


def _text(value, *, maximum, label, code, allow_blank=False):
    if not isinstance(value, str):
        raise ProcessExecutionError(f'{label}必须为文本', code=code)
    text = value.strip()
    if (not allow_blank and not text) or len(text) > maximum or '\x00' in text:
        raise ProcessExecutionError(f'{label}无效，最多 {maximum} 字', code=code)
    return text


@transaction.atomic
def create_process_execution(*, inspection_type: ProcessSamplingItem.InspectionType,
                             source_id: int, scope: ProcessStandardScope, fingerprint: str,
                             sample_quantity: int, actor, submitted_quantity=None, unit: str | None = None) -> ProcessExecutionOrder:
    """锁住待取样来源，重算指纹，原子写入执行单和所有样本/结果占位行。"""
    _actor_required(actor)
    relation = MANUAL_SOURCE_RELATIONS.get(inspection_type)
    if relation is not None:
        source = _source(source_id, inspection_type=inspection_type, lock=True)
        if submitted_quantity is not None or unit is not None:
            label = ProcessSamplingItem.InspectionType(inspection_type).label
            raise ProcessExecutionError(f'{label}送检量和单位来源于登记，不可在取样时覆盖', code='registered_quantity_immutable')
        registration = getattr(source, relation)
        submitted_quantity, unit = registration.submitted_quantity, registration.unit
    else:
        source = None
    quantity = _submitted_quantity(submitted_quantity)
    unit = _text(unit, maximum=32, label='送检单位', code='invalid_unit')
    if type(sample_quantity) is not int or not 1 <= sample_quantity <= MAX_SAMPLE_QUANTITY:
        raise ProcessExecutionError(f'实际取样量须为 1 至 {MAX_SAMPLE_QUANTITY} 的整数', code='invalid_sample_quantity')
    if sample_quantity > quantity:
        raise ProcessExecutionError('实际取样量不能大于送检量', code='invalid_sample_quantity')
    if not isinstance(fingerprint, str) or not _FINGERPRINT.fullmatch(fingerprint):
        raise ProcessExecutionError('标准预览指纹无效，请重新预览', code='invalid_fingerprint')

    if source is None:
        source = _source(source_id, inspection_type=inspection_type, lock=True)
    try:
        snapshot = _preview(source, scope, inspection_type=inspection_type, lock_category=True)
    except ProcessExecutionError as exc:
        if exc.code == 'standard_unavailable':
            raise ProcessExecutionError(f'标准预览已失效，请重新预览：{exc}', code='stale_fingerprint') from exc
        raise
    if not compare_digest(fingerprint, snapshot['fingerprint']):
        raise ProcessExecutionError('检验标准已变化，请重新预览后确认取样', code='stale_fingerprint')
    item_ids = [item['id'] for item in snapshot['items']]
    if sample_quantity * len(item_ids) > MAX_RESULT_POINTS:
        raise ProcessExecutionError(f'单张检验单最多包含 {MAX_RESULT_POINTS} 个样本检验点', code='too_many_result_points')

    order = ProcessExecutionOrder.objects.create(
        source=source, submitted_quantity=quantity, unit=unit, sample_quantity=sample_quantity,
        standard_snapshot=snapshot, created_by=actor,
    )
    ProcessExecutionSample.objects.bulk_create(
        [ProcessExecutionSample(order=order, number=number) for number in range(1, sample_quantity + 1)],
        batch_size=500,
    )
    # 再查询主键，避免依赖数据库为 bulk_create 回填主键的能力。
    sample_ids = list(order.samples.values_list('pk', flat=True))
    ProcessExecutionResult.objects.bulk_create(
        [ProcessExecutionResult(sample_id=sample_id, item_id=item_id) for sample_id in sample_ids for item_id in item_ids],
        batch_size=500,
    )
    return order


def _open_order(order_id, *, inspection_type):
    if not _valid_id(order_id):
        raise ProcessExecutionError('检验执行单编号无效', code='order_not_found')
    try:
        # 录入与完结共用行锁，防止完成后仍被并发请求改录。
        order = ProcessExecutionOrder.objects.select_for_update(of=('self',)).get(
            pk=order_id, source__inspection_type=inspection_type,
        )
    except ProcessExecutionOrder.DoesNotExist as exc:
        raise ProcessExecutionError('未找到本类型检验执行单', code='order_not_found') from exc
    if order.status != ProcessExecutionOrder.Status.OPEN:
        raise ProcessExecutionError('执行单已完成，不可再录入、改录或完结', code='order_completed')
    return order


def _validated_results(items, results):
    if not isinstance(results, Sequence) or len(results) != len(items):
        raise ProcessExecutionError('请一次录入该样本的全部检验项', code='incomplete_sample')
    values = {}
    for incoming in results:
        if not isinstance(incoming, Mapping):
            raise ProcessExecutionError('检验项结果格式无效', code='invalid_result')
        item_id = incoming.get('item_id')
        if not _valid_id(item_id) or item_id not in items or item_id in values:
            raise ProcessExecutionError('检验项不属于冻结标准，或在本次提交中重复', code='invalid_item')
        item = items[item_id]
        value = _text(incoming.get('value'), maximum=500, label=f'「{item["item_name"]}」记录值', code='invalid_value')
        judgement = incoming.get('judgement')
        if judgement not in ProcessExecutionJudgement.values:
            raise ProcessExecutionError('检验员必须逐项明确选择 OK 或 NG', code='invalid_judgement')
        if item['value_type'] == 'NUMERIC':
            if not _DECIMAL_TEXT.fullmatch(value) or not Decimal(value).is_finite():
                raise ProcessExecutionError(f'「{item["item_name"]}」须录入有效的十进制数', code='invalid_numeric')
        # 未定义 SELECT 选项时记录检验员的原始文本，不假造或推断可选值。
        # 数值项的上下限只显示为标准参考，不覆盖检验员判定。
        values[item_id] = (value, judgement)
    return values


@transaction.atomic
def record_process_sample(*, inspection_type: ProcessSamplingItem.InspectionType,
                          order_id: int, sample_number: int, results, actor, revision: int,
                          reason: str = '') -> ProcessExecutionSample:
    """一次录入一整件样本；拒绝覆盖旧版本，逐项保留首次录入和实际变更。"""
    _actor_required(actor)
    order = _open_order(order_id, inspection_type=inspection_type)
    if type(sample_number) is not int or not 1 <= sample_number <= order.sample_quantity:
        raise ProcessExecutionError('样本编号超出本执行单范围', code='sample_not_found')
    try:
        sample = order.samples.get(number=sample_number)
    except ProcessExecutionSample.DoesNotExist as exc:
        raise ProcessExecutionError('未找到该编号样本', code='sample_not_found') from exc
    if type(revision) is not int or not 0 <= revision <= _MAX_LOCAL_ID:
        raise ProcessExecutionError('样本录入版本无效，请重新加载', code='invalid_sample_revision')
    if revision != sample.revision:
        raise ProcessExecutionError('样本已被其他操作更新，请重新加载后录入', code='stale_sample_revision')
    items = {item['id']: item for item in order.standard_snapshot['items']}
    values = _validated_results(items, results)
    stored = {point.item_id: point for point in sample.results.all()}
    if stored.keys() != items.keys():
        raise ProcessExecutionError('样本结果与冻结标准不一致，禁止录入', code='inconsistent_sample')

    changes = [point for item_id, point in stored.items() if (point.value, point.judgement) != values[item_id]]
    reason = _text(reason, maximum=300, label='改录原因', code='invalid_reason', allow_blank=True)
    if not reason and any(point.recorded_at is not None for point in changes):
        raise ProcessExecutionError('改录必须填写原因', code='reason_required')
    if not changes:
        return sample

    now = timezone.now()
    audits = []
    for point in changes:
        value, judgement = values[point.item_id]
        audits.append(ProcessExecutionResultAudit(
            result=point, before_value=point.value, after_value=value,
            before_judgement=point.judgement, after_judgement=judgement,
            before_recorded_by_id=point.recorded_by_id, before_recorded_at=point.recorded_at,
            reason=reason if point.recorded_at is not None else '首次录入', changed_by=actor, changed_at=now,
        ))
        point.value, point.judgement = value, judgement
        point.recorded_by, point.recorded_at = actor, now

    ProcessExecutionResultAudit.objects.bulk_create(audits, batch_size=500)
    ProcessExecutionResult.objects.bulk_update(changes, ['value', 'judgement', 'recorded_by', 'recorded_at'], batch_size=500)
    sample.judgement = _aggregate(judgement for _, judgement in values.values())
    sample.revision += 1
    sample.save(update_fields=['judgement', 'revision'])
    return sample


def _aggregate(judgements):
    return ProcessExecutionJudgement.NG if ProcessExecutionJudgement.NG in judgements else ProcessExecutionJudgement.OK


@transaction.atomic
def complete_process_execution(*, inspection_type: ProcessSamplingItem.InspectionType,
                               order_id: int, actor) -> ProcessExecutionOrder:
    """核对全部样本的全部冻结项目均已录入，再从各样本汇总整单结果。"""
    _actor_required(actor)
    order = _open_order(order_id, inspection_type=inspection_type)
    samples = list(order.samples.all().prefetch_related('results'))
    if [sample.number for sample in samples] != list(range(1, order.sample_quantity + 1)):
        raise ProcessExecutionError('样本数量或编号不完整，不能完结', code='incomplete_order')
    item_ids = {item['id'] for item in order.standard_snapshot['items']}
    for sample in samples:
        points = list(sample.results.all())
        if {point.item_id for point in points} != item_ids or any(
            not point.value or point.judgement not in ProcessExecutionJudgement.values
            or point.recorded_at is None or point.recorded_by_id is None for point in points
        ):
            raise ProcessExecutionError(f'样本 {sample.number} 尚未录完全部检验项', code='incomplete_order')
        if sample.judgement != _aggregate(point.judgement for point in points):
            raise ProcessExecutionError(f'样本 {sample.number} 判定与项目结果不一致', code='inconsistent_sample')

    order.status = ProcessExecutionOrder.Status.COMPLETED
    order.judgement = _aggregate(sample.judgement for sample in samples)
    order.completed_by, order.completed_at = actor, timezone.now()
    order.save(update_fields=['status', 'judgement', 'completed_by', 'completed_at'])
    return order
