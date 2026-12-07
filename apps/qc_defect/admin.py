from django.contrib import admin

from .models import DefectCategory, DefectReason


@admin.register(DefectCategory)
class DefectCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "path_name", "level", "parent", "sort", "is_active")
    list_filter = ("level", "is_active")
    search_fields = ("name", "code", "path_name")


@admin.register(DefectReason)
class DefectReasonAdmin(admin.ModelAdmin):
    list_display = (
        "code", "name", "category", "severity", "responsible_dept", "is_active", "created_at",
    )
    list_filter = ("severity", "is_active", "category")
    search_fields = ("code", "name", "description", "cause_analysis")
    autocomplete_fields = ("category",)
    readonly_fields = ("created_at", "updated_at")