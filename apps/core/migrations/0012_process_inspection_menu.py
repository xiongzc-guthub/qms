from django.db import migrations

CODE = 'qc_process_inspection'
PATH = '/qc/process/inspection'


def forward(apps, editor):
    alias = editor.connection.alias
    menu = apps.get_model('core', 'Menu').objects.using(alias)
    parent = menu.get(code='qc_incoming')
    child, _ = menu.get_or_create(code=CODE, defaults={
        'name': '过程质量检验', 'path': PATH, 'parent_id': parent.pk,
        'menu_type': 'MENU', 'sort': 31,
    })
    for role in apps.get_model('core', 'Role').objects.using(alias).filter(code__iexact='admin'):
        role.menus.add(parent, child)


def backward(apps, editor):
    apps.get_model('core', 'Menu').objects.using(editor.connection.alias).filter(
        code=CODE, path=PATH, parent__code='qc_incoming', children__isnull=True,
    ).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0011_process_sampling_menu')]
    operations = [migrations.RunPython(forward, backward)]
