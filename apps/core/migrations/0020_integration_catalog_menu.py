from django.db import migrations


CODE = 'sys.integration'
PATH = '/sys/integration'


def add(apps, editor):
    alias = editor.connection.alias
    menus = apps.get_model('core', 'Menu').objects.using(alias)
    root = menus.get(code='sys')
    entry, _ = menus.get_or_create(code=CODE, defaults={
        'path': PATH, 'name': '接口功能', 'sort': 8, 'parent_id': root.pk, 'menu_type': 'MENU',
    })
    for role in apps.get_model('core', 'Role').objects.using(alias).filter(code='admin'):
        role.menus.add(root, entry)


def remove(apps, editor):
    apps.get_model('core', 'Menu').objects.using(editor.connection.alias).filter(
        code=CODE, path=PATH, parent__code='sys', children__isnull=True,
    ).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0019_move_process_definition_to_masterdata')]
    operations = [migrations.RunPython(add, remove)]
