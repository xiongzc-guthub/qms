from django.db import migrations


def move(apps, editor):
    alias = editor.connection.alias
    menus = apps.get_model('core', 'Menu').objects.using(alias)
    target = menus.get(code='qc_definitions')
    child, _ = menus.get_or_create(code='qc_defect.1', defaults={
        'name': '缺陷原因维护', 'path': '/qc/defect-reason', 'parent_id': target.pk, 'sort': 7,
    })
    roles = apps.get_model('core', 'Role').objects.using(alias)
    for role in roles.filter(menus=child):
        role.menus.add(target)
    roles.get(code='admin').menus.add(target, child)
    menus.filter(pk=child.pk).update(parent_id=target.pk, sort=7)
    menus.filter(code='qc_defect').update(is_visible=False)


def restore(apps, editor):
    alias = editor.connection.alias
    menus = apps.get_model('core', 'Menu').objects.using(alias)
    old = menus.filter(code='qc_defect').first()
    if old:
        menus.filter(code='qc_defect.1').update(parent_id=old.pk, sort=1)
        menus.filter(pk=old.pk).update(is_visible=True)
    else:
        menus.filter(code='qc_defect.1').delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0007_retire_order_placeholder_menus')]
    operations = [migrations.RunPython(move, restore)]
