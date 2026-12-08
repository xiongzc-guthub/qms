"""由 QMS 管理员把明确指定的公共类别分配到末件检。"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ...models import (
    FinishedReceiptCategory, LastPieceCategory, ProcessExecutionOrder, ProcessSamplingItem, ProductionReturnCategory,
    SalesReturnCategory, ShipmentCategory, TransferCategory,
)
from apps.qc_config.models import InspectionCategory


class Command(BaseCommand):
    help = '按本地类别主键分配末件检专用类别；默认预检，--apply 才写入。已用于过程检执行单的类别不得改分。'

    def add_arguments(self, parser):
        parser.add_argument('category_id', type=int, help='公共检验类别的 QMS 主键（不是名称或编码）')
        parser.add_argument('--apply', action='store_true', help='实际分配所指定的类别')

    @transaction.atomic
    def handle(self, category_id, *, apply, **options):
        if not 1 <= category_id <= 2**63 - 1:
            raise CommandError('请输入有效的公共检验类别主键')
        try:
            # 与确认取样使用同一把类别行锁，保护过程检历史引用品类。
            category = InspectionCategory.objects.select_for_update().get(pk=category_id)
        except InspectionCategory.DoesNotExist:
            raise CommandError('没有此公共检验类别') from None
        if not category.is_active:
            raise CommandError('请先启用该公共检验类别')
        if category.work_type not in ('', 'LAST_PIECE'):
            raise CommandError(f'该类别已分配给{category.get_work_type_display()}，不能改分')
        if category.work_type == 'LAST_PIECE':
            self.stdout.write('该类别已经通过检验类别定义分配，无需变更。')
            return
        if ProductionReturnCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给生产退料检；请使用单独的末件检专用类别')
        if SalesReturnCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给销售退货检；请使用单独的末件检专用类别')
        if TransferCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给移库检；请使用单独的末件检专用类别')
        if ShipmentCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给发货检；请使用单独的末件检专用类别')
        if FinishedReceiptCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给完工入库检；请使用单独的末件检专用类别')
        if LastPieceCategory.objects.filter(inspection_category=category).exists():
            self.stdout.write('该类别已经分配给末件检，无需变更。')
            return
        if ProcessExecutionOrder.objects.filter(
            source__inspection_type=ProcessSamplingItem.InspectionType.PROCESS,
            standard_snapshot__scope__inspection_category_id=category.pk,
        ).exists():
            raise CommandError('该类别已被过程检执行单引用；请新建末件检专用类别并单独维护标准')
        if not apply:
            self.stdout.write(f'类别 {category.pk} 可用于末件检；仅预检，未写入。正式分配后不再供过程检选择。')
            return
        LastPieceCategory.objects.create(inspection_category=category)
        category.work_type = 'LAST_PIECE'
        category.save(update_fields=['work_type', 'updated_at'])
        self.stdout.write(self.style.SUCCESS(f'类别 {category.pk} 已分配给末件检，不再供过程检选择。'))
