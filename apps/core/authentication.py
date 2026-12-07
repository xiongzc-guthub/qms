"""校验账号可用性与凭证版本，限制临时密码账号的 API 范围。"""
from django.contrib.auth import get_user_model
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import AuthenticationFailed, InvalidToken, TokenError
from rest_framework_simplejwt.serializers import TokenRefreshSerializer
from rest_framework_simplejwt.settings import api_settings

CREDENTIAL_CLAIM = "qms_credential_version"
PASSWORD_CHANGE_ROUTES = frozenset({"me", "logout", "change-password"})


def check_account_token(user, token):
    if not user.account_is_available():
        raise AuthenticationFailed("账号或关联人员已停用。", code="user_inactive")
    # 旧版未重置的账号可继续使用没有版本声明的 JWT；发生任何凭证变更即不能再使用。
    if token.get(CREDENTIAL_CLAIM, 0) != user.credential_version:
        raise AuthenticationFailed("登录凭证已失效，请重新登录。", code="credentials_revoked")


class QmsJWTAuthentication(JWTAuthentication):
    def get_user(self, validated_token):
        user = super().get_user(validated_token)
        check_account_token(user, validated_token)
        return user

    def authenticate(self, request):
        result = super().authenticate(request)
        if result is not None and result[0].must_change_password:
            match = request.resolver_match
            if not match or match.url_name not in PASSWORD_CHANGE_ROUTES:
                raise PermissionDenied({"detail": "请先修改临时密码。", "code": "password_change_required"})
        return result


class QmsTokenRefreshSerializer(TokenRefreshSerializer):
    def validate(self, attrs):
        user_model = get_user_model()
        try:
            token = self.token_class(attrs["refresh"])
            credential = {api_settings.USER_ID_FIELD: token[api_settings.USER_ID_CLAIM]}
            user = user_model.objects.get(**credential)
        except (TokenError, KeyError, ValueError) as exc:
            raise InvalidToken("无效或过期的登录凭证。") from exc
        except user_model.DoesNotExist as exc:
            raise AuthenticationFailed("账号不存在。", code="user_not_found") from exc
        check_account_token(user, token)
        return super().validate(attrs)
