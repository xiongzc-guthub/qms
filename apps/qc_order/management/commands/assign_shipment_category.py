"""仅将尚未使用的公共类别显式分配到发货检。"""
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.qc_config.models import InspectionCategory
from apps.qc_iqc.models import IqcContentGroup, IqcSamplingRatio
from apps.qc_pqc.models import PqcCategorySetting, PqcInspectionContent

from ...models import (
    FinishedReceiptCategory, LastPieceCategory, ProcessExecutionOrder, ProductionReturnCategory, SalesReturnCategory,
    ShipmentCategory, TransferCategory,
)


class Command(BaseCommand):
    help = '按 QMS 类别主键分配发货检类别；仅 --apply 写入，已用于其他检验类型的类别不可改分。'

    def add_arguments(self, parser):
        parser.add_argument('category_id', type=int, help='公共检验类别的 QMS 主键（不是名称或编码）')
        parser.add_argument('--apply', action='store_true', help='实际分配所指定的类别')

    @transaction.atomic
    def handle(self, category_id, *, apply, **options):
        if not 1 <= category_id <= 2**63 - 1:
            raise CommandError('请输入有效的公共检验类别主键')
        try:
            # 和取样、其他类别分配共用同一把类别行锁。
            category = InspectionCategory.objects.select_for_update().get(pk=category_id)
        except InspectionCategory.DoesNotExist:
            raise CommandError('没有此公共检验类别') from None
        if not category.is_active:
            raise CommandError('请先启用该公共检验类别')
        if category.work_type not in ('', 'SHIPMENT'):
            raise CommandError(f'该类别已分配给{category.get_work_type_display()}，不能改分')
        if category.work_type == 'SHIPMENT':
            self.stdout.write('该类别已经通过检验类别定义分配，无需变更。')
            return
        if ProductionReturnCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给生产退料检；请使用单独的发货检专用类别')
        if SalesReturnCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给销售退货检；请使用单独的发货检专用类别')
        if TransferCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给移库检；请使用单独的发货检专用类别')
        if FinishedReceiptCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给完工入库检；请使用单独的发货检专用类别')
        if LastPieceCategory.objects.filter(inspection_category=category).exists():
            raise CommandError('该类别已分配给末件检；请使用单独的发货检专用类别')
        if ShipmentCategory.objects.filter(inspection_category=category).exists():
            self.stdout.write('该类别已经分配给发货检，无需变更。')
            return
        if ProcessExecutionOrder.objects.filter(standard_snapshot__scope__inspection_category_id=category.pk).exists():
            raise CommandError('该类别已被其他检验执行单引用；请新建发货检专用类别并单独维护标准')
        if (IqcContentGroup.objects.filter(category=category).exists()
                or IqcSamplingRatio.objects.filter(category=category).exists()):
            raise CommandError('该类别已配置来料检验内容或抽检比例；请新建发货检专用类别')
        if (PqcInspectionContent.objects.filter(inspection_category=category).exists()
                or PqcCategorySetting.objects.filter(inspection_category=category).exists()):
            raise CommandError('该类别已配置过程检验内容或类别（含停用配置）；请先分配新类别，再定义发货检验内容')
        if not apply:
            self.stdout.write(f'类别 {category.pk} 可用于发货检；仅预检，未写入。正式分配后不再供其他作业选择。')
            return
        ShipmentCategory.objects.create(inspection_category=category)
        category.work_type = 'SHIPMENT'
        category.save(update_fields=['work_type', 'updated_at'])
        self.stdout.write(self.style.SUCCESS(f'类别 {category.pk} 已分配给发货检。'))
