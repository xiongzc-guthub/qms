from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Dept, Menu, Role, User

admin.site.site_header = "QMS 质量管理"
admin.site.site_title = "QMS 质量管理"
admin.site.index_title = "系统管理"


@admin.register(User)
class QmsUserAdmin(UserAdmin):
    list_display = ("username", "name", "dept", "is_active", "is_staff")
    list_filter = ("is_active", "is_staff", "dept")
    search_fields = ("username", "name", "phone")
    fieldsets = UserAdmin.fieldsets + (
        ("扩展信息", {"fields": ("name", "phone", "dept", "roles")}),
    )


@admin.register(Dept)
class DeptAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "parent", "is_active")
    search_fields = ("name", "code")


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "is_active")
    filter_horizontal = ("menus",)


@admin.register(Menu)
class MenuAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "path", "menu_type", "parent", "sort", "is_visible")
    list_filter = ("menu_type", "is_visible")
    search_fields = ("name", "code", "path")
