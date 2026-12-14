import uuid

from django.db import migrations, models


def move_legacy_credentials(apps, schema_editor):
    receiver = apps.get_model('integration', 'PurchaseArrivalConfig')
    auth = apps.get_model('integration', 'StandardInboundAuthConfig')
    db = schema_editor.connection.alias
    legacy = receiver.objects.using(db).filter(pk=1).first()
    if legacy is not None:
        auth.objects.using(db).create(
            pk=1,
            enabled=legacy.enabled,
            account=legacy.account,
            password_hash=legacy.password_hash,
            generation=legacy.generation,
            exchange_window=legacy.exchange_window,
            exchange_count=legacy.exchange_count,
        )


class Migration(migrations.Migration):
    dependencies = [('integration', '0004_purchase_arrival_config')]

    operations = [
        migrations.CreateModel(
            name='StandardInboundAuthConfig',
            fields=[
                ('id', models.PositiveSmallIntegerField(db_comment='唯一配置固定为 1', default=1, primary_key=True, serialize=False, verbose_name='主键')),
                ('enabled', models.BooleanField(db_comment='是否允许签发和使用标准入站令牌', default=False, verbose_name='启用')),
                ('account', models.CharField(blank=True, db_comment='独立接口账号，不得与系统登录账号重复', max_length=150, verbose_name='接口账号')),
                ('password_hash', models.CharField(blank=True, db_comment='Django 单向密码哈希，不保存明文', max_length=128, verbose_name='密码哈希')),
                ('generation', models.UUIDField(db_comment='禁用、换密码或变更身份时更新，用于吊销令牌', default=uuid.uuid4, editable=False, verbose_name='凭证版本')),
                ('exchange_window', models.DateTimeField(blank=True, db_comment='全局令牌交换计数窗口的起点', null=True, verbose_name='限流窗口起点')),
                ('exchange_count', models.PositiveSmallIntegerField(db_comment='此窗口内全服务进程共享的尝试次数', default=0, verbose_name='交换次数')),
            ],
            options={
                'verbose_name': '标准入站认证配置',
                'verbose_name_plural': '标准入站认证配置',
                'db_table_comment': '标准入站接口共用的认证配置，默认关闭，不保存明文密码或令牌',
                'constraints': [models.CheckConstraint(condition=models.Q(id=1), name='integration_inbound_auth_singleton')],
            },
        ),
        # 回退不能无损地将两个独立开关合为一个；Django 显式拒绝反向迁移，避免丢失配置。
        migrations.RunPython(move_legacy_credentials),
        migrations.RemoveField(model_name='purchasearrivalconfig', name='account'),
        migrations.RemoveField(model_name='purchasearrivalconfig', name='password_hash'),
        migrations.RemoveField(model_name='purchasearrivalconfig', name='generation'),
        migrations.RemoveField(model_name='purchasearrivalconfig', name='exchange_window'),
        migrations.RemoveField(model_name='purchasearrivalconfig', name='exchange_count'),
        migrations.AlterField(
            model_name='purchasearrivalconfig', name='enabled',
            field=models.BooleanField('启用', default=False, db_comment='是否允许已认证的请求推送采购到货'),
        ),
        migrations.AlterModelTableComment(
            name='purchasearrivalconfig', table_comment='采购到货接收配置，仅保存独立的启停状态和审计身份，默认关闭',
        ),
    ]
