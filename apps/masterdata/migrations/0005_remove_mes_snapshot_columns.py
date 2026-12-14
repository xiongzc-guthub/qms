"""删除早期 MES 快照来源列：主数据改由基础数据标准入站与本地界面维护。

来源映射只在 MES 一次性导入期使用，现已不再参与任何业务判断；
删除后产品与供应商编码统一可维护，历史流水仍通过编码回溯。
"""

from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('masterdata', '0004_remove_product_mes_definition'),
        # 先把标准入站归属摘要重算到收窄后的字段集合，再删列。
        ('integration', '0008_lean_contract_fingerprints'),
    ]

    operations = [
        migrations.RemoveField(
            model_name='historicalmaterial',
            name='mes_category',
        ),
        migrations.RemoveField(
            model_name='historicalmaterial',
            name='mes_color',
        ),
        migrations.RemoveField(
            model_name='historicalmaterial',
            name='mes_model',
        ),
        migrations.RemoveField(
            model_name='historicalmaterial',
            name='mes_size',
        ),
        migrations.RemoveField(
            model_name='historicalmaterial',
            name='mes_source_id',
        ),
        migrations.RemoveField(
            model_name='historicalmaterial',
            name='mes_source_type',
        ),
        migrations.RemoveField(
            model_name='material',
            name='mes_category',
        ),
        migrations.RemoveField(
            model_name='material',
            name='mes_color',
        ),
        migrations.RemoveField(
            model_name='material',
            name='mes_model',
        ),
        migrations.RemoveField(
            model_name='material',
            name='mes_size',
        ),
        migrations.RemoveField(
            model_name='material',
            name='mes_source_id',
        ),
        migrations.RemoveField(
            model_name='material',
            name='mes_source_type',
        ),
        migrations.RemoveField(
            model_name='supplier',
            name='mes_source_id',
        ),
    ]
