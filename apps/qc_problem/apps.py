from django.apps import AppConfig


class QcProblemConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.qc_problem"
    label = "qc_problem"
    verbose_name = "质量问题"
