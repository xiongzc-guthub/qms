from django.db import migrations


MENUS = (
    ('qc_last_piece_sampling', '末件检待取样', '/qc/last-piece/sampling', 40),
    ('qc_last_piece_inspection', '末件质量检验', '/qc/last-piece/inspection', 41),
)


def forward(apps, editor):
    manager = apps.get_model('core', 'Menu').objects.using(editor.connection.alias)
    parent = manager.get(code='qc_incoming')
    nodes = []
    for code, name, path, sort in MENUS:
        menu, _ = manager.get_or_create(code=code, defaults={
            'name': name, 'path': path, 'sort': sort, 'parent_id': parent.pk, 'menu_type': 'MENU',
        })
        nodes.append(menu)
    # 内置管理员可验收；不继承过程检的普通岗位授权。
    for role in apps.get_model('core', 'Role').objects.using(editor.connection.alias).filter(code__iexact='admin'):
        role.menus.add(parent, *nodes)


def backward(apps, editor):
    manager = apps.get_model('core', 'Menu').objects.using(editor.connection.alias)
    for code, _name, path, _sort in MENUS:
        manager.filter(code=code, path=path, parent__code='qc_incoming', children__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0012_process_inspection_menu')]
    operations = [migrations.RunPython(forward, backward)]
