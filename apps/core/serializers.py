from django.db import transaction
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Dept, Menu, Role, User


class DeptSerializer(serializers.ModelSerializer):
    class Meta:
        model = Dept
        fields = ["id", "name", "code", "parent", "is_active"]


class MenuSerializer(serializers.ModelSerializer):
    class Meta:
        model = Menu
        fields = ["id", "name", "code", "path", "icon", "parent", "menu_type", "sort", "is_visible"]

    def validate(self, attrs):
        if "parent" not in attrs and "menu_type" not in attrs:
            return attrs
        instance = self.instance
        parent = attrs.get("parent", instance.parent if instance else None)
        menu_type = attrs.get("menu_type", instance.menu_type if instance else "MENU")
        if parent is not None and parent.menu_type != "MENU":
            raise serializers.ValidationError({"parent": ["上级节点必须是菜单。"]})
        if instance and instance.children.exists() and menu_type == "BUTTON":
            raise serializers.ValidationError({"menu_type": ["含有下级节点的菜单不能改为按钮。"]})
        seen = {instance.pk} if instance else set()
        while parent is not None:
            if parent.pk in seen:
                raise serializers.ValidationError({"parent": ["菜单层级不能出现循环引用。"]})
            seen.add(parent.pk)
            parent = parent.parent
        return attrs


SYSTEM_ROLE_CODE = "admin"


def is_system_role(obj):
    return obj.code.casefold() == SYSTEM_ROLE_CODE


def is_system_menu(menu):
    code = menu.code.casefold()
    path = menu.path.strip().split("?", 1)[0].split("#", 1)[0].rstrip("/").casefold()
    return code == "sys" or code.startswith(("sys.", "sys:", "sys_")) or path == "/sys" or path.startswith("/sys/")


class BusinessMenuCatalog:
    """同一目录校验授权写入、角色已选项和授权树。"""

    def __init__(self, *, lock=False):
        queryset = Menu.objects.order_by("id")
        if lock:
            queryset = queryset.select_for_update()
        self.nodes = {row.pk: row for row in sorted(queryset, key=lambda row: (row.sort, row.pk))}
        self.paths = {}
        for node in self.nodes.values():
            # 路由菜单及附着到菜单的权限按钮是功能；目录仅作为功能的祖先。
            is_function = (node.menu_type == "MENU" and bool(node.path.strip())) or (
                node.menu_type == "BUTTON" and node.parent_id is not None
            )
            ancestors = self.ancestor_path(node) if is_function else None
            if ancestors is not None:
                self.paths[node.pk] = ancestors
                for index, pk in enumerate(ancestors):
                    self.paths.setdefault(pk, ancestors[:index])

    def ancestor_path(self, node):
        seen = {node.pk}
        ancestors = []
        while True:
            if not node.is_visible or is_system_menu(node) or node.menu_type not in ("MENU", "BUTTON"):
                return None
            if node.parent_id is None:
                return tuple(reversed(ancestors))
            parent = self.nodes.get(node.parent_id)
            if parent is None or parent.pk in seen or parent.menu_type != "MENU":
                return None
            seen.add(parent.pk)
            ancestors.append(parent.pk)
            node = parent

    def expand(self, menu_ids):
        requested = set(menu_ids)
        if not requested.issubset(self.paths):
            raise serializers.ValidationError({"menu_ids": ["只能授权可见的业务功能及其上级菜单。"]})
        return requested.union(*(self.paths[pk] for pk in requested))

    def tree(self, menu_ids=None):
        ids = self.paths if menu_ids is None else self.expand(set(menu_ids).intersection(self.paths))
        data = MenuSerializer([node for pk, node in self.nodes.items() if pk in ids], many=True).data
        by_id = {node["id"]: {**node, "children": []} for node in data}
        roots = []
        for node in by_id.values():
            if node["parent"] is None:
                roots.append(node)
            else:
                by_id[node["parent"]]["children"].append(node)
        return roots


class RoleSerializer(serializers.ModelSerializer):
    menu_codes = serializers.SerializerMethodField()
    menu_ids = serializers.ListField(child=serializers.IntegerField(min_value=1, max_value=2**63 - 1), required=False)
    user_count = serializers.IntegerField(read_only=True)
    is_system = serializers.SerializerMethodField()
    is_current_user_role = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = [
            "id", "name", "code", "remark", "is_active", "menu_codes", "menu_ids", "user_count", "is_system",
            "is_current_user_role",
        ]

    def catalog(self):
        if "business_menu_catalog" not in self.context:
            request = self.context.get("request")
            self.context["business_menu_catalog"] = BusinessMenuCatalog(lock=bool(request and request.method in {"POST", "PUT", "PATCH"}))
        return self.context["business_menu_catalog"]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_menu_codes(self, obj):
        return [menu.code for menu in obj.menus.all()]

    def get_is_system(self, obj) -> bool:
        return is_system_role(obj)

    def get_is_current_user_role(self, obj) -> bool:
        if "actor_role_ids" not in self.context:
            request = self.context.get("request")
            user = request.user if request else None
            self.context["actor_role_ids"] = set(user.roles.values_list("id", flat=True)) if user and user.pk else set()
        return obj.pk in self.context["actor_role_ids"]

    def to_representation(self, instance):
        result = super().to_representation(instance)
        result["menu_ids"] = sorted(menu.pk for menu in instance.menus.all() if menu.pk in self.catalog().paths)
        if "user_count" not in result:
            result["user_count"] = instance.users.count()
        return result

    def validate(self, attrs):
        role = self.instance
        if "code" in attrs and attrs["code"].casefold() == SYSTEM_ROLE_CODE and (not role or role.code != attrs["code"]):
            raise serializers.ValidationError({"code": ["系统管理员编码不可用于其他角色。"]})
        if "menu_ids" in attrs:
            attrs["menu_ids"] = self.catalog().expand(attrs["menu_ids"])
        if role and (is_system_role(role) or self.get_is_current_user_role(role)):
            message = "不能修改系统管理员或当前账号所绑定角色的权限、状态及编码。"
            errors = {
                field: [message] for field in ("code", "is_active")
                if field in attrs and attrs[field] != getattr(role, field)
            }
            if "menu_ids" in attrs:
                current = {menu.pk for menu in role.menus.all() if menu.pk in self.catalog().paths}
                if attrs["menu_ids"] != self.catalog().expand(current):
                    errors["menu_ids"] = [message]
                else:
                    # 允许客户端原样提交，但绝不对当前账号或内置角色重写权限。
                    attrs.pop("menu_ids")
            if errors:
                raise serializers.ValidationError(errors)
        return attrs

    @transaction.atomic
    def create(self, validated_data):
        menu_ids = validated_data.pop("menu_ids", None)
        role = super().create(validated_data)
        if menu_ids is not None:
            role.menus.set(menu_ids)
        return role

    @transaction.atomic
    def update(self, instance, validated_data):
        menu_ids = validated_data.pop("menu_ids", None)
        if menu_ids is not None:
            # 与旧定义兼容：当前业务授权范围之外的旧绑定不在此页面维护。
            legacy = {menu.pk for menu in instance.menus.all() if menu.pk not in self.catalog().paths}
            instance.menus.set(menu_ids | legacy)
        return super().update(instance, validated_data)


class RoleUserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["id", "username", "name"]


class UserSerializer(serializers.ModelSerializer):
    dept_name = serializers.CharField(source="dept.name", default="", read_only=True)
    role_names = serializers.SerializerMethodField()
    menu_codes = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "username", "name", "phone", "email",
            "dept", "dept_name", "role_names", "menu_codes", "is_active", "must_change_password",
        ]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_role_names(self, obj):
        return list(obj.effective_roles().values_list("name", flat=True))

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_menu_codes(self, obj):
        return sorted(obj.all_menu_codes())