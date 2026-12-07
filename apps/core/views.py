"""基础接口：登录、当前用户、菜单树、角色与菜单管理。"""
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, viewsets
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.views import TokenObtainPairView

from .models import Menu, Role
from .serializers import MenuSerializer, RoleSerializer, UserSerializer


class QmsTokenObtainPairSerializer(TokenObtainPairSerializer):
    """登录成功时一并返回用户信息与菜单，前端一次请求即可渲染框架。"""

    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)
        token["username"] = user.username
        token["name"] = user.name
        return token

    def validate(self, attrs):
        data = super().validate(attrs)
        user = self.user
        data["user"] = UserSerializer(user).data
        data["menus"] = user.menu_tree()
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
                "menus": request.user.menu_tree(),
            },
        })


class LogoutView(APIView):
    """POST /api/v1/auth/logout  无状态 JWT，后端只做占位，前端清本地令牌。"""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=None, responses=MeResponseSerializer)
    def post(self, request):
        return Response({"code": 0, "msg": "已退出"})


class RoleViewSet(viewsets.ModelViewSet):
    """角色管理，供后续权限配置页使用。"""

    queryset = Role.objects.all()
    serializer_class = RoleSerializer
    permission_classes = [IsAuthenticated]


class MenuViewSet(viewsets.ModelViewSet):
    """菜单管理。"""

    queryset = Menu.objects.all()
    serializer_class = MenuSerializer
    permission_classes = [IsAuthenticated]