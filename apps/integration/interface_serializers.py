"""接口配置 / 接口监控的读写约束。"""
from rest_framework import serializers

from .interface_monitor import FIELD_COUNT_LIMIT, FIELD_VALUE_LIMIT, STATUS_FAILED, STATUS_SUCCESS

INTERFACE_DIRECTIONS = ('INBOUND', 'OUTBOUND')
INTERFACE_STATUSES = (STATUS_SUCCESS, STATUS_FAILED)


class InterfaceQuery(serializers.Serializer):
    direction = serializers.ChoiceField(choices=INTERFACE_DIRECTIONS, required=False)
    status = serializers.ChoiceField(choices=INTERFACE_STATUSES, required=False)
    search = serializers.CharField(max_length=128, required=False, allow_blank=True)


class ExecutionQuery(serializers.Serializer):
    status = serializers.ChoiceField(choices=INTERFACE_STATUSES, required=False)


class InterfaceRowSerializer(serializers.Serializer):
    """监控表一行：一个接口的配置状态与最近执行结果。"""

    key = serializers.CharField()
    group = serializers.CharField()
    name = serializers.CharField()
    direction = serializers.ChoiceField(choices=INTERFACE_DIRECTIONS)
    method = serializers.CharField()
    path = serializers.CharField(allow_blank=True)
    enabled = serializers.BooleanField()
    success_count = serializers.IntegerField(min_value=0)
    failure_count = serializers.IntegerField(min_value=0)
    last_status = serializers.ChoiceField(choices=('', *INTERFACE_STATUSES), allow_blank=True)
    last_at = serializers.DateTimeField(allow_null=True)
    last_error = serializers.CharField(allow_blank=True)


class InterfaceListResponse(serializers.Serializer):
    """统一分页包裹：与 StandardPagination 的返回结构一致。"""

    code = serializers.IntegerField(default=0)
    msg = serializers.CharField(default='')
    data = serializers.DictField()


class BoundedFieldsField(serializers.DictField):
    """传递字段对象：键数上限来自采集侧约束，这里再兜一层，值必须是长度受限的标量。"""

    def __init__(self, **kwargs):
        kwargs.setdefault('child', serializers.CharField(max_length=FIELD_VALUE_LIMIT, allow_blank=True))
        super().__init__(**kwargs)

    def to_representation(self, value):
        data = super().to_representation(value)
        return dict(list(data.items())[:FIELD_COUNT_LIMIT])


class ExecutionRowSerializer(serializers.Serializer):
    """执行明细一行：状态、安全原因、脱敏业务引用和传递的业务字段。"""

    id = serializers.IntegerField(min_value=1)
    status = serializers.ChoiceField(choices=INTERFACE_STATUSES)
    error = serializers.CharField(allow_blank=True)
    source_ref = serializers.CharField(allow_blank=True)
    occurred_at = serializers.DateTimeField()
    # 值一律是字符串等标量，逐值截断到 500 字，最多 60 个键。
    fields = BoundedFieldsField()
    # 该条记录写入时是否保留过字段快照；false 表示早期留痕，只可能是空明细。
    fields_recorded = serializers.BooleanField()