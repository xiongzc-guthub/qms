"""管理员维护标准入站认证/接收开关，及对接方换取标准入站令牌。"""
import logging
import re
from unicodedata import category

from django.db import DatabaseError
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import ParseError, UnsupportedMediaType
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny, BasePermission
from rest_framework.renderers import JSONRenderer
from rest_framework.response import Response
from rest_framework.views import APIView

from .inbound_credentials import (
    BEARER_CHALLENGE,
    EXCHANGE_WINDOW,
    TOKEN_TTL,
    current_config,
    exchange_credential,
    reserve_exchange_attempt,
    service_unavailable,
    update_config,
)
from .inbound_errors import InboundError
from .inbound_service import current_purchase_arrival_config, update_purchase_arrival_config

logger = logging.getLogger(__name__)
_ACCOUNT_RE = re.compile(r'[A-Za-z0-9_.@+-]{0,150}')


class AccountField(serializers.CharField):
    def to_internal_value(self, data):
        if not isinstance(data, str) or not _ACCOUNT_RE.fullmatch(data):
            raise serializers.ValidationError('接口账号须为 1–150 位英文字母、数字或 _.@+-。')
        return super().to_internal_value(data)


class PasswordField(serializers.CharField):
    @sensitive_variables('data')
    def to_internal_value(self, data):
        if not isinstance(data, str) or not data.strip() or any(category(char) in {'Cc', 'Cs'} for char in data):
            raise serializers.ValidationError('请输入有效的接口密码。')
        return super().to_internal_value(data)


class StrictObject(serializers.Serializer):
    @sensitive_variables('data')
    def to_internal_value(self, data):
        if isinstance(data, dict) and data.keys() - self.fields.keys():
            raise serializers.ValidationError({'non_field_errors': ['请求包含未定义字段。']})
        return super().to_internal_value(data)


class ReceiverConfigInput(StrictObject):
    enabled = serializers.BooleanField()

    @sensitive_variables('data')
    def to_internal_value(self, data):
        if isinstance(data, dict) and 'enabled' in data and type(data['enabled']) is not bool:
            raise serializers.ValidationError({'enabled': '必须是 JSON 布尔值。'})
        return super().to_internal_value(data)


class AuthConfigInput(ReceiverConfigInput):
    account = AccountField(allow_blank=True, trim_whitespace=False, max_length=150)
    password = PasswordField(required=False, write_only=True, trim_whitespace=False, min_length=8, max_length=256)


class ReceiverConfigOutput(serializers.Serializer):
    enabled = serializers.BooleanField()


class AuthConfigOutput(ReceiverConfigOutput):
    account = serializers.CharField(allow_blank=True)
    has_password = serializers.BooleanField()


class ExchangeInput(StrictObject):
    account = AccountField(trim_whitespace=False, max_length=150)
    password = PasswordField(write_only=True, trim_whitespace=False, max_length=256)


class ExchangeOutput(serializers.Serializer):
    access_token = serializers.CharField()
    token_type = serializers.CharField()
    expires_in = serializers.IntegerField()


class IntegrationSuperuser(BasePermission):
    message = '仅系统超级管理员可查看或修改标准入站配置。'

    def has_permission(self, request, view):
        user = request.user
        return (user.is_authenticated and user.is_superuser and user.account_is_available()
                and not user.must_change_password)


class CredentialsView(APIView):
    parser_classes = [JSONParser]
    renderer_classes = [JSONRenderer]
    # 数据和错误都不可缓存；配置响应也含有服务账号名。
    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response['Cache-Control'] = 'no-store'
        return response

    def handle_exception(self, exc):
        if isinstance(exc, DatabaseError):
            logger.error('Inbound configuration storage unavailable (%s).', type(exc).__name__)
            exc = service_unavailable()
        elif isinstance(exc, ParseError):
            exc = InboundError(400, 'invalid_json', '请求体不是有效的 JSON。')
        elif isinstance(exc, UnsupportedMediaType):
            exc = InboundError(415, 'unsupported_media_type', '仅支持 application/json 请求体。')
        if isinstance(exc, InboundError):
            body = {'code': exc.code, 'detail': exc.detail}
            if exc.fields:
                body['fields'] = exc.fields
            headers = {'WWW-Authenticate': BEARER_CHALLENGE} if exc.status == 401 else {}
            return Response(body, status=exc.status, headers=headers, exception=True)
        return super().handle_exception(exc)


def config_response(config):
    return Response({'enabled': bool(config and config.enabled), 'account': config.account if config else '',
                     'has_password': bool(config and config.password_hash)})


class StandardInboundAuthConfigView(CredentialsView):
    permission_classes = [IntegrationSuperuser]
    http_method_names = ['get', 'put']

    @extend_schema(responses=AuthConfigOutput)
    def get(self, request):
        return config_response(current_config())

    @extend_schema(request=AuthConfigInput, responses=AuthConfigOutput)
    @sensitive_variables('serializer')
    def put(self, request):
        serializer = AuthConfigInput(data=request.data)
        if not serializer.is_valid():
            raise InboundError(400, 'invalid_config', '请求字段未通过校验。', fields=serializer.errors)
        return config_response(update_config(**serializer.validated_data))


class PurchaseArrivalConfigView(CredentialsView):
    permission_classes = [IntegrationSuperuser]
    http_method_names = ['get', 'put']

    @extend_schema(responses=ReceiverConfigOutput)
    def get(self, request):
        config = current_purchase_arrival_config()
        return Response({'enabled': bool(config and config.enabled)})

    @extend_schema(request=ReceiverConfigInput, responses=ReceiverConfigOutput)
    @sensitive_variables('serializer')
    def put(self, request):
        serializer = ReceiverConfigInput(data=request.data)
        if not serializer.is_valid():
            raise InboundError(400, 'invalid_config', '请求字段未通过校验。', fields=serializer.errors)
        config = update_purchase_arrival_config(**serializer.validated_data)
        return Response({'enabled': config.enabled})


class StandardInboundTokenView(CredentialsView):
    authentication_classes = []
    permission_classes = [AllowAny]
    http_method_names = ['post']

    @extend_schema(request=ExchangeInput, responses=ExchangeOutput)
    @sensitive_variables('serializer')
    def post(self, request):
        config = reserve_exchange_attempt()
        if config is None:
            return Response({'code': 'rate_limited', 'detail': '尝试过多，请稍后重试。'}, status=429,
                            headers={'Retry-After': str(EXCHANGE_WINDOW)})
        serializer = ExchangeInput(data=request.data)
        if not serializer.is_valid():
            raise InboundError(400, 'invalid_payload', '请求字段未通过校验。', fields=serializer.errors)
        return Response({'access_token': exchange_credential(config, **serializer.validated_data),
                         'token_type': 'Bearer', 'expires_in': TOKEN_TTL})
