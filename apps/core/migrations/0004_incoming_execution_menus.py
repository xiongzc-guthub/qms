from django.db import migrations


LINKS = (('sampling', '来料取样'), ('inspection', '来料质量检验'))


def add(apps, editor):
    alias = editor.connection.alias
    menus = apps.get_model('core', 'Menu').objects.using(alias)
    roles = apps.get_model('core', 'Role').objects.using(alias)
    parent = menus.get(code='qc_iqc_config')
    role = roles.get(code='admin')
    for order, (kind, title) in enumerate(LINKS, 4):
        menu, _ = menus.get_or_create(code=f'qc_iqc_execution.{kind}', defaults={
            'name': title, 'parent_id': parent.pk, 'sort': order, 'path': f'/qc/incoming/{kind}',
        })
        role.menus.add(menu)


def remove(apps, editor):
    apps.get_model('core', 'Menu').objects.using(editor.connection.alias).filter(
        code__in=[f'qc_iqc_execution.{kind}' for kind, _ in LINKS],
    ).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0003_inspection_configuration_menus')]
    operations = [migrations.RunPython(add, remove)]
