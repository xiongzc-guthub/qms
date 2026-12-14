"""报废工作单的只读展示和明确的动作请求。"""
from decimal import Decimal

from rest_framework import serializers

from .models import ScrapConfirmation, ScrapSimulationReceipt, ScrapStatus, ScrapTransitionAudit


class ScrapSimulationReceiptSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScrapSimulationReceipt
        fields = ("receipt_no", "mode", "state", "recorded_at")
        read_only_fields = fields


class ScrapTransitionAuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = ScrapTransitionAudit
        fields = ("action", "from_status", "to_status", "reason", "confirmed_quantity", "operator", "created_at")
        read_only_fields = fields


class ScrapConfirmationSerializer(serializers.ModelSerializer):
    simulation_receipt = ScrapSimulationReceiptSerializer(read_only=True)

    class Meta:
        model = ScrapConfirmation
        fields = (
            "id", "scrap_no", "source_system", "task_card_no", "work_order_no", "product_code", "product_name",
            "product_spec", "drawing_no", "process_name", "scrap_type", "declared_quantity", "unit",
            "declared_reason", "applicant", "declared_at", "status", "decision", "confirmed_quantity",
            "decision_reason", "completed_at", "updated_at", "simulation_receipt",
        )
        read_only_fields = fields


class ScrapConfirmationDetailSerializer(ScrapConfirmationSerializer):
    audit_history = ScrapTransitionAuditSerializer(many=True, read_only=True)

    class Meta(ScrapConfirmationSerializer.Meta):
        fields = ScrapConfirmationSerializer.Meta.fields + ("audit_history",)
        read_only_fields = fields


class ScrapListQuery(serializers.Serializer):
    status = serializers.ChoiceField(choices=ScrapStatus.choices, required=False)
    task_card = serializers.CharField(max_length=120, required=False)
    search = serializers.CharField(max_length=180, required=False, allow_blank=True)


class ScrapReasonInput(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class ScrapConfirmInput(ScrapReasonInput):
    expected_status = serializers.ChoiceField(choices=(ScrapStatus.PENDING, ScrapStatus.REVIEW))
    confirmed_quantity = serializers.DecimalField(max_digits=14, decimal_places=3, min_value=Decimal("0.001"))
