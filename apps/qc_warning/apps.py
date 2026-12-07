from django.apps import AppConfig


class QcWarningConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.qc_warning"
    label = "qc_warning"
    verbose_name = "预警配置"
