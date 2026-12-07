"""超级管理员维护登录账号；人员档案本身不授予权限。"""
from collections.abc import Mapping

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.shortcuts import get_object_or_404
from django_filters import rest_framework as filters
from rest_framework import mixins, serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.masterdata.models import Personnel

from .authentication import check_account_token
from .models import Dept, Role, User, UserRoleDisabled
from .serializers import BusinessMenuCatalog, DeptSerializer, is_system_role
from .views import SecurityAdminPermission

DEMO_INITIAL_PASSWORD = "qms123456"


class InitialPasswordUnavailable(APIException):
    status_code = 503
    default_detail = "未配置安全的账号临时密码，请联系部署管理员。"


def initial_password():
    value = settings.QMS_ACCOUNT_INITIAL_PASSWORD or DEMO_INITIAL_PASSWORD
    production = getattr(settings, "QMS_PRODUCTION", False) or getattr(settings, "SETTINGS_MODULE", "") == "config.settings.prod"
    if (production and (value == DEMO_INITIAL_PASSWORD or len(value) < 12)) or not (8 <= len(value) <= 128) or not value.strip():
        raise InitialPasswordUnavailable()
    return value


def department_ids(root):
    # 用 visited 防御异常部门环；查询同时包括部门本身和所有下级。
    children = {}
    for pk, parent in Dept.objects.values_list("id", "parent_id"):
        children.setdefault(parent, []).append(pk)
    pending, seen = [root], set()
    while pending:
        current = pending.pop()
        if current not in seen:
            seen.add(current)
            pending.extend(children.get(current, ()))
    return seen


class StrictInput:
    def to_internal_value(self, data):
        if isinstance(data, Mapping) and set(data) - set(self.fields):
            raise serializers.ValidationError({"non_field_errors": ["包含不可写字段。"]})
        return super().to_internal_value(data)


class PersonnelOptionSerializer(serializers.ModelSerializer):
    dept_name = serializers.CharField(source="dept.name", default="", read_only=True)

    class Meta:
        model = Personnel
        fields = ["id", "code", "name", "dept", "dept_name"]


class RoleOptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Role
        fields = ["id", "name", "code", "is_active"]


def role_binding(user, role, enabled):
    return {
        **RoleOptionSerializer(role).data,
        "enabled": enabled,
        "effective": enabled and role.is_active and (user.is_superuser or not is_system_role(role)) and user.account_is_available(),
    }


class ManagedUserSerializer(serializers.ModelSerializer):
    name = serializers.SerializerMethodField()
    dept = serializers.SerializerMethodField()
    dept_name = serializers.SerializerMethodField()
    personnel_code = serializers.CharField(source="personnel.code", default="", read_only=True)
    is_protected = serializers.SerializerMethodField()
    roles = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ["id", "username", "name", "personnel", "personnel_code", "dept", "dept_name", "is_active",
                  "is_superuser", "must_change_password", "is_protected", "roles"]

    def get_name(self, obj) -> str:
        return obj.personnel.name if obj.personnel_id else obj.name

    def current_dept(self, obj):
        return obj.personnel.dept if obj.personnel_id else obj.dept

    def get_dept(self, obj) -> int | None:
        dept = self.current_dept(obj)
        return dept.pk if dept else None

    def get_dept_name(self, obj) -> str:
        dept = self.current_dept(obj)
        return dept.name if dept else ""

    def get_is_protected(self, obj) -> bool:
        return obj.is_superuser or obj.pk == self.context["request"].user.pk

    def get_roles(self, obj):
        paused = {entry.role_id for entry in obj.disabled_role_links.all()}
        return [role_binding(obj, role, role.pk not in paused) for role in obj.roles.all()]


class CreateUserSerializer(StrictInput, serializers.ModelSerializer):
    personnel = serializers.PrimaryKeyRelatedField(queryset=Personnel.objects.filter(is_active=True))

    class Meta:
        model = User
        fields = ["username", "personnel"]


class UpdateUserSerializer(StrictInput, serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["username", "is_active"]


class AddRoleSerializer(StrictInput, serializers.Serializer):
    role = serializers.IntegerField(min_value=1, max_value=2**63 - 1)


class ToggleRoleSerializer(StrictInput, serializers.Serializer):
    enabled = serializers.BooleanField()


class DepartmentFilter(filters.FilterSet):
    dept = filters.ModelChoiceFilter(queryset=Dept.objects.all(), method="filter_dept")


class ManagedUserFilter(DepartmentFilter):
    def filter_dept(self, queryset, name, value):
        ids = department_ids(value.pk)
        return queryset.filter(Q(personnel__dept_id__in=ids) | Q(personnel__isnull=True, dept_id__in=ids))

    class Meta:
        model = User
        fields = ["dept", "is_active"]


class PersonnelOptionFilter(DepartmentFilter):
    def filter_dept(self, queryset, name, value):
        return queryset.filter(dept_id__in=department_ids(value.pk))

    class Meta:
        model = Personnel
        fields = ["dept"]


class UserManagementViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, SecurityAdminPermission]
    serializer_class = ManagedUserSerializer
    filterset_class = ManagedUserFilter
    search_fields = ["username", "name", "personnel__name", "personnel__code"]
    queryset = User.objects.select_related("dept", "personnel__dept").prefetch_related("roles", "disabled_role_links")

    def filter_queryset(self, queryset):
        return super().filter_queryset(queryset) if self.action == "list" else queryset

    def locked_user(self, pk):
        obj = get_object_or_404(User.objects.select_for_update(), pk=pk)
        if obj.is_superuser or obj.pk == self.request.user.pk:
            raise PermissionDenied("不能在此修改当前账号或超级管理员账号。")
        return obj

    def create(self, request):
        data = CreateUserSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                person = get_object_or_404(Personnel.objects.select_for_update(), pk=data.validated_data["personnel"].pk)
                if not person.is_active or User.objects.filter(personnel=person).exists():
                    raise serializers.ValidationError({"personnel": ["人员已停用或已绑定登录账号。"]})
                obj = User.objects.create_user(
                    username=data.validated_data["username"], password=initial_password(), personnel=person,
                    name=person.name[:64], dept_id=person.dept_id, must_change_password=True,
                )
        except IntegrityError as exc:
            raise serializers.ValidationError({"non_field_errors": ["人员或登录账号已被绑定。"]}) from exc
        return Response(self.get_serializer(obj).data, status=status.HTTP_201_CREATED)

    def partial_update(self, request, pk=None):
        try:
            with transaction.atomic():
                obj = self.locked_user(pk)
                data = UpdateUserSerializer(obj, data=request.data, partial=True)
                data.is_valid(raise_exception=True)
                if data.validated_data.get("is_active") and obj.personnel_id and not obj.personnel.is_active:
                    raise serializers.ValidationError({"is_active": ["关联人员已停用，不能启用账号。"]})
                if obj.is_active and data.validated_data.get("is_active") is False:
                    obj.credential_version += 1
                data.save()
        except IntegrityError as exc:
            raise serializers.ValidationError({"username": ["登录账号已存在。"]}) from exc
        return Response(self.get_serializer(obj).data)

    @action(detail=False, methods=["get"], url_path="departments")
    def departments(self, request):
        return Response(DeptSerializer(Dept.objects.all(), many=True).data)

    @action(detail=False, methods=["get"], url_path="personnel-options")
    def personnel_options(self, request):
        candidates = Personnel.objects.filter(is_active=True, login_account__isnull=True).select_related("dept").order_by("id")
        dept_filter = PersonnelOptionFilter(request.query_params, queryset=candidates)
        if not dept_filter.is_valid():
            raise serializers.ValidationError(dept_filter.errors)
        candidates = dept_filter.qs
        if term := request.query_params.get("search", "").strip():
            candidates = candidates.filter(Q(code__icontains=term) | Q(name__icontains=term))
        return self.get_paginated_response(PersonnelOptionSerializer(self.paginate_queryset(candidates), many=True).data)

    @staticmethod
    def assignable_roles(catalog):
        return Role.objects.filter(is_active=True).exclude(code__iexact="admin").exclude(
            pk__in=Role.menus.through.objects.exclude(menu_id__in=catalog.paths).values("role_id"),
        )

    @action(detail=True, methods=["get"], url_path="role-options")
    def role_options(self, request, pk=None):
        obj = self.get_object()
        roles = self.assignable_roles(BusinessMenuCatalog()).exclude(users=obj)
        if obj.is_superuser or obj.pk == request.user.pk or not obj.account_is_available():
            roles = roles.none()
        return Response(RoleOptionSerializer(roles, many=True).data)

    @action(detail=True, methods=["post"], url_path="roles")
    @transaction.atomic
    def add_role(self, request, pk=None):
        obj = self.locked_user(pk)
        data = AddRoleSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        role = get_object_or_404(Role.objects.select_for_update(), pk=data.validated_data["role"])
        catalog = BusinessMenuCatalog(lock=True)
        self.check_assignment(obj, role, catalog)
        if obj.roles.filter(pk=role.pk).exists():
            raise serializers.ValidationError({"role": ["该用户已关联此角色，请直接启停已有关系。"]})
        obj.roles.add(role)
        UserRoleDisabled.objects.filter(user=obj, role=role).delete()
        return Response(role_binding(obj, role, True), status=status.HTTP_201_CREATED)

    @staticmethod
    def check_assignment(obj, role, catalog):
        person_is_active = obj.personnel_id is None or Personnel.objects.select_for_update().get(pk=obj.personnel_id).is_active
        if not obj.is_active or not person_is_active or not role.is_active or is_system_role(role):
            raise serializers.ValidationError({"role": ["只能向启用账号和人员分配启用的非管理员角色。"]})
        if role.menus.exclude(pk__in=catalog.paths).exists():
            raise serializers.ValidationError({"role": ["角色含系统或不可分配的菜单权限。"]})

    @action(detail=True, methods=["patch"], url_path=r"roles/(?P<role_id>\d+)")
    @transaction.atomic
    def toggle_role(self, request, pk=None, role_id=None):
        obj = self.locked_user(pk)
        data = ToggleRoleSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        role = get_object_or_404(Role.objects.select_for_update(), pk=role_id, users=obj)
        enabled = data.validated_data["enabled"]
        if enabled:
            self.check_assignment(obj, role, BusinessMenuCatalog(lock=True))
            UserRoleDisabled.objects.filter(user=obj, role=role).delete()
        else:
            UserRoleDisabled.objects.get_or_create(user=obj, role=role)
        return Response(role_binding(obj, role, enabled))

    @action(detail=True, methods=["get"], url_path=r"roles/(?P<role_id>\d+)/permission-tree")
    def permission_tree(self, request, pk=None, role_id=None):
        obj = self.get_object()
        catalog = BusinessMenuCatalog()
        role = get_object_or_404(Role.objects.filter(Q(users=obj) | Q(pk__in=self.assignable_roles(catalog).values("pk"))).distinct(), pk=role_id)
        return Response({"code": 0, "data": catalog.tree(role.menus.values_list("pk", flat=True))})

    @action(detail=True, methods=["post"], url_path="reset-password")
    @transaction.atomic
    def reset_password(self, request, pk=None):
        obj = self.locked_user(pk)
        if not obj.account_is_available():
            raise serializers.ValidationError({"is_active": ["不能重置停用账号或关联人员的密码。"]})
        obj.set_password(initial_password())
        obj.must_change_password = True
        obj.credential_version += 1
        obj.save(update_fields=["password", "must_change_password", "credential_version"])
        return Response({"code": 0, "data": {"must_change_password": True}})


class ChangePasswordSerializer(StrictInput, serializers.Serializer):
    old_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False, max_length=128)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    @transaction.atomic
    def post(self, request):
        data = ChangePasswordSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        old, new = (data.validated_data[key] for key in ("old_password", "new_password"))
        user = User.objects.select_for_update().get(pk=request.user.pk)
        if request.auth is not None:
            check_account_token(user, request.auth)
        if not user.check_password(old):
            raise serializers.ValidationError({"old_password": ["当前密码不正确。"]})
        if new in {old, DEMO_INITIAL_PASSWORD, settings.QMS_ACCOUNT_INITIAL_PASSWORD}:
            raise serializers.ValidationError({"new_password": ["新密码不能与现有密码或临时密码相同。"]})
        try:
            validate_password(new, user)
        except DjangoValidationError as exc:
            raise serializers.ValidationError({"new_password": exc.messages}) from exc
        user.set_password(new)
        user.must_change_password = False
        user.credential_version += 1
        user.save(update_fields=["password", "must_change_password", "credential_version"])
        return Response({"code": 0, "data": {}})
