from django.db import migrations


CODE = 'qc_definitions.processes'


def move(apps, editor, source, destination, sort):
    alias = editor.connection.alias
    menus = apps.get_model('core', 'Menu').objects.using(alias)
    roles = apps.get_model('core', 'Role').objects.using(alias)
    target = menus.get(code=destination)
    entry = menus.get(code=CODE)
    if entry.parent_id != menus.get(code=source).pk:
        return
    # 保留原菜单 ID、编码和路由，只移动入口；原来有权限的角色保留访问能力。
    for role in roles.filter(menus=entry).exclude(menus=target):
        role.menus.add(target)
    entry.parent_id = target.pk
    entry.sort = sort
    entry.save(using=alias, update_fields=['parent', 'sort'])


def forward(apps, editor):
    move(apps, editor, 'qc_definitions', 'md_base', 4)


def backward(apps, editor):
    # 不删除父菜单授权：它可能同时支持该角色的其他子菜单。
    move(apps, editor, 'md_base', 'qc_definitions', 5)


class Migration(migrations.Migration):
    dependencies = [('core', '0018_production_return_menus')]
    operations = [migrations.RunPython(forward, backward)]
