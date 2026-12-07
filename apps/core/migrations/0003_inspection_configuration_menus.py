from django.db import migrations


MENU_GROUPS = (
    ("qc_definitions", "检验基础定义", "definitions", (
        ("categories", "检验类别定义"), ("check-methods", "检查方法定义"),
        ("scrap-attributes", "报废属性定义"), ("scrap-types", "报废类型定义"),
        ("processes", "工序定义"), ("process-scrap-rules", "工序报废关联定义"),
    )),
    ("qc_iqc_config", "来料检验（IQC）", "iqc", (
        ("contents", "来料检验内容定义"), ("sampling-ratios", "来料抽检比例定义"),
        ("material-attributes", "原材料检验属性定义"),
    )),
    ("qc_pqc_config", "过程检验（PQC）", "pqc", (
        ("contents", "过程检验内容定义"), ("category-settings", "检验类别配置"),
        ("control-plans", "控制计划配置"),
    )),
)


def add_configuration_menus(apps, schema_editor):
    menu = apps.get_model("core", "Menu")
    role = apps.get_model("core", "Role")
    alias = schema_editor.connection.alias
    admin, _ = role.objects.using(alias).get_or_create(code="admin", defaults={"name": "系统管理员"})
    for sort, (code, name, section, resources) in enumerate(MENU_GROUPS, start=1):
        parent, _ = menu.objects.using(alias).get_or_create(code=code, defaults={"name": name, "sort": sort})
        admin.menus.add(parent)
        for index, (resource, title) in enumerate(resources, start=1):
            child, _ = menu.objects.using(alias).get_or_create(code=f"{code}.{resource}", defaults={
                "name": title, "parent_id": parent.pk, "sort": index,
                "path": f"/qc/configuration/{section}/{resource}",
            })
            admin.menus.add(child)


def remove_configuration_menus(apps, schema_editor):
    menu = apps.get_model("core", "Menu")
    rows = menu.objects.using(schema_editor.connection.alias)
    for code, _, _, resources in MENU_GROUPS:
        rows.filter(code__in=[f"{code}.{resource}" for resource, _ in resources]).delete()
        rows.filter(code=code, children__isnull=True).delete()


class Migration(migrations.Migration):
    dependencies = [("core", "0002_alter_dept_table_comment_alter_menu_table_comment_and_more")]
    operations = [migrations.RunPython(add_configuration_menus, remove_configuration_menus)]
