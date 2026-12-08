"""按现存引用归类；不修改检验内容、专用授权或历史单据。"""
from collections import defaultdict

from django.db import migrations, models


ASSIGNMENTS = (
    ('LAST_PIECE', 'LastPieceCategory'),
    ('FINISHED_RECEIPT', 'FinishedReceiptCategory'),
    ('SHIPMENT', 'ShipmentCategory'),
    ('TRANSFER', 'TransferCategory'),
    ('SALES_RETURN', 'SalesReturnCategory'),
    ('PRODUCTION_RETURN', 'ProductionReturnCategory'),
)


def infer_work_types(apps, schema_editor):
    db_alias = schema_editor.connection.alias

    def rows(app, model):
        return apps.get_model(app, model).objects.using(db_alias)

    def ids(app, model, field):
        return rows(app, model).order_by().values_list(field, flat=True).distinct().iterator()

    dedicated = defaultdict(set)
    for work_type, model in ASSIGNMENTS:
        for category_id in ids('qc_order', model, 'inspection_category_id'):
            dedicated[category_id].add(work_type)

    source_types = {code for code, _ in ASSIGNMENTS} | {'PROCESS'}
    evidence = defaultdict(set, {pk: kinds.copy() for pk, kinds in dedicated.items()})
    for snapshot, work_type in rows('qc_order', 'ProcessExecutionOrder').order_by().values_list(
        'standard_snapshot', 'source__inspection_type',
    ).iterator():
        scope = snapshot.get('scope') if isinstance(snapshot, dict) else None
        category_id = scope.get('inspection_category_id') if isinstance(scope, dict) else None
        if type(category_id) is int and work_type in source_types:
            evidence[category_id].add(work_type)

    for model in ('IqcContentGroup', 'IqcSamplingRatio'):
        for category_id in ids('qc_iqc', model, 'category_id'):
            evidence[category_id].add('INCOMING')
    for model in ('PqcInspectionContent', 'PqcCategorySetting'):
        for category_id in ids('qc_pqc', model, 'inspection_category_id'):
            if category_id not in dedicated:
                evidence[category_id].add('PROCESS')

    assigned = defaultdict(list)
    ambiguous = []
    unbound = []
    categories = rows('qc_config', 'InspectionCategory')
    for category_id, code in categories.filter(work_type='').order_by('pk').values_list('pk', 'code').iterator():
        kinds = evidence[category_id]
        if len(kinds) == 1:
            assigned[next(iter(kinds))].append(category_id)
        elif kinds:
            ambiguous.append(f'{category_id}({code or "无编码"}):{"/".join(sorted(kinds))}')
        else:
            unbound.append(f'{category_id}({code or "无编码"})')
    for work_type, category_ids in assigned.items():
        for start in range(0, len(category_ids), 500):
            categories.filter(pk__in=category_ids[start:start + 500]).update(work_type=work_type)

    # 可在部署日志核对未分配类别。明确区分引用冲突和没有证据，不猜测、不修改配置内容。
    print('[检验类别归属] 已归类：' + (', '.join(f'{kind}={len(pks)}' for kind, pks in sorted(assigned.items())) or '无'))
    print('[检验类别归属] 引用冲突，保持未分配：' + (', '.join(ambiguous) or '无'))
    print('[检验类别归属] 没有引用，保持未分配：' + (', '.join(unbound) or '无'))


def restore_sqlite_category_codes(apps, schema_editor):
    # SQLite 重建类别表时清掉原编码触发器；PostgreSQL 原地改表不受影响。
    if schema_editor.connection.vendor != 'sqlite':
        return
    table = apps.get_model('qc_config', 'InspectionCategory')._meta.db_table
    quote = schema_editor.quote_name
    remove = f"DELETE FROM business_code_registry WHERE key=lower(trim(OLD.code)) AND owner_table='{table}' AND owner_id=OLD.id;"
    add = f"INSERT INTO business_code_registry SELECT lower(trim(NEW.code)), '{table}', NEW.id WHERE trim(NEW.code) <> '';"
    for suffix, event, body in (('i', 'INSERT', add), ('u', 'UPDATE OF code, id', remove + add), ('d', 'DELETE', remove)):
        schema_editor.execute(f'CREATE TRIGGER IF NOT EXISTS {quote(table + "_bc_" + suffix)} '
                              f'AFTER {event} ON {quote(table)} BEGIN {body} END;')


class Migration(migrations.Migration):

    dependencies = [
        ('qc_config', '0003_processscraprule_code'),
        ('qc_iqc', '0004_content_item_snapshots'),
        ('qc_pqc', '0003_local_item_definition'),
        ('qc_order', '0008_production_return'),
    ]

    operations = [
        migrations.AlterModelTableComment(
            name='inspectioncategory',
            table_comment='公共检验类别定义；每个类别归属一种检验作业',
        ),
        migrations.RunPython(migrations.RunPython.noop, restore_sqlite_category_codes),
        migrations.AddField(
            model_name='inspectioncategory',
            name='work_type',
            field=models.CharField(blank=True, choices=[('INCOMING', '来料检'), ('PROCESS', '过程检'), ('LAST_PIECE', '末件检'), ('FINISHED_RECEIPT', '完工入库检'), ('SHIPMENT', '发货检'), ('TRANSFER', '移库检'), ('SALES_RETURN', '销售退货检'), ('PRODUCTION_RETURN', '生产退料检'), ('EXCESS_RETURN', '余料退库检')], db_comment='检验类别唯一归属的作业类型；空字符串表示待确认的历史类别', db_index=True, default='', help_text='每个类别只归属一种检验作业。空值仅保留给未完成归属确认的历史类别。', max_length=17, verbose_name='作业归属'),
        ),
        migrations.AddConstraint(
            model_name='inspectioncategory',
            constraint=models.CheckConstraint(condition=models.Q(('work_type__in', ['', 'INCOMING', 'PROCESS', 'LAST_PIECE', 'FINISHED_RECEIPT', 'SHIPMENT', 'TRANSFER', 'SALES_RETURN', 'PRODUCTION_RETURN', 'EXCESS_RETURN'])), name='inspectioncategory_valid_work_type'),
        ),
        migrations.RunPython(infer_work_types, migrations.RunPython.noop),
        migrations.RunPython(restore_sqlite_category_codes, migrations.RunPython.noop),
    ]
