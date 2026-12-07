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
