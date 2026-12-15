"""Standard inbound master data and system-only controls."""
import logging
import re

from django.db import DatabaseError, transaction
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import MethodNotAllowed, ParseError, UnsupportedMediaType
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .inbound_credential_views import CredentialsView, IntegrationSuperuser, ReceiverConfigInput
from .inbound_credentials import StandardInboundAuthentication
from .inbound_field_config import InboundFieldConfig, configured_fields, save_fields
from .inbound_errors import InboundError
from .masterdata_manifest import error_body, invalid_payload, manifest, openapi_examples, success_body
from .masterdata_serializers import INPUTS, MasterDataErrorOutput, MasterDataOutput, configured_input
from .masterdata_service import accept, locked_receiver, record_failure, unavailable
from .models import MasterDataInboundConfig, MasterDataInterface
from .outbound_views import HasIntegrationMenu

logger = logging.getLogger(__name__)


class MasterDataReceiveView(CredentialsView):
    authentication_classes = [StandardInboundAuthentication]
    permission_classes = [IsAuthenticated]
    http_method_names = ['post']
    interface = None

    @sensitive_variables()
    def post(self, request):
        submitted = None
        try:
            with transaction.atomic():
                config = locked_receiver(self.interface)
                serializer = configured_input(self.interface)(data=request.data)
                if not serializer.is_valid():
                    raise invalid_payload(serializer.errors)
                submitted = dict(serializer.validated_data)
                obj, action = accept(config, serializer, submitted)
        except ParseError:
            error = InboundError(400, 'invalid_json', '请求体不是有效的 JSON。')
        except UnsupportedMediaType:
            error = InboundError(415, 'unsupported_media_type', '仅支持 application/json 请求体。')
        except InboundError as exc:
            error = exc
        else:
            return Response(success_body(obj.pk, obj.code, action), status=201 if action == 'created' else 200)
        if error.status != 503:
            record_failure(self.interface, error, submitted)
        raise error from None

    def handle_exception(self, exc):
        if isinstance(exc, MethodNotAllowed):
            exc = InboundError(405, 'method_not_allowed', '仅支持 POST 请求。')
        if isinstance(exc, DatabaseError):
            logger.error('Master data inbound storage unavailable (%s).', type(exc).__name__)
            exc = unavailable()
        if isinstance(exc, InboundError):
            return Response(error_body(exc), status=exc.status, exception=True)
        return super().handle_exception(exc)


def receiver(interface):
    # Explicit per-operation schema binding uses the same serializer and examples as the manifest.
    def post(self, request):
        return super(receiver_class, self).post(request)

    receiver_class = type(f'{interface.value.title()}InboundView', (MasterDataReceiveView,), {
        'interface': interface,
        'post': extend_schema(
            operation_id=f'standard_inbound_{interface.value}',
            request=INPUTS[interface],
            responses={200: MasterDataOutput, 201: MasterDataOutput, **{
                status: MasterDataErrorOutput for status in [400, 401, 405, 409, 415, 503]
            }},
            examples=openapi_examples(interface),
        )(post),
    })
    return receiver_class.as_view()


class MasterDataManifestView(CredentialsView):
    permission_classes = [HasIntegrationMenu]
    http_method_names = ['get']

    @extend_schema(responses=dict)
    def get(self, request):
        return Response({'code': 0, 'data': manifest()})


class MasterDataConfigListView(CredentialsView):
    permission_classes = [HasIntegrationMenu]
    http_method_names = ['get']

    @extend_schema(responses=dict)
    def get(self, request):
        states = dict(MasterDataInboundConfig.objects.values_list('interface', 'enabled'))
        return Response({'code': 0, 'data': {
            **{key.value: {'enabled': states.get(key.value, False)} for key in MasterDataInterface},
            'can_manage': request.user.is_superuser,
        }})


class MasterDataConfigView(CredentialsView):
    permission_classes = [IntegrationSuperuser]
    http_method_names = ['patch']

    @extend_schema(request=ReceiverConfigInput, responses=dict)
    @transaction.atomic
    def patch(self, request, interface):
        if interface not in MasterDataInterface.values:
            raise InboundError(404, 'invalid_interface', '找不到指定的主数据接口。')
        serializer = ReceiverConfigInput(data=request.data)
        if not serializer.is_valid():
            raise InboundError(400, 'invalid_config', '请求字段未通过校验。', fields=serializer.errors)
        enabled = serializer.validated_data['enabled']
        config, _ = MasterDataInboundConfig.objects.select_for_update().get_or_create(pk=interface)
        if config.enabled != enabled:
            config.enabled = enabled
            config.save(update_fields=['enabled'])
        return Response({'code': 0, 'data': {'enabled': config.enabled}})

FIELD_NAME_PATTERN = re.compile(r'^[A-Za-z][A-Za-z0-9_]{0,63}$')


def field_options(interface):
    """一个接口的参数字典：内部字段、中文名、是否必填、当前启用与对外名。"""
    base = INPUTS[interface]()
    settings = configured_fields(interface.value)
    rows = []
    for name, field in base.fields.items():
        setting = settings.get(name, {'enabled': True, 'external': name})
        rows.append({
            'field': name,
            'label': str(field.label or name),
            'required': bool(field.required),
            'enabled': setting['enabled'],
            'external_name': setting['external'] or name,
        })
    return rows


class InboundFieldConfigView(CredentialsView):
    """接口参数字典的读取与整份保存。"""

    permission_classes = [HasIntegrationMenu]
    http_method_names = ['get', 'put', 'delete']

    @extend_schema(responses=dict)
    def get(self, request, interface=None):
        if interface is not None and interface not in MasterDataInterface.values:
            raise InboundError(404, 'invalid_interface', '找不到指定的主数据接口。')
        keys = [interface] if interface else [key.value for key in MasterDataInterface]
        return Response({'code': 0, 'data': {'interfaces': [
            {'interface': key, 'fields': field_options(MasterDataInterface(key))} for key in keys
        ]}})

    @extend_schema(request=dict, responses=dict)
    @transaction.atomic
    def put(self, request, interface):
        if interface not in MasterDataInterface.values:
            raise InboundError(404, 'invalid_interface', '找不到指定的主数据接口。')
        if not request.user.is_superuser:
            raise InboundError(403, 'forbidden', '仅系统超级管理员可修改接口参数。')
        if not isinstance(request.data, dict) or not isinstance(request.data.get('fields'), list):
            raise InboundError(400, 'invalid_config', '请求体需包含 fields 数组。')
        base = INPUTS[MasterDataInterface(interface)]()
        required = {name for name, field in base.fields.items() if field.required}
        entries, errors = {}, {}

        def fail(name, message):
            errors.setdefault(name, []).append(message)

        for item in request.data['fields']:
            if not isinstance(item, dict):
                raise InboundError(400, 'invalid_config', 'fields 数组元素必须是对象。')
            name = item.get('field')
            if name not in base.fields:
                fail('fields', '包含未定义的参数。')
                continue
            enabled = item.get('enabled', True)
            if not isinstance(enabled, bool):
                fail(name, 'enabled 必须是布尔值。')
                continue
            external = (item.get('external_name') or '').strip() or name
            if not FIELD_NAME_PATTERN.match(external):
                fail(name, '对外参数名只能由字母、数字、下划线组成，且以字母开头。')
                continue
            if not enabled and name in required:
                fail(name, '必填参数不能关闭。')
                continue
            entries[name] = {'field': name, 'enabled': enabled,
                             'external_name': '' if external == name else external}
        # 未提交的字段保持默认（启用、同内部名），并按契约顺序归并。
        entries = {name: entries.get(name, {'field': name, 'enabled': True, 'external_name': ''})
                   for name in base.fields}
        # 对外参数名必须全局唯一：有效字段的对外名不能撞车。
        seen = {}
        for entry in entries.values():
            if not entry['enabled']:
                continue
            external = entry['external_name'] or entry['field']
            if external in seen:
                fail(entry['field'], f'对外参数名「{external}」与「{seen[external]}」重复。')
                continue
            seen[external] = entry['field']
        if errors:
            raise InboundError(400, 'invalid_config', '参数配置未通过校验。', fields=errors)
        # 只保存与默认不同的行，保持表干净。
        save_fields(interface, [entry for entry in entries.values()
                                if not entry['enabled'] or entry['external_name']])
        return Response({'code': 0, 'data': {'interface': interface,
                                             'fields': field_options(MasterDataInterface(interface))}})

    @extend_schema(responses=dict)
    @transaction.atomic
    def delete(self, request, interface):
        if interface not in MasterDataInterface.values:
            raise InboundError(404, 'invalid_interface', '找不到指定的主数据接口。')
        if not request.user.is_superuser:
            raise InboundError(403, 'forbidden', '仅系统超级管理员可修改接口参数。')
        InboundFieldConfig.objects.filter(interface=interface).delete()
        return Response({'code': 0, 'data': {'interface': interface,
                                             'fields': field_options(MasterDataInterface(interface))}})
