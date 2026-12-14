"""Preserve product ownership before the old MES snapshot column is removed."""
import json
from hmac import compare_digest, digest

from django.core.serializers.json import DjangoJSONEncoder
from django.db import migrations


# Frozen product inputs from both sides of the cutover, excluding request_id.
# 与基础数据接口当前的受管字段保持一致；历史行用旧集合复核后按此集合重算。
# 外部字段名与运行期一致；外键在取值时按模型字段名读取。
CURRENT_FIELDS = (
    'code', 'name', 'material_type', 'category', 'unit', 'spec', 'drawing_no', 'status', 'remark',
    'mes_source_id', 'mes_category', 'mes_model', 'mes_source_type',
)
LEGACY_FIELDS = tuple(field for field in CURRENT_FIELDS if field not in ('category', 'status')) + (
    'brand', 'unit_convert', 'net_weight', 'gross_weight', 'mes_color', 'mes_size', 'mes_definition',
)
FIELD_COLUMNS = {'category': 'category_id', 'dept_code': 'dept_id'}
BATCH_SIZE = 500


def managed_digest(key, values):
    serialized = json.dumps(['managed:v1', values], cls=DjangoJSONEncoder, ensure_ascii=True,
                            separators=(',', ':'), sort_keys=True, allow_nan=False)
    return digest(key.bytes, serialized.encode('ascii'), 'sha256').hex()


def migrate_product_ownership(apps, schema_editor):
    alias = schema_editor.connection.alias
    Config = apps.get_model('integration', 'MasterDataInboundConfig')
    Ownership = apps.get_model('integration', 'MasterDataInboundOwnership')
    Material = apps.get_model('masterdata', 'Material')
    config = Config.objects.using(alias).select_for_update().filter(pk='product').first()
    if config is None:
        return

    owners = Ownership.objects.using(alias).filter(interface_id=config.pk).order_by('pk')
    last_pk = 0
    while batch := list(owners.filter(pk__gt=last_pk)[:BATCH_SIZE]):
        last_pk = batch[-1].pk
        rows = Material.objects.using(alias).select_for_update().filter(pk__in=[owner.record_id for owner in batch])
        # 外键统一按列名取值，避免依赖 Django 对外部字段名的转换。
        columns = {field: FIELD_COLUMNS.get(field, field) for field in (*LEGACY_FIELDS, *CURRENT_FIELDS)}
        products = {row['pk']: row for row in rows.values('pk', *columns.values())}
        updates = []
        for owner in batch:
            product = products.get(owner.record_id)
            if product is None:
                continue  # Dangling ownership remains a conflict, not permission to recreate the record.
            previous = managed_digest(config.digest_key, {key: product[columns[key]] for key in LEGACY_FIELDS})
            if compare_digest(owner.fingerprint, previous):
                owner.fingerprint = managed_digest(
                    config.digest_key, {key: product[columns[key]] for key in CURRENT_FIELDS})
                updates.append(owner)
            # Do not adopt local changes, even if divergence was confined to a retired field.
        if updates:
            owners.bulk_update(updates, ['fingerprint'])
    # Leave request, delivery, and code digests untouched. Valid unchanged retries keep
    # their receipts; retired keys are rejected by ProductInput before receipt lookup.


class Migration(migrations.Migration):
    dependencies = [
        ('integration', '0006_masterdata_inbound'),
        ('masterdata', '0003_mes_definitions'),
    ]
    operations = [
        # The prior baselines cannot be safely reconstructed after the snapshot is dropped.
        migrations.RunPython(migrate_product_ownership),
    ]
