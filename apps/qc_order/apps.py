from django.apps import AppConfig


class QcOrderConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.qc_order"
    label = "qc_order"
    verbose_name = "质检单"
