from django.apps import AppConfig


class QcAuditConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.qc_audit"
    label = "qc_audit"
    verbose_name = "QA 稽核"
