"""人员档案和供应商目录；授权只读现有角色‐菜单关系。"""
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission
from rest_framework.response import Response

from apps.business_codes.serializers import BusinessCodeSerializerMixin
from apps.core.models import Dept

from .models import Personnel, Supplier


class HasDirectoryMenu(BasePermission):
    message = "没有该基础数据菜单的访问权限。"

    def has_permission(self, request, view):
        user = request.user
        if not user.is_authenticated or not user.is_active:
            return False
        return user.is_superuser or user.effective_roles().filter(
            menus__code=view.menu_code, menus__menu_type="MENU",
        ).exists()


DIRECTORY_FIELDS = (
    "id", "code", "name", "is_active", "remark", "created_at", "updated_at",
    "created_by", "created_by_name", "updated_by", "updated_by_name",
)


class DirectorySerializer(BusinessCodeSerializerMixin, serializers.ModelSerializer):
    created_by_name = serializers.SerializerMethodField()
    updated_by_name = serializers.SerializerMethodField()

    def get_created_by_name(self, entry) -> str | None:
        return str(entry.created_by) if entry.created_by_id is not None else None

    def get_updated_by_name(self, entry) -> str | None:
        return str(entry.updated_by) if entry.updated_by_id is not None else None


class PersonnelSerializer(DirectorySerializer):
    dept_name = serializers.CharField(source="dept.name", read_only=True, allow_null=True)

    def validate_dept(self, dept):
        if dept is not None and not dept.is_active and dept.pk != getattr(self.instance, "dept_id", None):
            raise serializers.ValidationError("请选择已启用的部门。")
        return dept

    class Meta:
        model = Personnel
        fields = DIRECTORY_FIELDS + ("dept", "dept_name", "position", "phone", "email")
        read_only_fields = ("created_by", "updated_by")


class SupplierSerializer(DirectorySerializer):
    def validate(self, attrs):
        attrs = super().validate(attrs)
        if "mes_source_id" in self.initial_data:
            raise serializers.ValidationError({"mes_source_id": "MES 来源标识为只读字段。"})
        if self.instance is not None and self.instance.mes_source_id:
            if "code" in attrs and attrs["code"] != self.instance.code:
                raise serializers.ValidationError({"code": "MES 来源供应商的编码不能修改。"})
        return attrs

    class Meta:
        model = Supplier
        fields = DIRECTORY_FIELDS + (
            "contact_name", "phone", "email", "address", "supplier_type", "tax_rate",
            "payment_terms", "settlement_method", "bank_name", "order_acceptance_method",
            "quotation_enabled", "mes_source_id",
        )
        read_only_fields = ("created_by", "updated_by", "mes_source_id")


class DirectoryViewSet(viewsets.ModelViewSet):
    # 档案停用后仍保留编码，避免未来到货或检验记录失去归属。
    http_method_names = ["get", "post", "put", "patch", "head", "options"]
    permission_classes = [HasDirectoryMenu]
    filterset_fields = ["is_active"]
    ordering_fields = ["id", "name", "code", "created_at", "updated_at"]
    search_fields = ["code", "name", "remark"]

    @staticmethod
    def wrap(response, message=""):
        response.data = {"code": 0, "msg": message, "data": response.data}
        return response

    def retrieve(self, request, *args, **kwargs):
        return self.wrap(super().retrieve(request, *args, **kwargs))

    def create(self, request, *args, **kwargs):
        return self.wrap(super().create(request, *args, **kwargs))

    def update(self, request, *args, **kwargs):
        return self.wrap(super().update(request, *args, **kwargs), "已保存")

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user, updated_by=self.request.user)

    def perform_update(self, serializer):
        serializer.save(updated_by=self.request.user)


class PersonnelViewSet(DirectoryViewSet):
    menu_code = "md:personnel:list"
    serializer_class = PersonnelSerializer
    queryset = Personnel.objects.select_related("dept", "created_by", "updated_by")
    filterset_fields = DirectoryViewSet.filterset_fields + ["dept"]
    search_fields = DirectoryViewSet.search_fields + ["dept__name", "position", "phone", "email"]

    @action(detail=False, methods=["get"])
    def departments(self, request):
        records = list(Dept.objects.filter(is_active=True).values("id", "name", "parent", "code"))
        ids = {record["id"] for record in records}
        for record in records:
            if record["parent"] not in ids:
                record["parent"] = None
        return Response({"code": 0, "msg": "", "data": records})


class SupplierViewSet(DirectoryViewSet):
    menu_code = "md:supplier:list"
    serializer_class = SupplierSerializer
    queryset = Supplier.objects.select_related("created_by", "updated_by")
    filterset_fields = DirectoryViewSet.filterset_fields + ["supplier_type"]
    search_fields = DirectoryViewSet.search_fields + ["address", "supplier_type", "contact_name", "phone", "email"]
