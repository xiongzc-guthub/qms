"""对接 MES 的单用途采购到货 JSON 入口。"""
import logging
import re
from datetime import date, datetime, UTC
from unicodedata import category

from django.db import DatabaseError
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import MethodNotAllowed, ParseError, UnsupportedMediaType
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from .inbound_credentials import StandardInboundAuthentication
from .inbound_errors import InboundError
from .inbound_service import accept_purchase_arrival, log_failure, purchase_arrival_actor

logger = logging.getLogger(__name__)

_DATETIME_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-][0-9]{2}:[0-9]{2})")
_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


class StrictString(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str) or any(category(char) in {"Cc", "Cs"} for char in data):
            raise serializers.ValidationError("必须是无控制字符的 JSON 字符串。")
        return super().to_internal_value(data)


class StrictQuantity(serializers.IntegerField):
    def to_internal_value(self, data):
        if type(data) is not int:
            raise serializers.ValidationError("必须是 JSON 整数。")
        return data


class ArrivalTime(serializers.DateTimeField):
    def to_internal_value(self, data):
        if isinstance(data, str) and _DATETIME_RE.fullmatch(data):
            try:
                # 校验偏移分量，避免 datetime 归一化非标准 +00:60。
                if data.endswith("Z") or (int(data[-5:-3]) < 24 and int(data[-2:]) < 60):
                    return datetime.fromisoformat(data).astimezone(UTC)
            except (ValueError, OverflowError):
                pass
        raise serializers.ValidationError("必须是带时区偏移的 ISO 8601 时间，例如 2026-12-10T08:15:00+08:00。")


class ArrivalDate(serializers.DateField):
    def to_internal_value(self, data):
        if isinstance(data, str) and _DATE_RE.fullmatch(data):
            try:
                return date.fromisoformat(data)
            except ValueError:
                pass
        raise serializers.ValidationError("必须是 YYYY-MM-DD 格式的有效日期。")


class PurchaseArrivalInput(serializers.Serializer):
    external_id = StrictString(max_length=128)
    po_number = StrictString(max_length=64)
    material_code = StrictString(max_length=64)
    supplier_code = StrictString(max_length=64)
    received_qty = StrictQuantity(min_value=1, max_value=2147483647)
    received_at = ArrivalTime()
    lot_no = StrictString(max_length=64, required=False, allow_blank=True, default="")
    project_name = StrictString(max_length=128, required=False, allow_blank=True, default="")
    expected_date = ArrivalDate(required=False, allow_null=True, default=None)

    def to_internal_value(self, data):
        if isinstance(data, dict) and data.keys() - self.fields.keys():
            raise serializers.ValidationError({"non_field_errors": "报文包含未定义字段。"})
        return super().to_internal_value(data)


class PurchaseArrivalOutput(serializers.Serializer):
    code = serializers.IntegerField()
    data = inline_serializer('PurchaseArrivalResult', fields={
        'id': serializers.IntegerField(),
        'external_id': serializers.CharField(),
        'source_system': serializers.CharField(),
        'created': serializers.BooleanField(),
    })


class MesPurchaseArrivalView(APIView):
    authentication_classes = [StandardInboundAuthentication]
    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]
    http_method_names = ["post"]

    @extend_schema(request=PurchaseArrivalInput, responses={200: PurchaseArrivalOutput, 201: PurchaseArrivalOutput})
    def post(self, request):
        actor = purchase_arrival_actor()
        try:
            payload = request.data
        except ParseError:
            error = InboundError(400, "invalid_json", "请求体不是有效的 JSON。")
            log_failure(error)
            raise error from None
        except UnsupportedMediaType:
            error = InboundError(415, "unsupported_media_type", "仅支持 application/json 请求体。")
            log_failure(error)
            raise error from None
        serializer = PurchaseArrivalInput(data=payload)
        if not serializer.is_valid():
            error = InboundError(400, "invalid_payload", "请求字段未通过校验。", fields=serializer.errors)
            log_failure(error)
            raise error
        data = serializer.validated_data
        try:
            arrival, created = accept_purchase_arrival(data, actor)
        except InboundError as error:
            log_failure(error, external_id=data["external_id"])
            raise
        return Response({"code": 0, "data": {
            "id": arrival.pk,
            "external_id": arrival.external_id,
            "source_system": arrival.source_system,
            "created": created,
        }}, status=201 if created else 200)

    def handle_exception(self, exc):
        if isinstance(exc, DatabaseError):
            # 数据库错误可能携带原始列值，不能交给框架输出异常详情。
            logger.error("Purchase arrival inbound storage unavailable (%s).", type(exc).__name__)
            exc = InboundError(503, "storage_unavailable", "暂时无法保存采购到货，请稍后重试。")
        if isinstance(exc, MethodNotAllowed):
            exc = InboundError(405, "method_not_allowed", "仅支持 POST 请求。")
        if isinstance(exc, InboundError):
            headers = {"WWW-Authenticate": self.get_authenticate_header(self.request)} if exc.status == 401 else {}
            body = {"code": exc.code, "detail": exc.detail}
            if exc.fields:
                body["fields"] = exc.fields
            return Response(body, status=exc.status, headers=headers, exception=True)
        return super().handle_exception(exc)
