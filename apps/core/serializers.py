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


class RoleSerializer(serializers.ModelSerializer):
    menu_codes = serializers.SerializerMethodField()

    class Meta:
        model = Role
        fields = ["id", "name", "code", "remark", "is_active", "menu_codes"]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_menu_codes(self, obj):
        return obj.menu_codes()


class UserSerializer(serializers.ModelSerializer):
    dept_name = serializers.CharField(source="dept.name", default="", read_only=True)
    role_names = serializers.SerializerMethodField()
    menu_codes = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "username", "name", "phone", "email",
            "dept", "dept_name", "role_names", "menu_codes", "is_active",
        ]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_role_names(self, obj):
        return [r.name for r in obj.roles.all()]

    @extend_schema_field(serializers.ListField(child=serializers.CharField()))
    def get_menu_codes(self, obj):
        return sorted(obj.all_menu_codes())