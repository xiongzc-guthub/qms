from django.db import migrations

LINKS = ['qc_iqc_execution.sampling', 'qc_iqc_execution.inspection']


def forward(apps, editor):
    alias = editor.connection.alias
    menu = apps.get_model('core', 'Menu').objects.using(alias)
    roles = apps.get_model('core', 'Role').objects.using(alias)
    node, _ = menu.get_or_create(code='qc_incoming', defaults={'name': '来料检验', 'sort': 5})
    for role in roles.filter(menus__code__in=LINKS).distinct():
        role.menus.add(node)
    menu.filter(code__in=LINKS).update(parent_id=node.pk)
    menu.filter(code='qc_plan', name='质检管理').update(name='质检配置')


def backward(apps, editor):
    menus = apps.get_model('core', 'Menu').objects.using(editor.connection.alias)
    old = menus.get(code='qc_iqc_config')
    roles = apps.get_model('core', 'Role').objects.using(editor.connection.alias)
    for role in roles.filter(menus__code__in=LINKS).distinct():
        role.menus.add(old)
    menus.filter(code__in=LINKS).update(parent_id=old.pk)
    menus.filter(code='qc_incoming', children__isnull=True).delete()
    menus.filter(code='qc_plan', name='质检配置').update(name='质检管理')


class Migration(migrations.Migration):
    dependencies = [('core', '0005_directory_menus')]
    operations = [migrations.RunPython(forward, backward)]
