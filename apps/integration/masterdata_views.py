"""Standard inbound master data and system-only controls."""
import logging

from django.db import DatabaseError, transaction
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.utils import extend_schema
from rest_framework.exceptions import MethodNotAllowed, ParseError, UnsupportedMediaType
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .inbound_credential_views import CredentialsView, IntegrationSuperuser, ReceiverConfigInput
from .inbound_credentials import StandardInboundAuthentication
from .inbound_errors import InboundError
from .masterdata_manifest import error_body, invalid_payload, manifest, openapi_examples, success_body
from .masterdata_serializers import INPUTS, MasterDataErrorOutput, MasterDataOutput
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
                serializer = INPUTS[self.interface](data=request.data)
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
