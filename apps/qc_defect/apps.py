from django.apps import AppConfig


class QcDefectConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.qc_defect"
    label = "qc_defect"
    verbose_name = "缺陷原因"
