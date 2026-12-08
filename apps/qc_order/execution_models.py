"""过程检执行单、逐件样本、逐项结果及录入审计。"""

from django.conf import settings
from django.db import models


MAX_SAMPLE_QUANTITY = 1000


class ProcessExecutionJudgement(models.TextChoices):
    OK = 'OK', '合格'
    NG = 'NG', '不合格'


class ProcessExecutionOrder(models.Model):
    class Status(models.TextChoices):
        OPEN = 'OPEN', '待完成'
        COMPLETED = 'COMPLETED', '已完成'

    id = models.BigAutoField('执行单编号', primary_key=True, db_comment='QMS 过程检执行单主键')
    source = models.OneToOneField(
        'qc_order.ProcessSamplingItem', verbose_name='待取样来源', on_delete=models.PROTECT,
        related_name='execution_order', db_comment='只能从同一条 QMS 待取样记录建一张执行单',
    )
    submitted_quantity = models.DecimalField(
        '送检量', max_digits=18, decimal_places=6, db_comment='检验员确认的送检量，必须大于零',
    )
    unit = models.CharField('单位', max_length=32, db_comment='检验员录入的送检单位')
    sample_quantity = models.PositiveIntegerField('实际取样量', db_comment='实际抽取的件数，不大于送检量')
    standard_snapshot = models.JSONField(
        '冻结标准', db_comment='建单时冻结的本地产品范围、工序、类别、全部标准项及预览指纹',
    )
    status = models.CharField(
        '状态', max_length=16, choices=Status.choices, default=Status.OPEN, db_comment='待完成或已完成',
    )
    judgement = models.CharField(
        '整单判定', max_length=2, choices=ProcessExecutionJudgement.choices, blank=True, default='',
        db_comment='完结前为空；任一样本不合格则整单不合格',
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='建单人', on_delete=models.PROTECT, related_name='+',
        db_comment='确认标准并建单的 QMS 用户',
    )
    created_at = models.DateTimeField('建单时间', auto_now_add=True, db_comment='QMS 确认取样并建单的时间')
    completed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='完结人', on_delete=models.PROTECT, related_name='+',
        null=True, blank=True, db_comment='在 QMS 确认完结的用户，未完结时为空',
    )
    completed_at = models.DateTimeField('完结时间', null=True, blank=True, db_comment='QMS 完结时间，未完结时为空')

    class Meta:
        verbose_name = '过程检执行单'
        verbose_name_plural = verbose_name
        db_table_comment = '过程检执行单：锁定来源、数量、标准快照及完结结果，仅在 QMS 留存'
        ordering = ['-id']
        constraints = [
            models.CheckConstraint(
                condition=models.Q(sample_quantity__gte=1, sample_quantity__lte=MAX_SAMPLE_QUANTITY,
                                   submitted_quantity__gte=models.F('sample_quantity')),
                name='qc_exec_order_valid_quantities',
            ),
            models.CheckConstraint(
                condition=(models.Q(status='OPEN', judgement='', completed_by__isnull=True, completed_at__isnull=True)
                           | models.Q(status='COMPLETED', judgement__in=['OK', 'NG'],
                                      completed_by__isnull=False, completed_at__isnull=False)),
                name='qc_exec_order_valid_state',
            ),
        ]


class ProcessExecutionSample(models.Model):
    id = models.BigAutoField('样本主键', primary_key=True, db_comment='QMS 过程检样本主键')
    order = models.ForeignKey(
        ProcessExecutionOrder, verbose_name='执行单', on_delete=models.PROTECT, related_name='samples',
        db_comment='该样本所属过程检执行单',
    )
    number = models.PositiveIntegerField('样本编号', db_comment='本执行单内连续整数编号，从一开始')
    revision = models.PositiveBigIntegerField('录入版本', default=0, db_comment='初始为零；每次实际录入或改录加一')
    judgement = models.CharField(
        '样本判定', max_length=2, choices=ProcessExecutionJudgement.choices, blank=True, default='',
        db_comment='未录为空；任一检验项为 NG 则样本为 NG',
    )

    class Meta:
        verbose_name = '过程检样本'
        verbose_name_plural = verbose_name
        db_table_comment = '过程检逐件样本：同一执行单内按实际取样量连续编号'
        ordering = ['number']
        constraints = [
            models.UniqueConstraint(fields=['order', 'number'], name='qc_exec_sample_number_uniq'),
            models.CheckConstraint(
                condition=models.Q(number__gte=1, number__lte=MAX_SAMPLE_QUANTITY) & (
                    models.Q(revision=0, judgement='') | models.Q(revision__gt=0, judgement__in=['OK', 'NG'])
                ),
                name='qc_exec_sample_valid_state',
            ),
        ]


class ProcessExecutionResult(models.Model):
    id = models.BigAutoField('结果主键', primary_key=True, db_comment='QMS 过程检样本检验项结果主键')
    sample = models.ForeignKey(
        ProcessExecutionSample, verbose_name='样本', on_delete=models.PROTECT, related_name='results',
        db_comment='该结果所属的样本',
    )
    item_id = models.PositiveBigIntegerField(
        '冻结标准项编号', db_comment='建单标准快照中的项目编号，不外键引用可变的实时配置',
    )
    value = models.CharField(
        '记录值', max_length=500, blank=True, default='', db_comment='检验员记录的值；未录入为空，数值项以十进制文本保存',
    )
    judgement = models.CharField(
        '项目判定', max_length=2, choices=ProcessExecutionJudgement.choices, blank=True, default='',
        db_comment='检验员手工判定；未录入为空',
    )
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='最近录入人', on_delete=models.PROTECT, related_name='+',
        null=True, blank=True, db_comment='最近实际录入或改录此项的用户',
    )
    recorded_at = models.DateTimeField('最近录入时间', null=True, blank=True, db_comment='最近实际录入或改录此项的时间')

    class Meta:
        verbose_name = '过程检样本检验项结果'
        verbose_name_plural = verbose_name
        db_table_comment = '同一样本的全部冻结检验项及当前录入结果，每个标准项保存一行'
        ordering = ['id']
        constraints = [
            models.UniqueConstraint(fields=['sample', 'item_id'], name='qc_exec_result_item_uniq'),
            models.CheckConstraint(
                condition=models.Q(item_id__gte=1) & (
                    models.Q(value='', judgement='', recorded_by__isnull=True, recorded_at__isnull=True)
                    | (~models.Q(value='') & models.Q(judgement__in=['OK', 'NG'],
                                                     recorded_by__isnull=False, recorded_at__isnull=False))
                ),
                name='qc_exec_result_valid_state',
            ),
        ]


class ProcessExecutionResultAudit(models.Model):
    id = models.BigAutoField('审计主键', primary_key=True, db_comment='QMS 过程检项目改录审计主键')
    result = models.ForeignKey(
        ProcessExecutionResult, verbose_name='检验项结果', on_delete=models.PROTECT,
        related_name='audits', db_comment='本次改录所涉及的样本与检验项结果',
    )
    before_value = models.CharField('录入前记录值', max_length=500, blank=True, db_comment='原记录值，首次录入为空')
    after_value = models.CharField('录入后记录值', max_length=500, db_comment='录入或改录后的记录值')
    before_judgement = models.CharField(
        '录入前判定', max_length=2, choices=ProcessExecutionJudgement.choices, blank=True,
        db_comment='原检验员判定，首次录入为空',
    )
    after_judgement = models.CharField(
        '录入后判定', max_length=2, choices=ProcessExecutionJudgement.choices, db_comment='录入或改录后的检验员判定',
    )
    before_recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='原录入人', on_delete=models.PROTECT, related_name='+',
        null=True, blank=True, db_comment='被改录结果的原录入人，首次录入为空',
    )
    before_recorded_at = models.DateTimeField(
        '原录入时间', null=True, blank=True, db_comment='被改录结果的原录入时间，首次录入为空',
    )
    reason = models.CharField('录入原因', max_length=300, db_comment='首次录入使用固定原因；改录由检验员填写')
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name='录入人', on_delete=models.PROTECT, related_name='+',
        db_comment='执行本次录入或改录的 QMS 用户',
    )
    changed_at = models.DateTimeField('录入时间', db_comment='本次审计及结果更新使用同一时间')

    class Meta:
        verbose_name = '过程检结果录入审计'
        verbose_name_plural = verbose_name
        db_table_comment = '保留过程检逐项首次录入及改录的前后记录值与判定、原因、操作人和时间'
        ordering = ['id']
        constraints = [
            models.CheckConstraint(
                condition=(~models.Q(reason='') & ~models.Q(after_value='') & models.Q(after_judgement__in=['OK', 'NG']) & (
                    models.Q(before_value='', before_judgement='',
                             before_recorded_by__isnull=True, before_recorded_at__isnull=True)
                    | (~models.Q(before_value='') & models.Q(before_judgement__in=['OK', 'NG'],
                                                           before_recorded_by__isnull=False, before_recorded_at__isnull=False))
                )),
                name='qc_exec_audit_valid_change',
            ),
        ]
