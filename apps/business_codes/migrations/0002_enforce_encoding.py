from django.db import migrations


# 固定迁移范围：未来新增的定义表应通过之后的迁移接入。
TARGETS = [
    ('masterdata', 'Material', 'code', 'MAT'), ('masterdata', 'MaterialCategory', 'code', 'MCT'),
    ('qc_item', 'QcItemLibrary', 'code', 'ITEM'), ('qc_defect', 'DefectCategory', 'code', 'DCT'),
    ('qc_defect', 'DefectReason', 'code', 'DEF'), ('qc_plan', 'PlanCategory', 'code', 'PLC'),
    ('qc_plan', 'QcPlan', 'plan_no', 'QP'), ('qc_config', 'InspectionCategory', 'code', 'ICT'),
    ('qc_config', 'CheckMethod', 'code', 'CM'), ('qc_config', 'ScrapAttribute', 'code', 'SA'),
    ('qc_config', 'ScrapType', 'code', 'ST'), ('qc_config', 'ProcessStep', 'code', 'PROC'),
    ('qc_config', 'ProcessScrapRule', 'code', 'PSR'), ('qc_iqc', 'IqcContentGroup', 'code', 'ICG'),
    ('qc_iqc', 'IqcContent', 'code', 'IQC'), ('qc_iqc', 'IqcSamplingRatio', 'code', 'ISR'),
    ('qc_iqc', 'IqcMaterialAttribute', 'code', 'IMA'), ('qc_pqc', 'PqcInspectionContent', 'code', 'PQC'),
    ('qc_pqc', 'PqcCategorySetting', 'code', 'PCS'), ('qc_pqc', 'PqcControlPlan', 'code', 'PCP'),
]

POSTGRES = '''
CREATE FUNCTION qms_sync_business_code() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE prior_key text; next_key text;
BEGIN
    IF TG_OP <> 'INSERT' THEN
        prior_key := lower(btrim(to_jsonb(OLD)->>TG_ARGV[0]));
    END IF;
    IF TG_OP <> 'DELETE' THEN
        next_key := lower(btrim(to_jsonb(NEW)->>TG_ARGV[0]));
        IF next_key IS NULL OR next_key = '' THEN
            RAISE EXCEPTION '业务编码不能为空' USING ERRCODE = '23514';
        END IF;
    END IF;
    IF TG_OP = 'UPDATE' AND next_key = prior_key AND NEW.id = OLD.id THEN RETURN NEW; END IF;
    IF TG_OP <> 'INSERT' THEN
        DELETE FROM business_code_registry WHERE key = prior_key AND owner_table = TG_TABLE_NAME AND owner_id = OLD.id;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        INSERT INTO business_code_registry (key, owner_table, owner_id) VALUES(next_key, TG_TABLE_NAME, NEW.id);
        RETURN NEW;
    END IF;
    RETURN OLD;
END;
$$;
'''


def enable(apps, schema_editor):
    alias = schema_editor.connection.alias
    postgres = schema_editor.connection.vendor == 'postgresql'
    sqlite = schema_editor.connection.vendor == 'sqlite'
    if not (postgres or sqlite):
        raise RuntimeError('统一编码迁移仅支持 PostgreSQL 或隔离测试 SQLite')
    quote = schema_editor.quote_name
    targets = [(apps.get_model(app, model), field, prefix) for app, model, field, prefix in TARGETS]
    if postgres:
        schema_editor.execute('LOCK TABLE ' + ', '.join(quote(model._meta.db_table) for model, _, _ in targets) + ' IN SHARE ROW EXCLUSIVE MODE')
    registry = apps.get_model('business_codes', 'BusinessCode').objects.using(alias)
    occupied = {}
    missing = []
    for model, field, prefix in targets:
        table = model._meta.db_table
        for pk, value in model.objects.using(alias).order_by('pk').values_list('pk', field).iterator():
            key = (value or '').strip().lower()
            if not key:
                missing.append((model, field, prefix, pk))
            elif key in occupied:
                raise RuntimeError(f'已有业务编码冲突：{key}，请核对 {occupied[key]} 与 {(table, pk)} 后重试；没有覆盖旧编码。')
            else:
                occupied[key] = (table, pk)
    for model, field, prefix, pk in missing:
        counter = 1
        while (code := f'{prefix}-{counter:06d}').lower() in occupied:
            counter += 1
        model.objects.using(alias).filter(pk=pk).update(**{field: code})
        occupied[code.lower()] = (model._meta.db_table, pk)
    registry.bulk_create([registry.model(key=key, owner_table=table, owner_id=pk) for key, (table, pk) in occupied.items()], batch_size=1000)

    if postgres:
        schema_editor.execute(POSTGRES)
    for model, field, _ in targets:
        table = model._meta.db_table
        if postgres:
            schema_editor.execute(f"CREATE TRIGGER qms_business_code AFTER INSERT OR UPDATE OF {quote(field)}, id OR DELETE ON {quote(table)} FOR EACH ROW EXECUTE FUNCTION qms_sync_business_code('{field}')")
        else:
            # SQLite 仅用于隔离测试，允许旧 fixture 直接建立无编码记录；API 仍保证生成。
            old = f'lower(trim(OLD.{quote(field)}))'
            new = f'lower(trim(NEW.{quote(field)}))'
            delete = f"DELETE FROM business_code_registry WHERE key={old} AND owner_table='{table}' AND owner_id=OLD.id;"
            insert = f"INSERT INTO business_code_registry SELECT {new}, '{table}', NEW.id WHERE {new} <> '';"
            for suffix, event, body in (('i', 'INSERT', insert), ('u', 'UPDATE OF '+quote(field)+', id', delete+insert), ('d', 'DELETE', delete)):
                schema_editor.execute(f'CREATE TRIGGER {quote(table+"_bc_"+suffix)} AFTER {event} ON {quote(table)} BEGIN {body} END;')


def disable(apps, schema_editor):
    quote = schema_editor.quote_name
    postgres = schema_editor.connection.vendor == 'postgresql'
    for app, name, _, _ in TARGETS:
        table = apps.get_model(app, name)._meta.db_table
        if postgres:
            schema_editor.execute(f'DROP TRIGGER IF EXISTS qms_business_code ON {quote(table)}')
        else:
            for suffix in 'iud':
                schema_editor.execute(f'DROP TRIGGER IF EXISTS {quote(table+"_bc_"+suffix)}')
    if postgres:
        schema_editor.execute('DROP FUNCTION IF EXISTS qms_sync_business_code()')
    apps.get_model('business_codes', 'BusinessCode').objects.using(schema_editor.connection.alias).all().delete()


class Migration(migrations.Migration):
    dependencies = [
        ('business_codes', '0001_initial'), ('masterdata', '0001_initial'), ('qc_defect', '0001_initial'),
        ('qc_item', '0001_initial'), ('qc_plan', '0003_qcitem_item_library'), ('qc_config', '0003_processscraprule_code'),
        ('qc_iqc', '0003_content_groups'), ('qc_pqc', '0002_configuration_codes'),
    ]
    operations = [migrations.RunPython(enable, disable)]
