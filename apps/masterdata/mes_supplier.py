"""供应商定义的 MES 业务字段；不包含 MES 门户身份或银行账号。"""
from django.db import models


class MesSupplierFields(models.Model):
    """在本地供应商主数据上保留已经确认的 MES 业务信息。"""

    payment_terms = models.CharField(
        "付款条件", max_length=128, blank=True, null=True,
        db_comment="供应商付款条件原文；为空表示未维护",
    )
    settlement_method = models.CharField(
        "结算方式", max_length=128, blank=True, null=True,
        db_comment="供应商结算方式原文；为空表示未维护",
    )
    bank_name = models.CharField(
        "开户行", max_length=255, blank=True, null=True,
        db_comment="供应商开户银行名称；不存储银行账号",
    )
    order_acceptance_method = models.CharField(
        "供应商接单方式", max_length=128, blank=True, null=True,
        db_comment="供应商接单方式原文；为空表示未维护",
    )
    quotation_enabled = models.BooleanField(
        "报价标志", blank=True, null=True,
        db_comment="供应商是否启用报价；空值表示未维护，不等同于否",
    )
    mes_source_id = models.CharField(
        "MES 来源标识", max_length=128, blank=True, null=True, unique=True, default=None,
        db_comment="导入使用的 MES 供应商来源标识；本地新增时为空",
    )

    class Meta:
        abstract = True
