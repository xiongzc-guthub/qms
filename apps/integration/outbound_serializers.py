"""离线出站配置及双向集成监控的 HTTP 数据约束。"""
from collections.abc import Mapping

from django.db import IntegrityError, transaction
from rest_framework import serializers
from rest_framework.validators import UniqueTogetherValidator

from .models import OutboundConfig, OutboundEventType, OutboundStatus
from .outbound_fields import IQC_SOURCE_FIELDS, validate_field_mapping, validate_target_system, validate_target_url


class OutboundConfigSerializer(serializers.ModelSerializer):
    event_type = serializers.ChoiceField(choices=OutboundEventType.choices, default=OutboundEventType.IQC_COMPLETED)
    target_system = serializers.CharField(max_length=32, validators=[validate_target_system])
    target_url = serializers.CharField(max_length=512, trim_whitespace=False, validators=[validate_target_url])
    field_mapping = serializers.JSONField(validators=[validate_field_mapping])
    is_active = serializers.BooleanField(default=False, help_text='仅保存启用状态，不触发出站。')

    class Meta:
        model = OutboundConfig
        fields = ('id', 'event_type', 'target_system', 'target_url', 'field_mapping', 'is_active',
                  'created_at', 'updated_at')
        read_only_fields = ('id', 'created_at', 'updated_at')
        validators = [UniqueTogetherValidator(
            queryset=OutboundConfig.objects.all(), fields=('event_type', 'target_system'),
            message='此目标系统已配置该事件。',
        )]

    def to_internal_value(self, data):
        if isinstance(data, Mapping) and set(data) - {field.field_name for field in self._writable_fields}:
            # 不接受任何扩展设置，且不要将不受信任的字段名称回写到错误信息。
            raise serializers.ValidationError({'non_field_errors': ['配置中含不支持的字段。']})
        return super().to_internal_value(data)

    def validate_target_system(self, value):
        return value.upper()

    def save(self, **kwargs):
        try:
            with transaction.atomic():
                return super().save(**kwargs)
        except IntegrityError:
            # API 并发新增同一配置时，由数据库唯一约束最终裁决。
            values = {key: self.validated_data.get(key, getattr(self.instance, key, None))
                      for key in ('event_type', 'target_system')}
            if OutboundConfig.objects.filter(**values).exclude(pk=getattr(self.instance, 'pk', None)).exists():
                raise serializers.ValidationError({'target_system': ['此目标系统已配置该事件。']}) from None
            raise


MONITOR_DIRECTIONS = ('INBOUND', 'OUTBOUND')
MONITOR_STATUSES = ('RECEIVED', 'FAILED', *OutboundStatus.values)


class MonitorQuery(serializers.Serializer):
    direction = serializers.ChoiceField(choices=MONITOR_DIRECTIONS, required=False)
    status = serializers.ChoiceField(choices=MONITOR_STATUSES, required=False)
    search = serializers.CharField(max_length=128, required=False, allow_blank=True)


class MonitorRowSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    direction = serializers.ChoiceField(choices=MONITOR_DIRECTIONS)
    event_type = serializers.CharField()
    source_no = serializers.CharField()
    system = serializers.CharField()
    status = serializers.ChoiceField(choices=MONITOR_STATUSES)
    target_url = serializers.CharField(allow_null=True)
    created_at = serializers.DateTimeField()
    payload = serializers.JSONField(allow_null=True)
    receipt = serializers.JSONField(allow_null=True)
    error = serializers.CharField(allow_blank=True)


def _options(choices):
    return [{'value': key, 'label': label} for key, label in choices]


def outbound_options():
    return {
        'event_types': _options(OutboundEventType.choices),
        'source_fields': _options(IQC_SOURCE_FIELDS.items()),
    }
