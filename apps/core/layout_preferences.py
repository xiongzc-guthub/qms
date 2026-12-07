"""当前账号的布局偏好接口；排序值不会成为权限或菜单来源。"""
import re
from collections.abc import Mapping
from io import BytesIO

from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import APIException
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import UserLayoutPreference

MAX_MODULES = 100
MAX_BLOCKS = 100
MAX_BLOCK_CARDS = 100
MAX_CARDS = 500
MAX_JSON_BYTES = 96 * 1024
CODE_PATTERN = r"[A-Za-z0-9_.-]{1,64}"
MODULE_CODE = re.compile(CODE_PATTERN)
BLOCK_KEY = re.compile(rf"{CODE_PATTERN}:{CODE_PATTERN}")
MENU_PATH = re.compile(r"/[A-Za-z0-9._~!$&'()+,;=@%/-]+")


class LayoutPayloadTooLarge(APIException):
    status_code = 413
    default_detail = "布局内容不能超过 96 KiB。"
    default_code = "layout_payload_too_large"


class LayoutJSONParser(JSONParser):
    def parse(self, stream, media_type=None, parser_context=None):
        data = stream.read(MAX_JSON_BYTES + 1)
        if len(data) > MAX_JSON_BYTES:
            raise LayoutPayloadTooLarge()
        return super().parse(BytesIO(data), media_type, parser_context)


class StrictString(serializers.CharField):
    """布局编码与路径必须是原值，不能隐式转换数字或去掉空格。"""

    def __init__(self, **kwargs):
        super().__init__(trim_whitespace=False, **kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class LayoutSerializer(serializers.Serializer):
    modules = serializers.ListField(child=StrictString(max_length=64), max_length=MAX_MODULES)
    cards = serializers.DictField(
        child=serializers.ListField(child=StrictString(max_length=128), max_length=MAX_BLOCK_CARDS),
    )

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            extra = set(data) - set(self.fields)
            if extra:
                raise serializers.ValidationError({"non_field_errors": ["只允许提交 modules 和 cards。"]})
            if isinstance(data.get("cards"), Mapping) and len(data["cards"]) > MAX_BLOCKS:
                raise serializers.ValidationError({"cards": [f"卡片分组不能超过 {MAX_BLOCKS} 项。"]})
        return super().to_internal_value(data)

    def validate_modules(self, modules):
        if any(not MODULE_CODE.fullmatch(code) for code in modules):
            raise serializers.ValidationError("模块编码只能包含字母、数字、下划线、点和短横线。")
        if len(modules) != len(set(modules)):
            raise serializers.ValidationError("模块编码不能重复。")
        return modules

    def validate_cards(self, cards):
        if sum(map(len, cards.values())) > MAX_CARDS:
            raise serializers.ValidationError(f"卡片顺序合计不能超过 {MAX_CARDS} 项。")
        if any(not BLOCK_KEY.fullmatch(key) for key in cards):
            raise serializers.ValidationError("卡片分组键必须为“模块编码:功能块编码”。")
        for paths in cards.values():
            if any(not MENU_PATH.fullmatch(path) or path.startswith("//") for path in paths):
                raise serializers.ValidationError("卡片必须使用站内菜单路径，不能包含查询参数或片段。")
            if len(paths) != len(set(paths)):
                raise serializers.ValidationError("同一分组中的卡片路径不能重复。")
        return cards


class LayoutResponseSerializer(serializers.Serializer):
    code = serializers.IntegerField()
    data = LayoutSerializer()


class LayoutPreferenceView(GenericAPIView):
    permission_classes = [IsAuthenticated]
    parser_classes = [LayoutJSONParser]
    serializer_class = LayoutSerializer

    @staticmethod
    def response(preference=None):
        return Response({
            "code": 0,
            "data": {"modules": preference.modules, "cards": preference.cards} if preference else {"modules": [], "cards": {}},
        })

    @extend_schema(responses=LayoutResponseSerializer)
    def get(self, request):
        preference = UserLayoutPreference.objects.filter(user=request.user).first()
        return self.response(preference)

    @extend_schema(responses=LayoutResponseSerializer)
    def put(self, request):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preference, _ = UserLayoutPreference.objects.update_or_create(user=request.user, defaults=serializer.validated_data)
        return self.response(preference)

    @extend_schema(responses=LayoutResponseSerializer)
    def delete(self, request):
        UserLayoutPreference.objects.filter(user=request.user).delete()
        return self.response()
