from django.db import migrations


MENUS = (
    ('qc_transfer_register', '移库送检登记', '/qc/transfer/registration', 53),
    ('qc_transfer_sampling', '移库检待取样', '/qc/transfer/sampling', 54),
    ('qc_transfer_inspection', '移库质量检验', '/qc/transfer/inspection', 55),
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
    dependencies = [('core', '0015_shipment_menus')]
    operations = [migrations.RunPython(forward, backward)]
