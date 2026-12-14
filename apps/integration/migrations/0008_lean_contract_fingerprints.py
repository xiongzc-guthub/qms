"""把标准入站的归属摘要重算到收窄后的字段集合，再允许删除 MES 快照列。

早期归属摘要按「含 MES 来源字段」的集合记录。若先删列，运行期再也无法还原那份摘要，
历史入站记录会被永久判定为冲突。因此这里在列仍存在时先比对旧集合、命中即改写成新摘要；
本地被人工改过的记录不重算，仍然保持冲突，语义不变。

依赖 masterdata 0004（列仍在）与 integration 0007（产品字段重基准）；masterdata 0005
再依赖本迁移，保证「先重算、后删列」。
"""
import json
from hmac import compare_digest, digest

from django.core.serializers.json import DjangoJSONEncoder
from django.db import migrations


# 历史上出现过的受管字段集合（由旧到新），与运行期 masterdata_service 保持一致。
LEGACY_FIELD_SETS = (
    ('code', 'name', 'material_type', 'unit', 'spec', 'drawing_no', 'remark', 'mes_source_id', 'mes_category',
     'mes_model', 'mes_source_type', 'brand', 'unit_convert', 'net_weight', 'gross_weight', 'mes_color',
     'mes_size', 'mes_definition'),
    ('code', 'name', 'material_type', 'unit', 'spec', 'drawing_no', 'remark',
     'mes_source_id', 'mes_category', 'mes_model', 'mes_source_type'),
    ('code', 'name', 'material_type', 'category', 'unit', 'spec', 'drawing_no', 'status', 'remark',
     'mes_source_id', 'mes_category', 'mes_model', 'mes_source_type'),
)
# 收窄后的受管字段：与当前 ProductInput / SupplierInput 一致（去掉 request_id）。
CURRENT_FIELDS = {
    'product': ('code', 'name', 'material_type', 'category', 'unit', 'spec', 'drawing_no', 'status', 'remark'),
    'supplier': ('code', 'name', 'is_active', 'remark', 'contact_name', 'phone', 'email', 'address',
                 'supplier_type', 'tax_rate', 'payment_terms', 'settlement_method', 'bank_name',
                 'order_acceptance_method', 'quotation_enabled'),
}
# 外部字段名到模型列名的映射；外键按列取值。
FIELD_COLUMNS = {'category': 'category_id', 'dept_code': 'dept_id'}
BATCH_SIZE = 500


def managed_digest(key, values):
    serialized = json.dumps(['managed:v1', values], cls=DjangoJSONEncoder, ensure_ascii=True,
                            separators=(',', ':'), sort_keys=True, allow_nan=False)
    return digest(key.bytes, serialized.encode('ascii'), 'sha256').hex()


def _values(record, fields):
    return {name: record[FIELD_COLUMNS.get(name, name)] for name in fields}


def rebase(apps, schema_editor):
    alias = schema_editor.connection.alias
    Config = apps.get_model('integration', 'MasterDataInboundConfig')
    Ownership = apps.get_model('integration', 'MasterDataInboundOwnership')
    for interface, current in CURRENT_FIELDS.items():
        config = Config.objects.using(alias).filter(pk=interface).first()
        if config is None:
            continue
        model = apps.get_model('masterdata', 'Supplier' if interface == 'supplier' else 'Material')
        available = {field.name for field in model._meta.concrete_fields}
        # 只用当前库里确实存在的列：更早的快照列（如 mes_definition）已被 0004 删除。
        candidates = [fields for fields in LEGACY_FIELD_SETS if set(fields) <= available]
        if not candidates:
            continue
        needed = {name for fields in candidates for name in fields} | set(current)
        columns = {name: FIELD_COLUMNS.get(name, name) for name in needed if name in available}
        owners = Ownership.objects.using(alias).filter(interface_id=config.pk).order_by('pk')
        last_pk = 0
        while batch := list(owners.filter(pk__gt=last_pk)[:BATCH_SIZE]):
            last_pk = batch[-1].pk
            rows = model.objects.using(alias).filter(pk__in=[owner.record_id for owner in batch])
            records = {row['pk']: row for row in rows.values('pk', *columns.values())}
            updates = []
            for owner in batch:
                record = records.get(owner.record_id)
                if record is None:
                    continue  # 悬挂归属保持冲突，不据此重建记录。
                matched = any(compare_digest(owner.fingerprint, managed_digest(config.digest_key, _values(record, fields)))
                              for fields in candidates)
                if not matched:
                    continue  # 本地已有人工修改，保持冲突。
                owner.fingerprint = managed_digest(config.digest_key, _values(record, current))
                updates.append(owner)
            if updates:
                Ownership.objects.using(alias).bulk_update(updates, ['fingerprint'])


def noop(apps, schema_editor):
    """回滚不还原摘要：旧集合已不再参与判断，反算回去没有意义。"""


class Migration(migrations.Migration):
    dependencies = [
        ('integration', '0007_product_inbound_ownership'),
        ('masterdata', '0004_remove_product_mes_definition'),
    ]
    operations = [migrations.RunPython(rebase, noop)]