from django.db import migrations


DIRECTORY_LINKS = (
    ('md:personnel:list', '人员定义', '/md/personnel', 2),
    ('md:supplier:list', '供应商定义', '/md/suppliers', 3),
)


def add(apps, editor):
    alias = editor.connection.alias
    menus = apps.get_model('core', 'Menu').objects.using(alias)
    roles = apps.get_model('core', 'Role').objects.using(alias)
    parent, _ = menus.get_or_create(code='md_base', defaults={'name': '基础数据', 'sort': 0})
    system, _ = menus.get_or_create(code='sys', defaults={'name': '系统管理', 'sort': 100})
    role = roles.get(code='admin')
    menu, _ = menus.get_or_create(code='sys.2', defaults={'name': '角色管理', 'parent_id': system.pk, 'path': '/sys/2', 'sort': 2})
    role.menus.add(parent, system, menu)
    for code, name, path, sort in DIRECTORY_LINKS:
        row, _ = menus.get_or_create(code=code, defaults={'name': name, 'parent_id': parent.pk, 'path': path, 'sort': sort})
        role.menus.add(row)


def remove(apps, editor):
    # 系统管理和基础数据历史菜单可能早于此迁移，回滚仅撤下新功能入口。
    apps.get_model('core', 'Menu').objects.using(editor.connection.alias).filter(
        code__in=[code for code, _, _, _ in DIRECTORY_LINKS]).delete()


class Migration(migrations.Migration):
    dependencies = [('core', '0004_incoming_execution_menus')]
    operations = [migrations.RunPython(add, remove)]
