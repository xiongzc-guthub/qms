from django.db import migrations


MENUS = (
    ('qc_production_return_register', '生产退料送检登记', '/qc/production-return/registration', 59),
    ('qc_production_return_sampling', '生产退料检待取样', '/qc/production-return/sampling', 60),
    ('qc_production_return_inspection', '生产退料质量检验', '/qc/production-return/inspection', 61),
)


def forward(apps, editor):
    alias = editor.connection.alias
    manager = apps.get_model('core', 'Menu').objects.using(alias)
    parent = manager.get(code='qc_incoming')
    nodes = [manager.get_or_create(code=code, defaults={
        'name': name, 'path': path, 'sort': sort, 'parent_id': parent.pk, 'menu_type': 'MENU',
    })[0] for code, name, path, sort in MENUS]
    for role in apps.get_model('core', 'Role').objects.using(alias).filter(code__iexact='admin'):
        role.menus.add(parent, *nodes)


def backward(apps, editor):
    manager = apps.get_model('core', 'Menu').objects.using(editor.connection.alias)
    for code, _name, path, _sort in MENUS:
        manager.filter(code=code, path=path, parent__code='qc_incoming', children__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0017_sales_return_menus')]
    operations = [migrations.RunPython(forward, backward)]
