from django.db import migrations

CODE = 'qc_process_sampling'
PATH = '/qc/process/sampling'


def forward(apps, editor):
    menus = apps.get_model('core', 'Menu').objects.using(editor.connection.alias)
    parent = menus.get(code='qc_incoming')
    # 不自动继承来料角色。由管理员按实际岗位单独授予过程检菜单。
    menu, _ = menus.get_or_create(code=CODE, defaults={
        'name': '过程检待取样', 'path': PATH, 'parent_id': parent.pk,
        'menu_type': 'MENU', 'sort': 30,
    })
    # 内置管理员角色不可通过界面编辑，显式授予；普通角色仍按岗位勾选。
    for role in apps.get_model('core', 'Role').objects.using(editor.connection.alias).filter(code__iexact='admin'):
        role.menus.add(parent, menu)


def backward(apps, editor):
    apps.get_model('core', 'Menu').objects.using(editor.connection.alias).filter(
        code=CODE, path=PATH, parent__code='qc_incoming', children__isnull=True,
    ).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0010_user_management')]
    operations = [migrations.RunPython(forward, backward)]
