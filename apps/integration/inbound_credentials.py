"""标准入站共享凭证：与用户登录体系隔离，不保存明文密码或令牌。"""
from datetime import timedelta
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password, make_password
from django.core import signing
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.debug import sensitive_variables
from drf_spectacular.extensions import OpenApiAuthenticationExtension
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import APIException

from .inbound_errors import InboundError
from .models import StandardInboundAuthConfig

TOKEN_TTL = 90 * 24 * 60 * 60
TOKEN_AUDIENCE = 'qms:integration:standard-inbound'
TOKEN_SALT = 'qms.integration.standard-inbound.v1'
BEARER_CHALLENGE = 'Bearer realm="qms-standard-inbound"'
EXCHANGE_LIMIT = 20
EXCHANGE_WINDOW = 60
# 审计身份可能尚未建档，其保留名称也不可作为外部接口账号。
RESERVED_ACCOUNTS = frozenset({'qms-mes-purchase-arrival'})


class StandardInboundPrincipal:
    """非系统用户，仅表明通过标准入站认证，不作任何业务审计外键。"""

    is_authenticated = True
    is_anonymous = False
    is_staff = False
    is_superuser = False


class StandardInboundAuthentication(BaseAuthentication):
    """标准入站视图专用；业务接口独立校验接收开关和审计身份。"""

    def authenticate_header(self, request):
        return BEARER_CHALLENGE

    def authenticate(self, request):
        try:
            authenticate_credential(current_config(), get_authorization_header(request))
        except InboundError as error:
            # 兼容 DRF 默认异常处理，无需业务视图处理认证异常。
            exception = APIException({'code': error.code, 'detail': error.detail})
            exception.status_code = error.status
            if error.status == 401:
                exception.auth_header = self.authenticate_header(request)
            raise exception from None
        # 不把 Bearer 原文挂载到 request.auth 上。
        return StandardInboundPrincipal(), None


class StandardInboundAuthenticationScheme(OpenApiAuthenticationExtension):
    target_class = StandardInboundAuthentication
    name = 'standardInboundBearer'

    def get_security_definition(self, auto_schema):
        return {'type': 'http', 'scheme': 'bearer', 'description': '由标准入站认证入口签发，不是系统登录令牌。'}


def current_config():
    return StandardInboundAuthConfig.objects.filter(pk=StandardInboundAuthConfig.SINGLETON_ID).first()


def service_unavailable():
    return InboundError(503, 'service_unavailable', '标准入站认证服务尚不可用。')


def invalid_credential():
    return InboundError(401, 'invalid_service_credential', '缺少或存在无效的标准入站服务凭证。')


def account_conflicts(account):
    # 不借用任何现有登录名（包括已停用账号），也不使用保留的审计身份名。
    return account and (
        account.casefold() in RESERVED_ACCOUNTS
        or get_user_model().objects.filter(username__iexact=account).exists()
    )


def require_available_config(config):
    if not config or not config.enabled or not config.account or not config.password_hash:
        raise service_unavailable()
    if account_conflicts(config.account):
        raise service_unavailable()


@sensitive_variables('password')
@transaction.atomic
def update_config(*, enabled, account, password=None):
    config, _ = StandardInboundAuthConfig.objects.select_for_update().get_or_create(
        pk=StandardInboundAuthConfig.SINGLETON_ID,
    )
    if account_conflicts(account):
        raise InboundError(400, 'invalid_config', '接口账号不可与系统账号重复。',
                           fields={'account': '请使用独立的接口账号。'})
    if not account and (enabled or password is not None):
        raise InboundError(400, 'invalid_config', '请先填写独立的接口账号。',
                           fields={'account': '请输入接口账号。'})
    identity_changed = config.account != account
    if account and password is None and (identity_changed or not config.password_hash):
        raise InboundError(400, 'invalid_config', '请为接口账号设置密码。',
                           fields={'password': '需要设置接口密码。'})
    if identity_changed or password is not None or (config.enabled and not enabled):
        config.generation = uuid4()
    if password is not None:
        config.password_hash = make_password(password)
    elif not account:
        config.password_hash = ''
    config.enabled, config.account = enabled, account
    config.save(update_fields=['enabled', 'account', 'generation', 'password_hash'])
    return config


def reserve_exchange_attempt():
    """两个换令牌地址共享数据库计数，不依赖请求头或进程内缓存。"""
    with transaction.atomic():
        config = StandardInboundAuthConfig.objects.select_for_update().filter(
            pk=StandardInboundAuthConfig.SINGLETON_ID,
        ).first()
        if not config or not config.enabled:
            raise service_unavailable()
        now = timezone.now()
        if config.exchange_window is None or now >= config.exchange_window + timedelta(seconds=EXCHANGE_WINDOW):
            config.exchange_window, config.exchange_count = now, 0
        if config.exchange_count >= EXCHANGE_LIMIT:
            return None
        config.exchange_count += 1
        config.save(update_fields=['exchange_window', 'exchange_count'])
    return config


@sensitive_variables('password')
def exchange_credential(config, *, account, password):
    require_available_config(config)
    # 即便账号不匹配也执行一次哈希校验，不提供账号存在性提示。
    if not check_password(password, config.password_hash) or not constant_time_compare(account, config.account):
        raise invalid_credential()
    return signing.dumps({'aud': TOKEN_AUDIENCE, 'generation': config.generation.hex}, salt=TOKEN_SALT)


def authenticate_credential(config, header):
    if not config or not config.enabled:
        raise service_unavailable()
    parts = header.split()
    if len(parts) != 2 or parts[0].lower() != b'bearer' or len(parts[1]) > 512:
        raise invalid_credential()
    try:
        claims = signing.loads(parts[1].decode('ascii'), salt=TOKEN_SALT, max_age=TOKEN_TTL, fallback_keys=[])
    except (signing.BadSignature, ValueError):
        raise invalid_credential() from None
    if claims != {'aud': TOKEN_AUDIENCE, 'generation': config.generation.hex}:
        raise invalid_credential()
    require_available_config(config)
