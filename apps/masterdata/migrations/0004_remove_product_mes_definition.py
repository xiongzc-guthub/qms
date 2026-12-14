from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ('masterdata', '0003_mes_definitions'),
        # 先利用旧快照校验已有入站归属，再删除快照列。
        ('integration', '0007_product_inbound_ownership'),
    ]

    operations = [
        migrations.RemoveField(model_name='historicalmaterial', name='mes_definition'),
        migrations.RemoveField(model_name='material', name='mes_definition'),
    ]
