import hashlib
import json
from decimal import ROUND_CEILING, Decimal, InvalidOperation

from django.db import transaction
from django.db.models import Prefetch, Q
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.qc_config.models import InspectionCategory
from apps.qc_iqc.models import IqcContent, IqcContentGroup, IqcSamplingRatio

from .models import IncomingInspection, InspectionAudit, InspectionMethod, InspectionSample, PurchaseArrival

# 上线首版按整件取样。限制一次写入规模，避免配置误填瞬间生成大量明细。
MAX_SAMPLES = 2000


def failure(message):
    raise ValidationError({'detail': message})


def available_categories(arrival):
    """该到货可用作取样依据的检验类别，来源为检验类别定义（仅本作业归属且已启用）。"""
    category_ids = IqcContentGroup.objects.filter(
        Q(material=arrival.material) | Q(material__isnull=True),
        is_active=True, category__is_active=True, check_method__is_active=True,
        category__work_type__in=('', 'INCOMING'),
    ).values_list('category_id', flat=True)
    return list(InspectionCategory.objects.filter(pk__in=set(category_ids), is_active=True)
                .order_by('name', 'id').values('id', 'code', 'name'))


def sampling_plan(arrival, category_id=None):
    """按检验类别组出取样方法；未指定类别时汇总全部可用类别（兼容旧调用）。"""
    groups = IqcContentGroup.objects.filter(
        Q(material=arrival.material) | Q(material__isnull=True),
        is_active=True, category__is_active=True, check_method__is_active=True,
        category__work_type__in=('', 'INCOMING'),
    )
    if category_id is not None:
        groups = groups.filter(category_id=category_id)
    groups = groups.select_related('category', 'check_method').prefetch_related(Prefetch(
        'contents', queryset=IqcContent.objects.filter(is_active=True).order_by('id'), to_attr='planned_items',
    )).order_by('check_method__name', 'category__name', 'material_id', 'id')
    preferred = {}
    for group in groups:
        key = (group.check_method_id, group.category_id)
        if key not in preferred or group.material_id is not None:
            preferred[key] = group
    methods = {}
    ratios = { (r.category_id, r.material_id): r for r in IqcSamplingRatio.objects.filter(
        Q(material=arrival.material) | Q(material__isnull=True), is_active=True,
        category_id__in={group.category_id for group in preferred.values()},
    ) }
    for group in preferred.values():
        ratio = ratios.get((group.category_id, arrival.material_id)) or ratios.get((group.category_id, None))
        suggested = int((Decimal(arrival.received_qty) * ratio.ratio_percent / 100).to_integral_value(rounding=ROUND_CEILING)) if ratio else None
        method = methods.setdefault(group.check_method_id, {'id': group.check_method_id, 'name': group.check_method.name,
                                    'sections': [], 'suggested_count': None, 'items': []})
        items = [dict(id=item.id, code=item.code, name=item.item_name, category_name=group.category.name,
                      value_type=item.value_type, tool=item.tool, standard=item.effective_inspection_requirement,
                      lower_limit=str(item.lower_limit) if item.lower_limit is not None else None,
                      upper_limit=str(item.upper_limit) if item.upper_limit is not None else None,
                      unit=item.unit, is_key=item.is_key) for item in group.planned_items]
        method['sections'].append(dict(category_name=group.category.name, required=group.is_required,
                                       ratio_percent=str(ratio.ratio_percent) if ratio else None, suggested_count=suggested,
                                       item_names=[i['name'] for i in items]))
        method['items'].extend(items)
    for method in methods.values():
        counts = [s['suggested_count'] for s in method['sections']]
        # 同一检查方法合并类别，复用样本；任一类别缺比例时由取样人确认数量。
        method['suggested_count'] = max(counts) if all(n is not None for n in counts) else None
    return list(methods.values())


def sampling_fingerprint(plan):
    # 绑定完整快照和抽检建议；用户仍可根据实际情况确认不同的取样件数。
    return hashlib.sha256(json.dumps(plan, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


@transaction.atomic
def take_samples(arrival_id, counts, actor, *, fingerprint=None, category_id=None):
    arrival = PurchaseArrival.objects.select_for_update().get(pk=arrival_id)
    if IncomingInspection.objects.filter(arrival=arrival).exists():
        failure('该到货已取样，请打开对应质检单。')
    if category_id is not None:
        allowed = {row['id'] for row in available_categories(arrival)}
        if category_id not in allowed:
            failure('所选检验类别不适用于该到货，请刷新后重新选择。')
    plan = sampling_plan(arrival, category_id)
    if fingerprint is not None and fingerprint != sampling_fingerprint(plan):
        failure('取样配置已变化，请刷新取样配置并重新确认。')
    if not plan:
        failure('所选检验类别没有可用的检验方法，请先维护该物料的检验内容与检查方法。')
    if len({row['id'] for row in counts}) != len(counts):
        failure('检查方法不能重复提交。')
    submitted = {row['id']: row['sample_count'] for row in counts}
    if set(submitted) - {method['id'] for method in plan}:
        failure('检查方法已变化，请重新展开并确认取样。')
    for method in plan:
        count = submitted.get(method['id'], 0)
        if count > arrival.received_qty:
            failure(f"{method['name']}：样本数不能超过到货数量。")
        if not count and any(s['required'] for s in method['sections']):
            failure(f"{method['name']}为必检方法，请填写样本数。")
        if count and any(not s['item_names'] for s in method['sections']):
            failure(f"{method['name']}含没有启用点检项目的类别，请先补齐检验配置。")
        if count:
            # 先校验即将冻结的数值限值，避免生成既不能录入也不能重新取样的检验单。
            for item in method['items']:
                if item['value_type'] == 'NUMERIC':
                    _numeric_bounds(item)
    total = sum(submitted.values())
    if not total or total > MAX_SAMPLES:
        failure(f'至少取 1 个样本，单次各方法合计不得超过 {MAX_SAMPLES}。')
    now = timezone.now()
    doc = IncomingInspection.objects.create(arrival=arrival, number=f'IQC-{arrival.pk:09d}', sampled_by=actor, sampled_at=now)
    created = []
    for method in plan:
        count = submitted.get(method['id'], 0)
        if not count:
            continue
        parent = InspectionMethod.objects.create(inspection=doc, method_name=method['name'], sample_count=count,
                                                  items=method['items'], scope=method['sections'])
        InspectionSample.objects.bulk_create([InspectionSample(method=parent, number=index) for index in range(1, count + 1)])
        created.append({'method': parent.method_name, 'sample_count': count})
    InspectionAudit.objects.create(inspection=doc, actor=actor, action='SAMPLE', before={}, after={'methods': created}, reason='确认来料取样')
    return doc


def _numeric_bounds(item):
    name = item['name']
    raw_lower, raw_upper = item.get('lower_limit'), item.get('upper_limit')
    if raw_lower is None and raw_upper is None:
        failure(f'{name}：数值项目未配置判定上下限，无法自动判定。')
    try:
        lower = Decimal(raw_lower) if raw_lower is not None else None
        upper = Decimal(raw_upper) if raw_upper is not None else None
        if any(bound is not None and not bound.is_finite() for bound in (lower, upper)):
            raise InvalidOperation
        if lower is not None and upper is not None and lower > upper:
            raise InvalidOperation
    except (InvalidOperation, TypeError, ValueError):
        failure(f'{name}：数值项目的判定上下限无效，无法自动判定。')

    return lower, upper


def _numeric_result(item, value):
    try:
        measurement = Decimal(value)
        if not measurement.is_finite() or measurement.adjusted() > 12 or measurement.as_tuple().exponent < -6:
            raise InvalidOperation
    except InvalidOperation:
        failure(f"{item['name']}：请输入有效数值，最多六位小数。")
    # 只按取样时冻结的上下限判定，不回读当前配置。
    lower, upper = _numeric_bounds(item)
    outside = (lower is not None and measurement < lower) or (upper is not None and measurement > upper)
    return 'NG' if outside else 'OK'


def _point_result(item, entered):
    kind = item['value_type']
    value = entered.get('value', '').strip()
    if kind == 'NUMERIC':
        # 兼容旧客户端传入判定字段，但始终忽略人工结果。
        return {'value': value, 'result': _numeric_result(item, value)}
    if kind not in ('SELECT', 'TEXT'):
        failure(f"{item['name']}：不支持的点检项目判定方式。")
    result = entered.get('result')
    if result not in ('OK', 'NG'):
        failure(f"{item['name']}：请选择 OK 或 NG。")
    if kind == 'TEXT' and not value:
        failure(f"{item['name']}：请输入实测描述。")
    # 选项只保存判定。保留响应中的 value 键，避免旧客户端读取失败。
    return {'value': value if kind == 'TEXT' else '', 'result': result}


@transaction.atomic
def record_sample(inspection_id, sample_id, results, actor, reason):
    doc = IncomingInspection.objects.select_for_update().get(pk=inspection_id)
    if doc.status != 'PENDING':
        failure('质检单已完成，不可修改样本结果。')
    from django.shortcuts import get_object_or_404
    sample = get_object_or_404(InspectionSample.objects.select_related('method'), pk=sample_id, method__inspection=doc)
    items = {str(item['id']): item for item in sample.method.items}
    if set(items) != set(results):
        failure('请填写该样本的全部点检项目。')
    cleaned = {key: _point_result(item, results[key]) for key, item in items.items()}
    result = 'NG' if any(row['result'] == 'NG' for row in cleaned.values()) else 'OK'
    if sample.recorded_at and sample.results == cleaned:
        return
    if sample.recorded_at and not reason.strip():
        failure('改录已保存的样本需要填写原因。')
    before = {'sample': sample.id, 'result': sample.result, 'results': sample.results}
    sample.results, sample.result, sample.recorded_by, sample.recorded_at = cleaned, result, actor, timezone.now()
    sample.save(update_fields=['results', 'result', 'recorded_by', 'recorded_at'])
    InspectionAudit.objects.create(inspection=doc, actor=actor, action='RECORD', before=before,
                                   after={'sample': sample.id, 'result': result, 'results': cleaned}, reason=reason or '首次录入')


@transaction.atomic
def complete_inspection(inspection_id, actor):
    doc = IncomingInspection.objects.select_for_update().get(pk=inspection_id)
    if doc.status != 'PENDING':
        failure('质检单已经完成。')
    samples = InspectionSample.objects.filter(method__inspection=doc)
    if not samples.exists() or samples.filter(result='').exists():
        failure('请先保存所有检查方法下的全部样本结果。')
    doc.status = 'NG' if samples.filter(result='NG').exists() else 'OK'
    doc.completed_by, doc.completed_at = actor, timezone.now()
    doc.save(update_fields=['status', 'completed_by', 'completed_at'])
    InspectionAudit.objects.create(inspection=doc, actor=actor, action='COMPLETE', before={'status': 'PENDING'},
                                   after={'status': doc.status}, reason='按全部检查样本生成总判定')
