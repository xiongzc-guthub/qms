"""当前账号的表格列设置接口；只存显示偏好，不参与菜单与业务权限判定。

所有读写都以 request.user 为归属，接口不接受请求体里的账号字段，
避免一个账号读到或覆盖别人的列设置。
"""
import re
from collections.abc import Mapping

from django.db import IntegrityError, transaction
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.exceptions import ValidationError
from rest_framework.generics import GenericAPIView
from rest_framework.parsers import JSONParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import TableColumnPreference

MAX_COLUMNS = TableColumnPreference.MAX_COLUMNS
MAX_PAGE_KEY = 64
MAX_COLUMN_KEY = 64
MAX_COLUMN_LABEL = 64
PAGE_KEY = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
COLUMN_KEY = re.compile(r"[A-Za-z0-9_.]{1,64}")
COLUMN_FIELDS = ("key", "label", "visible")


class StrictString(serializers.CharField):
    """标识必须是原值字符串，不能把数字隐式转成字符串。"""

    def __init__(self, **kwargs):
        super().__init__(trim_whitespace=False, **kwargs)

    def to_internal_value(self, data):
        if not isinstance(data, str):
            self.fail("invalid")
        return super().to_internal_value(data)


class StrictBoolean(serializers.BooleanField):
    """是否显示只接受布尔值；'yes'、1 等宽泛写法无法通过，避免前后端理解不一致。"""

    def to_internal_value(self, data):
        if not isinstance(data, bool):
            self.fail("invalid")
        return super().to_internal_value(data)


class ColumnDefinitionSerializer(serializers.Serializer):
    key = StrictString(max_length=MAX_COLUMN_KEY)
    label = StrictString(max_length=MAX_COLUMN_LABEL)
    visible = StrictBoolean()

    def to_internal_value(self, data):
        if isinstance(data, Mapping):
            extra = set(data) - set(COLUMN_FIELDS)
            if extra:
                raise serializers.ValidationError({"non_field_errors": ["列定义只允许包含 key、label 和 visible。"]})
        return super().to_internal_value(data)

    # 按需求只校验字符集与长度：^[A-Za-z0-9_.]{1,64}$，因此单独的“.”也视为合法标识。
    def validate_key(self, value):
        if not COLUMN_KEY.fullmatch(value):
            raise serializers.ValidationError("列原名称只能包含字母、数字、下划线和点。")
        return value

    def validate_label(self, value):
        if not value.strip():
            raise serializers.ValidationError("列显示名称不能为空。")
        return value


class ColumnPreferenceWriteSerializer(serializers.Serializer):
    page_key = StrictString(max_length=MAX_PAGE_KEY)
    columns = serializers.ListField(child=ColumnDefinitionSerializer(), allow_empty=False, max_length=MAX_COLUMNS)

    def to_internal_value(self, data):
        if not isinstance(data, Mapping):
            raise serializers.ValidationError({"non_field_errors": ["请求体必须是包含 page_key 和 columns 的对象。"]})
        extra = set(data) - {"page_key", "columns"}
        if extra:
            raise serializers.ValidationError({"non_field_errors": ["只允许提交 page_key 和 columns。"]})
        return super().to_internal_value(data)

    def validate_page_key(self, value):
        if not PAGE_KEY.fullmatch(value):
            raise serializers.ValidationError("页面标识只能由小写字母、数字和短横线组成，最多 64 位。")
        return value

    def validate_columns(self, columns):
        keys = [column["key"] for column in columns]
        if len(keys) != len(set(keys)):
            raise serializers.ValidationError("列原名称不能重复。")
        if not any(column["visible"] for column in columns):
            raise serializers.ValidationError("至少保留一列显示。")
        return columns


class ColumnPreferenceResponseSerializer(serializers.Serializer):
    code = serializers.IntegerField()
    data = serializers.DictField()


class ColumnPreferenceSerializer(serializers.ModelSerializer):
    """单页列设置的响应结构，updated_at 与项目其余接口一致为 yyyy-MM-dd HH:mm:ss。"""

    class Meta:
        model = TableColumnPreference
        fields = ["page_key", "columns", "updated_at"]
        read_only_fields = fields


def column_preference_response(preference=None, items=None):
    """返回 {code:0, data:{items:[...]}} 或单页 {code:0, data:{page_key,columns,updated_at}}。"""
    if items is not None:
        return Response({"code": 0, "data": {"items": ColumnPreferenceSerializer(items, many=True).data}})
    if preference is None:
        return Response({"code": 0, "data": None})
    return Response({"code": 0, "data": ColumnPreferenceSerializer(preference).data})


class ColumnPreferenceView(GenericAPIView):
    """GET 列出当前账号全部列设置（可带 ?page_key=）；PUT 按页面新增或覆盖；DELETE 删除单页。"""

    permission_classes = [IsAuthenticated]
    parser_classes = [JSONParser]

    def get_queryset(self):
        return TableColumnPreference.objects.filter(owner=self.request.user)

    def get_serializer_class(self):
        return ColumnPreferenceWriteSerializer

    @staticmethod
    def requested_page_key(request):
        return request.query_params.get("page_key")

    @staticmethod
    def ensure_page_key(page_key):
        if not PAGE_KEY.fullmatch(page_key):
            raise ValidationError({"page_key": ["页面标识只能由小写字母、数字和短横线组成，最多 64 位。"]})
        return page_key

    @extend_schema(responses=ColumnPreferenceResponseSerializer)
    def get(self, request):
        page_key = self.requested_page_key(request)
        if page_key is None:
            items = self.get_queryset().order_by("page_key")
            return column_preference_response(items=items)
        self.ensure_page_key(page_key)
        return column_preference_response(self.get_queryset().filter(page_key=page_key).first())

    @extend_schema(request=ColumnPreferenceWriteSerializer, responses=ColumnPreferenceResponseSerializer)
    def put(self, request):
        serializer = ColumnPreferenceWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        columns = serializer.validated_data["columns"]
        page_key = serializer.validated_data["page_key"]
        try:
            preference, _ = self.save_preference(request.user, page_key, columns)
        except IntegrityError:
            # 同一账号快速连点时可能撞上 (owner, page_key) 唯一约束，重读后按覆盖重试一次。
            preference = self.get_queryset().get(page_key=page_key)
            preference.columns = columns
            preference.save(update_fields=["columns", "updated_at"])
        return column_preference_response(preference)

    @staticmethod
    def save_preference(owner, page_key, columns):
        with transaction.atomic():
            return TableColumnPreference.objects.update_or_create(
                owner=owner, page_key=page_key, defaults={"columns": columns},
            )

    @extend_schema(responses=ColumnPreferenceResponseSerializer)
    def delete(self, request):
        page_key = self.requested_page_key(request)
        if page_key is None:
            raise ValidationError({"page_key": ["缺少页面标识。"]})
        self.ensure_page_key(page_key)
        deleted, _ = self.get_queryset().filter(page_key=page_key).delete()
        if not deleted:
            return Response({"code": 404, "detail": "该页面的列设置不存在。"}, status=status.HTTP_404_NOT_FOUND)
        return Response({"code": 0, "data": {"page_key": page_key}})