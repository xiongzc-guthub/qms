"""基础接口：登录、当前用户、菜单树、角色与菜单管理。"""
import django
from django.conf import settings
from django.db import transaction
from django.db.models import Count, Q
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, BasePermission, IsAuthenticated, SAFE_METHODS
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import AuthenticationFailed
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from .authentication import CREDENTIAL_CLAIM
from .models import Menu, Role, User
from .serializers import (
    BusinessMenuCatalog,
    MenuSerializer,
    RoleSerializer,
    RoleUserSerializer,
    UserSerializer,
    is_system_role,
)


class QmsTokenObtainPairSerializer(TokenObtainPairSerializer):
    """登录成功时一并返回用户信息与菜单，前端一次请求即可渲染框架。"""

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["username"] = user.username
        token["name"] = user.name
        token[CREDENTIAL_CLAIM] = user.credential_version
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        user = self.user
        if not user.account_is_available():
            raise AuthenticationFailed("账号或关联人员已停用。", code="user_inactive")
        data["user"] = UserSerializer(user).data
        data["menus"] = [] if user.must_change_password else user.menu_tree()
        return data


class LoginView(TokenObtainPairView):
    """POST /api/v1/auth/login  {username, password}"""

    serializer_class = QmsTokenObtainPairSerializer
    permission_classes = [AllowAny]


class MeResponseSerializer(serializers.Serializer):
    """仅用于接口文档的结构说明。"""

    code = serializers.IntegerField()
    msg = serializers.CharField()
    data = serializers.DictField()


class VersionSerializer(serializers.Serializer):
    """系统版本信息，供顶栏「版本号」显示。"""

    version = serializers.CharField()
    environment = serializers.CharField()
    django = serializers.CharField()
    frontend = serializers.CharField()


def version_info():
    return {
        "version": settings.QMS_APP_VERSION,
        "environment": "开发" if settings.DEBUG else "生产",
        "django": django.get_version(),
        "frontend": settings.QMS_FRONTEND_VERSION,
    }


class MeView(GenericAPIView):
    """GET /api/v1/auth/me  刷新页面时恢复用户信息与菜单。"""

    permission_classes = [IsAuthenticated]
    serializer_class = UserSerializer

    @extend_schema(responses=MeResponseSerializer)
    def get(self, request):
        return Response({
            "code": 0,
            "msg": "",
            "data": {
                "user": UserSerializer(request.user).data,
                "menus": [] if request.user.must_change_password else request.user.menu_tree(),
            },
        })


class VersionView(APIView):
    """GET /api/v1/auth/version  顶栏「版本号」显示用，登录后可见。"""

    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: VersionSerializer})
    def get(self, request):
        return Response({"code": 0, "msg": "", "data": version_info()})


class LogoutView(APIView):
    """POST /api/v1/auth/logout  无状态 JWT，后端只做占位，前端清本地令牌。"""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=MeResponseSerializer)
    def post(self, request):
        return Response({"code": 0, "msg": "已退出"})


class SecurityAdminPermission(BasePermission):
    """系统权限管理仅开放给 Django 超级用户，与菜单授权无关。"""

    def has_permission(self, request, view):
        return bool(request.user.is_active and request.user.is_superuser)


class RoleViewSet(viewsets.ModelViewSet):
    """维护角色、可分配的业务菜单以及现有登录账号绑定。"""

    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    permission_classes = [IsAuthenticated, SecurityAdminPermission]
    filterset_fields = ["is_active"]
    search_fields = ["name", "code"]
    ordering_fields = ["id", "code", "name", "is_active", "created_at"]

    def get_queryset(self):
        queryset = super().get_queryset().prefetch_related("menus")
        if self.request.method not in SAFE_METHODS and self.action not in ("create",):
            return queryset.select_for_update()
        return queryset.annotate(user_count=Count("users")).order_by("id")

    def filter_queryset(self, queryset):
        # 角色列表过滤不能影响详情查找；users action 的 search 是人员筛选。
        return super().filter_queryset(queryset) if self.action == "list" else queryset

    @transaction.atomic
    def create(self, request, *args, **kwargs):
        return super().create(request, *args, **kwargs)

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        return super().update(request, *args, **kwargs)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        obj = self.get_object()
        if is_system_role(obj) or obj.users.exists():
            message = "系统管理员角色不能删除。" if is_system_role(obj) else "该角色已绑定账号，不能删除，请先解除绑定或停用。"
            return Response({"code": 409, "msg": message}, status=status.HTTP_409_CONFLICT)
        self.perform_destroy(obj)
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"], url_path="menu-tree")
    def menu_tree(self, request):
        return Response({"code": 0, "msg": "", "data": BusinessMenuCatalog().tree()})

    @staticmethod
    def protected_users(actor):
        return Q(is_superuser=True) | Q(pk=actor.pk) | Q(is_active=False)

    def user_binding_response(self, request, role):
        protected = self.protected_users(request.user)
        # 内置角色完全只读：所有既有绑定都标锁定，不提供可选账号。
        candidates = User.objects.none() if is_system_role(role) else User.objects.exclude(protected)
        if search := request.query_params.get("search", "").strip():
            candidates = candidates.filter(Q(name__icontains=search) | Q(username__icontains=search))
        page = self.paginate_queryset(candidates.order_by("id"))
        response = self.get_paginated_response(RoleUserSerializer(page, many=True).data)
        current_ids = list(role.users.order_by("id").values_list("id", flat=True))
        response.data["data"].update({
            "user_ids": current_ids,
            "locked_user_ids": current_ids if is_system_role(role) else list(
                role.users.filter(protected).order_by("id").values_list("id", flat=True),
            ),
        })
        return response

    @action(detail=True, methods=["get"], url_path="users")
    def users(self, request, pk=None):
        return self.user_binding_response(request, self.get_object())


class MenuViewSet(viewsets.ModelViewSet):
    """菜单定义管理；用于维护目录定义，不等同角色授权。"""

    queryset = Menu.objects.all()
    serializer_class = MenuSerializer
    permission_classes = [IsAuthenticated, SecurityAdminPermission]

    @staticmethod
    def has_granted_subtree(menu, catalog):
        subtree = {menu.pk}
        while True:
            next_ids = {row.pk for row in catalog.nodes.values() if row.parent_id in subtree} - subtree
            if not next_ids:
                break
            subtree.update(next_ids)
        return Menu.objects.filter(pk__in=subtree, roles__isnull=False).exists()

    @transaction.atomic
    def update(self, request, *args, **kwargs):
        self.catalog = BusinessMenuCatalog(lock=True)
        return super().update(request, *args, **kwargs)

    def perform_update(self, serializer):
        menu = serializer.instance
        attrs = serializer.validated_data
        guard_fields = ("code", "path", "parent", "menu_type", "is_visible")
        changed = [field for field in guard_fields if field in attrs and attrs[field] != getattr(menu, field)]
        if changed and self.has_granted_subtree(menu, self.catalog):
            raise serializers.ValidationError({field: ["菜单或下级已绑定角色，请先解除授权。"] for field in changed})
        super().perform_update(serializer)

    @transaction.atomic
    def destroy(self, request, *args, **kwargs):
        catalog = BusinessMenuCatalog(lock=True)
        menu = self.get_object()
        if self.has_granted_subtree(menu, catalog):
            return Response({"code": 409, "msg": "菜单或下级已绑定角色，不能删除。"}, status=status.HTTP_409_CONFLICT)
        self.perform_destroy(menu)
        return Response(status=status.HTTP_204_NO_CONTENT)