"""显式分配完工入库检专用类别，无默认分配。"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.qc_config.models import InspectionCategory
from apps.qc_pqc.models import PqcInspectionContent

from ...models import (
    FinishedReceiptCategory, LastPieceCategory, ProcessExecutionOrder, ProcessSamplingItem, ProductionReturnCategory,
    SalesReturnCategory, ShipmentCategory, TransferCategory,
)


class Command(BaseCommand):
    help = '按本地类别主键分配完工入库检类别；默认预检，--apply 才写入。已供末件或过程检使用的类别不可改分。'

    def add_arguments(self, parser):
        parser.add_argument('category_id', type=int, help='公共检验类别的 QMS 主键（不是名称或编码）')
        parser.add_argument('--apply', action='store_true', help='实际分配所指定的类别')

    @transaction.atomic
    def handle(self, category_id, *, apply, **options):
        if not 1 <= category_id <= 2**63 - 1:
            raise CommandError('请输入有效的公共检验类别主键')
        try:
            # 与确认取样及末件类别分配共用同一把类别行锁。
            category = InspectionCategory.objects.select_for_update().get(pk=category_id)
        except InspectionCategory.DoesNotExist:
            raise CommandError('没有此公共检验类别') from None
        if not category.is_active:
            raise CommandError('请先启用该公共检验类别')
        if category.work_type not in ('', 'FINISHED_RECEIPT'):
            raise CommandError(f'该类别已分配给{category.get_work_type_display()}，不能改分')
        if category.work_type == 'FINISHED_RECEIPT':
            self.stdout.write('该类别已经通过检验类别定义分配，无需变更。')
            return
        if ProductionReturnCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给生产退料检；请使用单独的完工入库检类别')
        if SalesReturnCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给销售退货检；请使用单独的完工入库检类别')
        if TransferCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给移库检；请使用单独的完工入库检类别')
        if ShipmentCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给发货检；请使用单独的完工入库检类别')
        if LastPieceCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给末件检；请使用单独的完工入库检类别')
        if FinishedReceiptCategory.objects.filter(inspection_category=category).exists():
            self.stdout.write('该类别已经分配给完工入库检，无需变更。')
            return
        if ProcessExecutionOrder.objects.filter(
            source__inspection_type=ProcessSamplingItem.InspectionType.PROCESS,
            standard_snapshot__scope__inspection_category_id=category.pk,
        ).exists():
            raise CommandError('该类别已被过程检执行单引用；请新建完工入库检专用类别并单独维护标准')
        if PqcInspectionContent.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已配置过程检验内容（含停用内容）；请先分配新类别，再定义完工检验内容')
        if not apply:
            self.stdout.write(f'类别 {category.pk} 可用于完工入库检；仅预检，未写入。正式分配后不再供过程检选择。')
            return
        FinishedReceiptCategory.objects.create(inspection_category=category)
        category.work_type = 'FINISHED_RECEIPT'
        category.save(update_fields=['work_type', 'updated_at'])
        self.stdout.write(self.style.SUCCESS(f'类别 {category.pk} 已分配给完工入库检，不再供过程检选择。'))
