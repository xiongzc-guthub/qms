"""接口参数字典：哪些参数参与对接、对外参数名叫什么。

一行代表一个接口的一个参数字段；没有配置行时按默认（全部启用、对外名同内部名）处理。
配置只影响标准入站契约的字段集合与命名，不改动数据库列和界面表单。
"""
from django.db import models, transaction

from .models import MasterDataInterface


class InboundFieldConfig(models.Model):
    """接口参数字典：字段是否参与对接，以及对外参数名。"""

    id = models.BigAutoField('主键', primary_key=True, db_comment='自增主键')
    interface = models.CharField(
        '接口', max_length=32,
        db_comment='接口编码；当前支持四类基础数据，后续可扩展到其他标准入站接口',
    )
    field = models.CharField(
        '参数', max_length=64, db_comment='接口内部字段名，对应模型列或 request_id',
    )
    enabled = models.BooleanField(
        '是否启用', default=True, db_comment='关闭后该参数不再属于契约，报文带上按未定义字段拒绝',
    )
    external_name = models.CharField(
        '对外参数名', max_length=64, blank=True, default='',
        db_comment='对接方使用的参数名；空表示与内部字段名相同',
    )

    class Meta:
        verbose_name = '接口参数字典'
        verbose_name_plural = '接口参数字典'
        db_table = 'integration_inbound_field_config'
        db_table_comment = '标准入站接口的参数字典：是否启用与对外参数名'
        constraints = [
            models.UniqueConstraint(fields=('interface', 'field'), name='integration_inbound_field_unique'),
            models.CheckConstraint(
                condition=models.Q(interface__in=[key.value for key in MasterDataInterface]),
                name='integration_inbound_field_interface_valid',
            ),
        ]
        ordering = ('interface', 'field')

    def __str__(self):
        return f'{self.interface}.{self.field}'


def configured_fields(interface):
    """返回 {内部字段名: {'enabled': bool, 'external': 对外名}}；缺失字段按默认启用处理。"""
    return {
        row.field: {'enabled': row.enabled, 'external': row.external_name or row.field}
        for row in InboundFieldConfig.objects.filter(interface=interface)
    }


def save_fields(interface, entries):
    """整份保存一个接口的参数字典；entries 为 [{field, enabled, external_name}]。"""
    with transaction.atomic():
        InboundFieldConfig.objects.filter(interface=interface).delete()
        InboundFieldConfig.objects.bulk_create([
            InboundFieldConfig(interface=interface, field=entry['field'], enabled=entry['enabled'],
                               external_name=entry.get('external_name') or '')
            for entry in entries
        ])