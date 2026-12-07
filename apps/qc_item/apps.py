from django.apps import AppConfig


class QcItemConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "apps.qc_item"
    label = "qc_item"
    verbose_name = "检验项目库"