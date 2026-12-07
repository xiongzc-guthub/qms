from django.contrib import admin

from .models import QcItemLibrary


@admin.register(QcItemLibrary)
class QcItemLibraryAdmin(admin.ModelAdmin):
    """Django admin 里的检验项目库。

    业务上用前端页面维护，这里保留一份入口，方便直接改数据排障。
    """

    list_display = (
        "code", "name", "category", "value_type",
        "lower_limit", "upper_limit", "unit", "is_key", "status",
    )
    list_filter = ("status", "value_type", "category", "is_key")
    search_fields = ("code", "name", "standard", "tool")
    ordering = ("code",)
    readonly_fields = ("created_at", "updated_at")
    fieldsets = (
        ("标识信息", {
            "fields": ("code", "name", "category", "status"),
        }),
        ("判定信息", {
            "fields": (
                "standard", "tool", "method",
                "value_type", "upper_limit", "lower_limit", "unit",
            ),
        }),
        ("其他", {
            "fields": ("is_key", "remark"),
        }),
        ("审计", {
            "fields": ("created_by", "created_at", "updated_at"),
        }),
    )