"""过程检取样与录入入参，独立于来料检。"""

from rest_framework import serializers


class ProcessScopeInput(serializers.Serializer):
    material_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807, allow_null=True)
    process_step_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807, allow_null=True, default=None)
    inspection_category_id = serializers.IntegerField(min_value=1, max_value=9223372036854775807)


class ProcessPreviewInput(serializers.Serializer):
    scope = ProcessScopeInput()


class ProcessTakeInput(ProcessPreviewInput):
    fingerprint = serializers.RegexField(r'\A[0-9a-f]{64}\Z')
    submitted_quantity = serializers.DecimalField(max_digits=18, decimal_places=6)
    unit = serializers.CharField(max_length=32)
    sample_count = serializers.IntegerField(min_value=1, max_value=1000)


class ProcessPointInput(serializers.Serializer):
    value = serializers.CharField(max_length=500)
    result = serializers.ChoiceField(choices=('OK', 'NG'))


class ProcessRecordInput(serializers.Serializer):
    sample_number = serializers.IntegerField(min_value=1, max_value=1000)
    revision = serializers.IntegerField(min_value=0, max_value=2147483647)
    results = serializers.DictField(child=ProcessPointInput(), allow_empty=False)
    reason = serializers.CharField(max_length=300, allow_blank=True, default='')
