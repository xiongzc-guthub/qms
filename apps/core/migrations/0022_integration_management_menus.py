"""系统管理下的「接口管理」分组：接口配置、接口调试、接口监控三个子功能。

0020 只在「系统管理」下建了一个扁平菜单「接口功能」（sys.integration）。
本迁移把它改造成可展开的分组「接口管理」，并补上三个子菜单；菜单仍是权限点，
所以必须把已有授权（以及内置 admin 角色）复制到新子菜单，旧角色才不会被挡在门外。
"""
from django.db import migrations


PARENT_CODE = 'sys.integration'
PARENT_NAME = '接口管理'
PARENT_PATH = '/sys/integration'
PREVIOUS_PARENT_NAME = '接口功能'

# （编码，名称，路由，排序）
CHILDREN = (
    ('sys.integration.config', '接口配置', '/sys/integration', 1),
    ('sys.integration.debug', '接口调试', '/sys/integration/debug', 2),
    ('sys.integration.monitor', '接口监控', '/sys/integration/monitor', 3),
)
CHILD_CODES = tuple(code for code, _, _, _ in CHILDREN)


def forward(apps, editor):
    alias = editor.connection.alias
    menus = apps.get_model('core', 'Menu').objects.using(alias)
    roles = apps.get_model('core', 'Role').objects.using(alias)

    root = menus.filter(code='sys').first()
    parent, _ = menus.get_or_create(code=PARENT_CODE, defaults={
        'name': PARENT_NAME, 'path': PARENT_PATH, 'sort': 8,
        'parent_id': root.pk if root else None, 'menu_type': 'MENU',
    })
    # 父级现在可点击进入模块首页，因此必须带上路由；名称统一为「接口管理」。
    parent.name = PARENT_NAME
    parent.path = PARENT_PATH
    parent.menu_type = 'MENU'
    if root:
        parent.parent_id = root.pk
    parent.save(update_fields=['name', 'path', 'menu_type', 'parent'])

    children = []
    for code, name, path, sort in CHILDREN:
        child, _ = menus.get_or_create(code=code, defaults={
            'name': name, 'path': path, 'sort': sort, 'parent_id': parent.pk, 'menu_type': 'MENU',
        })
        child.sort = sort
        child.save(update_fields=['sort'])
        children.append(child)

    # 先复制授权：任何已拥有父菜单的角色沿用同一批子功能。
    already_authorized = roles.filter(menus__code=PARENT_CODE).distinct()
    for role in already_authorized:
        role.menus.add(*children)
    admin, _ = roles.get_or_create(code='admin', defaults={'name': '系统管理员'})
    admin.menus.add(parent, *children)


def backward(apps, editor):
    alias = editor.connection.alias
    menus = apps.get_model('core', 'Menu').objects.using(alias)
    menus.filter(code__in=CHILD_CODES).delete()
    # 只有仍在 0020 建出的位置和名称上，才恢复旧名称，避免覆盖后来的人工改名。
    menus.filter(code=PARENT_CODE, name=PARENT_NAME, path=PARENT_PATH, children__isnull=True).update(
        name=PREVIOUS_PARENT_NAME,
    )


class Migration(migrations.Migration):
    dependencies = [
        ('core', '0021_table_column_preference'),
        ('core', '0020_integration_catalog_menu'),
    ]
    operations = [migrations.RunPython(forward, backward)]