from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = []
    operations = [migrations.CreateModel(
        name='BusinessCode',
        fields=[
            ('key', models.CharField('规范编码', max_length=256, primary_key=True, serialize=False, db_comment='编码去除首尾空白并转小写；跨业务表唯一')),
            ('owner_table', models.CharField('来源表', max_length=64, db_comment='当前占用该编码的业务表名')),
            ('owner_id', models.PositiveBigIntegerField('来源行', db_comment='当前占用该编码的业务记录主键')),
        ],
        options={'db_table': 'business_code_registry', 'db_table_comment': '全系统业务定义和主数据编码登记，防止跨表重复', 'verbose_name': '全局业务编码'},
    )]
