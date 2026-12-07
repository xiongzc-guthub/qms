from django.contrib import admin

from .models import PlanCategory, QcItem, QcPlan, QcPlanMethod


class QcPlanMethodInline(admin.TabularInline):
    model = QcPlanMethod
    extra = 0
    fields = ("method", "standard", "need_inspector", "remark", "sort")


class QcItemInline(admin.TabularInline):
    model = QcItem
    extra = 0
    fields = ("name", "standard", "tool", "methods", "remark", "sort")


@admin.register(QcPlan)
class QcPlanAdmin(admin.ModelAdmin):
    list_display = ("plan_no", "name", "category", "status", "need_serial", "created_at")
    list_filter = ("status", "category", "need_serial")
    search_fields = ("plan_no", "name")
    inlines = [QcPlanMethodInline, QcItemInline]


@admin.register(PlanCategory)
class PlanCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "sort", "is_active")
