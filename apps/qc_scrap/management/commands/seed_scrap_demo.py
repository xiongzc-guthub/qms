"""仅加载代码中虚构的报废样例；不会读取任何来源系统。"""
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from ...models import ScrapAction, ScrapConfirmation, ScrapStatus
from ...services import transition_scrap


# 所有业务编号和名称均为人工虚构，不从生产数据复制。
FIXTURES = (
    ('001', '001', '光学样件 A', '切割', '崩边', '8', '边缘缺口超出样件目视标准。', '待确认'),
    ('002', '002', '光学样件 B', '清洗', '划伤', '5', '表面可见划痕。', '待确认'),
    ('003', '003', '光学样件 C', '贴合', '气泡', '6', '贴合面存在气泡，需复核。', '待复判'),
    ('004', '004', '光学样件 D', '精磨', '尺寸异常', '4', '抽测发现尺寸低于样件标准。', '已确认'),
    ('005', '005', '光学样件 E', '外观检验', '污染', '3', '目视疑似污染。', '已驳回'),
)


class Command(BaseCommand):
    help = '在开发环境创建 5 条完全虚构的报废确认样例（重复执行不覆盖已存在记录）'

    def add_arguments(self, parser):
        parser.add_argument('--confirm-synthetic', action='store_true', help='确认向本地开发数据库写入虚构样例')

    @transaction.atomic
    def handle(self, *args, **options):
        database = settings.DATABASES['default']
        if not settings.DEBUG or database.get('HOST', '') not in ('', 'localhost', '127.0.0.1', '::1'):
            raise CommandError('只允许在 DEBUG 模式的本地开发数据库写入虚构样例。')
        if not options['confirm_synthetic']:
            raise CommandError('未确认写入；仅在本地演示库使用 --confirm-synthetic。')
        now = timezone.now()
        created = 0
        for index, (suffix, card, product, process, defect, quantity, declared_reason, outcome) in enumerate(FIXTURES):
            order, is_new = ScrapConfirmation.objects.get_or_create(
                scrap_no=f'SIM-BAOFEI-{suffix}', defaults={
                    'task_card_no': f'SIM-TC-{card}', 'work_order_no': f'SIM-WO-{suffix}',
                    'product_code': f'SIM-OPT-{suffix}', 'product_name': product, 'product_spec': '虚构样件规格',
                    'drawing_no': f'SIM-DWG-{suffix}', 'process_name': process, 'scrap_type': defect,
                    'declared_quantity': Decimal(quantity), 'unit': '件', 'declared_reason': declared_reason,
                    'applicant': '演示申请人', 'declared_at': now - timedelta(hours=index + 1),
                },
            )
            if not is_new:
                continue
            created += 1
            if outcome in ('待复判', '已驳回'):
                transition_scrap(pk=order.pk, action=ScrapAction.TRANSFER, reason='演示：需要复核申报问题。', actor=None)
            if outcome == '已确认':
                transition_scrap(pk=order.pk, action=ScrapAction.CONFIRM, reason='演示：复核样件尺寸，确认报废。',
                                 actor=None, expected_status=ScrapStatus.PENDING, confirmed_quantity=Decimal(quantity))
            elif outcome == '已驳回':
                transition_scrap(pk=order.pk, action=ScrapAction.REJECT, reason='演示：复核后不符合报废条件。', actor=None)
        self.stdout.write(self.style.SUCCESS(f'新增虚构报废申报 {created} 条；没有发送 MES 或变更库存。'))
