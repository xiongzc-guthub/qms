import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("qc_item", "0001_initial"),
        ("qc_plan", "0002_alter_plancategory_table_comment_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="qcitem",
            name="item_library",
            field=models.ForeignKey(
                "qc_item.qcitemlibrary",
                verbose_name="来源检验项目",
                null=True,
                blank=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="plan_items",
                db_comment="来源检验项目库编号；为空表示手录，方案标准不随项目库更新",
                help_text="可选项目库来源；手录项留空。方案名称、标准和工具独立保存。",
            ),
        ),
    ]
