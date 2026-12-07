from django.db import migrations


CODES = ['qc_order', 'qc_order.1', 'qc_order.2', 'qc_order.3']


def retire(apps, editor):
    # 只撤下旧占位页及其已知子菜单，保留菜单 ID、授权绑定和真实 IQC 单据。
    apps.get_model('core', 'Menu').objects.using(editor.connection.alias).filter(code__in=CODES).update(is_visible=False)


def restore(apps, editor):
    apps.get_model('core', 'Menu').objects.using(editor.connection.alias).filter(code__in=CODES).update(is_visible=True)


class Migration(migrations.Migration):
    dependencies = [('core', '0006_incoming_navigation')]
    operations = [migrations.RunPython(retire, restore)]
