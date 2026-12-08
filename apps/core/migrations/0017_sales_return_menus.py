from django.db import migrations


MENUS = (
    ('qc_sales_return_register', '销售退货送检登记', '/qc/sales-return/registration', 56),
    ('qc_sales_return_sampling', '销售退货检待取样', '/qc/sales-return/sampling', 57),
    ('qc_sales_return_inspection', '销售退货质量检验', '/qc/sales-return/inspection', 58),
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
    dependencies = [('core', '0016_transfer_menus')]
    operations = [migrations.RunPython(forward, backward)]
