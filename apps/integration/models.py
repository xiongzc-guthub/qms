"""与 MES 对接的集成模型。

W7 联调周启用。设计说明：
- Outbox 保证「不丢」：写业务数据时同事务落一条待发记录。
- Celery 保证「够快」：事务提交后立即投递任务。
- 定时任务保证「兜底」：每分钟扫超时未发的记录重新投递。
"""
from uuid import uuid4

from django.conf import settings
from django.db import models

from .outbound_fields import validate_field_mapping, validate_target_system, validate_target_url


class Outbox(models.Model):
    """事务性发件箱。"""

    STATUS_CHOICES = (
        ("PENDING", "待发送"),
        ("SENT", "已发送"),
        ("FAILED", "失败待重试"),
        ("DEAD", "超过重试上限"),
    )

    topic = models.CharField(
        "主题", max_length=64,
        help_text="消息类型标识，如 QC_RESULT_PUSH",
    )
    ref_no = models.CharField(
        "业务单号", max_length=64, db_index=True,
        help_text="对应的质检单号，用于去重与追踪",
    )
    payload = models.JSONField("报文", help_text="要推送给 MES 的完整 JSON 内容")
    status = models.CharField(
        "状态", max_length=16, choices=STATUS_CHOICES, default="PENDING",
        help_text="待发送、已发送、失败待重试、超过重试上限",
    )
    retry_count = models.IntegerField("重试次数", default=0, help_text="已尝试发送的次数")
    next_retry_at = models.DateTimeField(
        "下次重试时间", null=True, blank=True,
        help_text="定时任务据此判断何时重新投递",
    )
    last_error = models.TextField("最近错误", blank=True, help_text="最后一次失败的报错信息")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="消息生成时刻")
    updated_at = models.DateTimeField("更新时间", auto_now=True, help_text="最后一次状态变更时刻")

    class Meta:
        verbose_name = "发件箱"
        verbose_name_plural = "发件箱"
        ordering = ["-created_at"]
        db_table_comment = "发件箱表。与 MES 对接时的待发消息，保证业务数据推送不丢"
        indexes = [models.Index(fields=["status", "next_retry_at"])]

    def __str__(self):
        return "%s %s" % (self.topic, self.ref_no)


class InboundLog(models.Model):
    """MES 送检请求留痕。"""

    request_id = models.CharField(
        "请求ID", max_length=64, unique=True,
        help_text="MES 侧生成的请求唯一标识，用于幂等去重",
    )
    inspection_type = models.CharField(
        "检验类型", max_length=24,
        help_text="MES 请求的检验业务类型代码",
    )
    source_no = models.CharField(
        "来源单号", max_length=64,
        help_text="MES 侧触发本次送检的单据号",
    )
    raw_payload = models.JSONField("原始报文", help_text="收到的完整请求体，便于事后排查")
    result_code = models.IntegerField("返回码", default=0, help_text="0 表示处理成功")
    created_at = models.DateTimeField("创建时间", auto_now_add=True, help_text="收到请求的时刻")

    class Meta:
        verbose_name = "来件日志"
        verbose_name_plural = "来件日志"
        ordering = ["-created_at"]
        db_table_comment = "来件日志表。MES 每次送检请求的留痕，用于对账与排查"


class OutboundEventType(models.TextChoices):
    IQC_COMPLETED = 'IQC_COMPLETED', '来料检验完成'


class SimulationResult(models.TextChoices):
    SUCCESS = 'SUCCESS', '模拟成功'
    FAILURE = 'FAILURE', '模拟失败'


class OutboundStatus(models.TextChoices):
    SUCCESS = 'SIMULATED_SUCCESS', '模拟成功'
    FAILURE = 'SIMULATED_FAILED', '模拟失败'


class OutboundConfig(models.Model):
    """按事件和目标系统配置一期的离线模拟。"""

    id = models.BigAutoField('主键', primary_key=True, db_comment='出站配置主键')
    event_type = models.CharField(
        '事件类型', max_length=24, choices=OutboundEventType.choices, default=OutboundEventType.IQC_COMPLETED,
        db_comment='QMS 触发事件的编码，一期只允许来料检验完成',
    )
    target_system = models.CharField(
        '目标系统', max_length=32, validators=[validate_target_system], db_comment='目标系统编码，按大写规范存储',
    )
    target_url = models.CharField(
        '目标地址', max_length=512, validators=[validate_target_url],
        db_comment='不含凭证、查询参数、片段的 HTTP 或 HTTPS 地址，仅保存，不发送',
    )
    field_mapping = models.JSONField(
        '字段映射', validators=[validate_field_mapping], db_comment='目标字段名到 QMS 白名单字段名的映射对象',
    )
    is_active = models.BooleanField('启用', default=False, db_comment='启用时只为后续事件生成离线模拟回执')
    simulation_result = models.CharField(
        '模拟结果', max_length=8, choices=SimulationResult.choices, default=SimulationResult.SUCCESS,
        db_comment='模拟接收方返回成功或失败，均无真实发送',
    )
    created_at = models.DateTimeField('创建时间', auto_now_add=True, db_comment='首次保存配置的时间')
    updated_at = models.DateTimeField('更新时间', auto_now=True, db_comment='最近一次保存配置的时间')

    class Meta:
        verbose_name = '出站配置'
        verbose_name_plural = verbose_name
        db_table_comment = '出站接口的目标与字段映射配置，一期仅离线模拟，不保存认证凭证'
        ordering = ['event_type', 'target_system', 'id']
        constraints = [
            models.UniqueConstraint(fields=['event_type', 'target_system'], name='integration_outbound_config_unique'),
            models.CheckConstraint(condition=models.Q(event_type__in=OutboundEventType.values), name='integration_config_event_valid'),
            models.CheckConstraint(condition=models.Q(simulation_result__in=SimulationResult.values), name='integration_config_result_valid'),
        ]


class OutboundEvent(models.Model):
    """一期只接受 IQC 待检到已完成的事务内事件。"""

    id = models.BigAutoField('主键', primary_key=True, db_comment='出站事件主键')
    event_type = models.CharField(
        '事件类型', max_length=24, choices=OutboundEventType.choices, db_comment='QMS 业务事件编码',
    )
    source_id = models.PositiveBigIntegerField('来源记录ID', db_comment='QMS 来源业务记录主键；按事件类型解释')
    source_no = models.CharField('来源单号', max_length=64, db_comment='触发该事件的 QMS 检验单号快照')
    created_at = models.DateTimeField('创建时间', auto_now_add=True, db_comment='事件随结单事务写入的时间')

    class Meta:
        verbose_name = '出站事件'
        verbose_name_plural = verbose_name
        db_table_comment = 'QMS 出站事件，按事件和来源记录去重，即使无启用配置也不补发历史事件'
        constraints = [
            models.UniqueConstraint(fields=['event_type', 'source_id'], name='integration_outbound_event_unique'),
            models.CheckConstraint(condition=models.Q(event_type__in=OutboundEventType.values), name='integration_out_event_type_valid'),
        ]


class OutboundReceipt(models.Model):
    """一次本地模拟的请求报文、结果和目标快照。"""

    id = models.BigAutoField('主键', primary_key=True, db_comment='离线模拟回执主键')
    event = models.ForeignKey(
        OutboundEvent, on_delete=models.PROTECT, related_name='receipts', verbose_name='出站事件',
        db_comment='本次模拟对应的 QMS 出站事件主键',
    )
    config = models.ForeignKey(
        OutboundConfig, on_delete=models.PROTECT, related_name='receipts', verbose_name='出站配置',
        db_comment='生成本次模拟使用的配置主键',
    )
    target_system = models.CharField('目标系统', max_length=32, db_comment='生成模拟回执时采用的目标系统编码快照')
    target_url = models.CharField('目标地址', max_length=512, blank=True, db_comment='生成模拟回执时校验通过的目标地址快照')
    status = models.CharField('状态', max_length=20, choices=OutboundStatus.choices, db_comment='离线模拟成功或失败')
    payload = models.JSONField('映射后报文', default=dict, blank=True, db_comment='仅含配置映射后的业务字段对象')
    receipt = models.JSONField('模拟回执', default=dict, db_comment='由 QMS 本地生成的模拟结果，不是外部系统回包')
    error = models.CharField('错误说明', max_length=200, blank=True, db_comment='失败原因的安全描述，不记录异常原文或凭证')
    created_at = models.DateTimeField('创建时间', auto_now_add=True, db_index=True, db_comment='本地模拟回执留痕时间')

    class Meta:
        verbose_name = '出站模拟回执'
        verbose_name_plural = verbose_name
        db_table_comment = '离线模拟出站回执，保留每次目标快照、白名单映射报文和成功或失败结果'
        ordering = ['-created_at', '-id']
        constraints = [
            models.UniqueConstraint(fields=['event', 'config'], name='integration_out_receipt_event_config_unique'),
            models.CheckConstraint(condition=models.Q(status__in=OutboundStatus.values), name='integration_out_receipt_status_valid'),
        ]


class StandardInboundAuthConfig(models.Model):
    """所有标准入站接口共用的唯一凭证与令牌交换限流状态。"""

    SINGLETON_ID = 1
    id = models.PositiveSmallIntegerField('主键', primary_key=True, default=SINGLETON_ID, db_comment='唯一配置固定为 1')
    enabled = models.BooleanField('启用', default=False, db_comment='是否允许签发和使用标准入站令牌')
    account = models.CharField('接口账号', max_length=150, blank=True, db_comment='独立接口账号，不得与系统登录账号重复')
    password_hash = models.CharField('密码哈希', max_length=128, blank=True, db_comment='Django 单向密码哈希，不保存明文')
    generation = models.UUIDField('凭证版本', default=uuid4, editable=False, db_comment='禁用、换密码或变更身份时更新，用于吊销令牌')
    exchange_window = models.DateTimeField('限流窗口起点', null=True, blank=True, db_comment='全局令牌交换计数窗口的起点')
    exchange_count = models.PositiveSmallIntegerField('交换次数', default=0, db_comment='此窗口内全服务进程共享的尝试次数')

    class Meta:
        verbose_name = '标准入站认证配置'
        verbose_name_plural = verbose_name
        db_table_comment = '标准入站接口共用的认证配置，默认关闭，不保存明文密码或令牌'
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='integration_inbound_auth_singleton')]


class PurchaseArrivalConfig(models.Model):
    """MES 采购到货独立的接收开关与审计身份。"""

    SINGLETON_ID = 1
    id = models.PositiveSmallIntegerField('主键', primary_key=True, default=SINGLETON_ID, db_comment='唯一配置固定为 1')
    enabled = models.BooleanField('启用', default=False, db_comment='是否允许已认证的请求推送采购到货')
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name='+',
        verbose_name='审计身份', db_comment='不可登录、无角色的采购到货登记人，不是接口账号',
    )

    class Meta:
        verbose_name = '采购到货入站配置'
        verbose_name_plural = verbose_name
        db_table_comment = '采购到货接收配置，仅保存独立的启停状态和审计身份，默认关闭'
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name='integration_arrival_config_singleton')]


class MasterDataInterface(models.TextChoices):
    PRODUCT = 'product', '产品/物料'
    SUPPLIER = 'supplier', '供应商'
    PERSONNEL = 'personnel', '人员'
    PROCESS = 'process', '工序'


class MasterDataInboundConfig(models.Model):
    interface = models.CharField('接口', max_length=16, choices=MasterDataInterface.choices, primary_key=True,
                                 db_comment='标准主数据入站接口编码，每个接口独立启停')
    enabled = models.BooleanField('启用', default=False, db_comment='是否接收此类主数据，默认关闭')
    digest_key = models.UUIDField('摘要密钥', default=uuid4, editable=False,
                                  db_comment='仅内部用于生成留痕摘要，不出现在返回报文或日志中')

    class Meta:
        verbose_name = '主数据入站配置'
        db_table_comment = '主数据标准入站开关；缺失的配置也视为关闭'
        constraints = [models.CheckConstraint(condition=models.Q(interface__in=MasterDataInterface.values),
                                              name='integration_masterdata_interface_valid')]


class MasterDataInboundOwnership(models.Model):
    id = models.BigAutoField('主键', primary_key=True, db_comment='主数据接收归属记录主键')
    interface = models.ForeignKey(MasterDataInboundConfig, on_delete=models.PROTECT, verbose_name='接口',
                                  db_comment='负责此业务记录的主数据接口')
    code_key = models.CharField('编码摘要', max_length=64, db_comment='规范化外部编码的 HMAC 摘要')
    record_id = models.PositiveBigIntegerField('业务记录主键', db_comment='此接口创建的业务记录主键，按接口类型解释')
    fingerprint = models.CharField('受管字段摘要', max_length=64, db_comment='上次成功写入的受管字段 HMAC 摘要')
    created_at = models.DateTimeField('登记时间', auto_now_add=True, db_comment='通过接口首次创建业务记录的时间')
    updated_at = models.DateTimeField('更新时间', auto_now=True, db_comment='接口最后成功修改此归属记录的时间')

    class Meta:
        verbose_name = '主数据入站归属'
        db_table_comment = '仅记录接口创建的记录及受管字段摘要，不存储原始报文'
        constraints = [
            models.UniqueConstraint(fields=['interface', 'code_key'], name='integration_masterdata_code_owned'),
            models.UniqueConstraint(fields=['interface', 'record_id'], name='integration_masterdata_record_owned'),
        ]
