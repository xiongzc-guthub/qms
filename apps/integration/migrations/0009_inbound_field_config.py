"""接口参数字典：记录每个标准入站接口的字段启停与对外参数名。

不建配置行时全部按默认（启用、对外名同内部名）处理，因此不需要数据初始化。
"""

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('integration', '0008_lean_contract_fingerprints'),
    ]

    operations = [
        migrations.CreateModel(
            name='InboundFieldConfig',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('interface', models.CharField(db_comment='接口编码；当前支持四类基础数据，后续可扩展到其他标准入站接口', max_length=32, verbose_name='接口')),
                ('field', models.CharField(db_comment='接口内部字段名，对应模型列或 request_id', max_length=64, verbose_name='参数')),
                ('enabled', models.BooleanField(db_comment='关闭后该参数不再属于契约，报文带上按未定义字段拒绝', default=True, verbose_name='是否启用')),
                ('external_name', models.CharField(blank=True, db_comment='对接方使用的参数名；空表示与内部字段名相同', default='', max_length=64, verbose_name='对外参数名')),
            ],
            options={
                'verbose_name': '接口参数字典',
                'verbose_name_plural': '接口参数字典',
                'db_table': 'integration_inbound_field_config',
                'db_table_comment': '标准入站接口的参数字典：是否启用与对外参数名',
                'ordering': ('interface', 'field'),
                'constraints': [models.UniqueConstraint(fields=('interface', 'field'), name='integration_inbound_field_unique'), models.CheckConstraint(condition=models.Q(('interface__in', ['product', 'supplier', 'personnel', 'process'])), name='integration_inbound_field_interface_valid')],
            },
        ),
    ]
