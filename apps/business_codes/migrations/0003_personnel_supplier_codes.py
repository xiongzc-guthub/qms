from django.db import migrations

TARGETS = ('Personnel', 'Supplier')


def register(apps, editor):
    registry = apps.get_model('business_codes', 'BusinessCode').objects.using(editor.connection.alias)
    quote = editor.quote_name
    postgres = editor.connection.vendor == 'postgresql'
    for target in TARGETS:
        model = apps.get_model('masterdata', target)
        table = model._meta.db_table
        if postgres:
            editor.execute(f'LOCK TABLE {quote(table)} IN SHARE ROW EXCLUSIVE MODE')
        for pk, value in model.objects.using(editor.connection.alias).values_list('pk', 'code').iterator():
            key = value.strip().lower()
            if not key:
                raise RuntimeError(f'{table} 记录 {pk} 未分配业务编码')
            registry.create(key=key, owner_table=table, owner_id=pk)
        if postgres:
            editor.execute(f"CREATE TRIGGER qms_business_code AFTER INSERT OR UPDATE OF code, id OR DELETE ON {quote(table)} FOR EACH ROW EXECUTE FUNCTION qms_sync_business_code('code')")
        else:
            delete = f"DELETE FROM business_code_registry WHERE key=lower(trim(OLD.code)) AND owner_table='{table}' AND owner_id=OLD.id;"
            insert = f"INSERT INTO business_code_registry SELECT lower(trim(NEW.code)), '{table}', NEW.id;"
            for suffix, event, body in (('i', 'INSERT', insert), ('u', 'UPDATE OF code, id', delete + insert), ('d', 'DELETE', delete)):
                editor.execute(f'CREATE TRIGGER {quote(table + "_bc_" + suffix)} AFTER {event} ON {quote(table)} BEGIN {body} END;')


def unregister(apps, editor):
    quote = editor.quote_name
    for target in TARGETS:
        table = apps.get_model('masterdata', target)._meta.db_table
        if editor.connection.vendor == 'postgresql':
            editor.execute(f'DROP TRIGGER IF EXISTS qms_business_code ON {quote(table)}')
        else:
            for suffix in 'iud':
                editor.execute(f'DROP TRIGGER IF EXISTS {quote(table + "_bc_" + suffix)}')
        apps.get_model('business_codes', 'BusinessCode').objects.using(editor.connection.alias).filter(owner_table=table).delete()


class Migration(migrations.Migration):
    dependencies = [('business_codes', '0002_enforce_encoding'), ('masterdata', '0002_personnel_supplier')]
    operations = [migrations.RunPython(register, unregister)]
