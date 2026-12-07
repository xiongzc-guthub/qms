from django.apps import AppConfig


class QcPlanConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.qc_plan"
    label = "qc_plan"
    verbose_name = "质检方案"
