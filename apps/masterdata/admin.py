from django.contrib import admin

from .models import Material, MaterialCategory


@admin.register(MaterialCategory)
class MaterialCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "path_name", "level", "parent", "sort", "is_active")
    list_filter = ("level", "is_active")
    search_fields = ("name", "code", "path_name")


@admin.register(Material)
class MaterialAdmin(admin.ModelAdmin):
    list_display = (
        "code", "name", "material_type", "spec", "unit",
        "status", "is_free_pass", "is_key_part",
    )
    list_filter = ("material_type", "status", "is_free_pass", "is_key_part")
    search_fields = ("code", "name", "spec", "drawing_no")
    autocomplete_fields = ("category",)
    readonly_fields = ("mes_source_id", "mes_category", "mes_model", "mes_source_type", "mes_color", "mes_size", "mes_definition")

    def get_readonly_fields(self, request, obj=None):
        return self.readonly_fields + (("code",) if obj and obj.mes_source_id else ())

    def has_delete_permission(self, request, obj=None):
        return not (obj and obj.mes_source_id) and super().has_delete_permission(request, obj)

    def get_actions(self, request):
        actions = super().get_actions(request)
        # 避免 Django 批量动作绕过来源行的删除限制。
        actions.pop("delete_selected", None)
        return actions
