"""一次性从授权 MES 列表快照导入；不连接或写入 MES。"""
import json
from pathlib import Path

from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import IntegrityError, transaction

from apps.business_codes.models import BusinessCode
from apps.masterdata.models import Material, Supplier

CATEGORIES = {'原材料': 'RAW', '委外半成品': 'SEMI', '自制半成品': 'SEMI', '产成品': 'FINISHED',
              '低值易耗品': 'AUX', '备品备件': 'AUX', '包装材': 'PACKING'}


def present(value):
    return value is not None and value != ''


def subset(source, mapping):
    return {local: source[external] for local, external in mapping.items() if present(source.get(external))}


def switch(value):
    # 未知枚举不推断。
    return {0: False, 1: True}.get(value) if isinstance(value, (int, bool)) else None


def scalar_dict(data):
    return data if isinstance(data, dict) else {}


def supplier_from(row):
    if row.get('status') != 0:
        raise ValueError('非正常状态')
    return Supplier(mes_source_id=str(row['id']), code=row['supplierCode'].strip(),
                    name=row['supplierName'].strip(), is_active=True,
                    quotation_enabled=switch(row.get('supplierQuotationFlag')))


def product_from(row):
    if row.get('productStatus') != 1:
        raise ValueError('非有效状态')
    ext = scalar_dict(row.get('productInfoExtVo'))
    group = {
        'basic': {'status': '有效', **subset(row, {
            'precision': 'amountPrecision', 'quality_grade': 'qualityLevel', 'manufacturer': 'manufacturer',
            'stock_unit': 'storeUnit', 'sales_unit': 'saleUnit', 'production_unit': 'birthUnit', 'base_unit': 'basicUnit',
        })},
        'physical': {**subset(row, {'material': 'material'}), **subset(ext, {
            'length': 'lengthUnitValue', 'length_unit': 'lengthUnitName', 'width': 'widthUnitValue', 'width_unit': 'widthUnitName',
            'height': 'heightUnitValue', 'height_unit': 'heightUnitName', 'weight': 'weightUnitValue', 'weight_unit': 'weightUnitName',
            'thickness': 'thicknessUnitValue', 'thickness_unit': 'thicknessUnitName', 'mould_code': 'mouldCode',
            'mark_position': 'markPosition', 'mark_content': 'markContent',
        })},
        'planning': subset(row, {'transfer_quantity': 'transferAmount'}),
        'production': subset(row, {'split_card_method': 'autoCreateCardType', 'task_lot_rule': 'taskSerialNumRule',
                                   'expense_category': 'costType'}),
        'inventory': {**subset(row, {'safety_stock': 'safeStockAmount', 'expiry_notice_days': 'expireLeadTime',
                                     'validity_period': 'expirationDays', 'default_warehouse': 'warehouse', 'default_bin': 'warehouseLocation'}),
                      **subset(ext, {'work_order_allowance': 'allowance', 'purchase_allowance': 'purAllowance'})},
        'quality': {},
    }
    for section, source, mapping in [
        ('basic', row, {'serial_number_enabled': 'serialNumberFlag', 'bom_completed': 'hasBomFlag', 'process_completed': 'hasProcessFlag'}),
        ('planning', row, {'participates_balance': 'planBalanceFlag'}),
        ('production', row, {'is_on_site_picking': 'isPick', 'auto_split_card': 'autoCreateCardFlag',
                             'require_cross_workshop_transfer': 'needTransfer'}),
        ('inventory', row, {'expiry_reminder': 'expireNoticeFlag', 'require_expiry_on_receipt': 'invExpireFlag', 'lot_control': 'batchNoControlFlag'}),
        ('quality', ext, {'incoming_check': 'isInWarehouseCheck', 'shipment_check': 'isSendCheck',
                          'sales_return_check': 'isSalesReturnCheck', 'production_return_check': 'isMaterialReturnCheck',
                          'excess_material_return_check': 'isSuperCollarReturnCheck'}),
    ]:
        group[section].update({k: switch(source[v]) for k, v in mapping.items() if switch(source.get(v)) is not None})
    # JSON 定义只接受标量。列表接口未给出的字段不编造。
    group = {k: {f: v for f, v in section.items() if isinstance(v, (bool, int, float, str))}
             for k, section in group.items()}
    unit = row.get('basicUnit') or row.get('storeUnit')
    if not unit:
        raise ValueError('缺少基本或存货单位')
    return Material(mes_source_id=str(row['id']), code=row['productCode'].strip(), name=row['productName'].strip(),
                    material_type=CATEGORIES[row['productCat']], status='ENABLED', spec=row.get('productSpec') or '',
                    drawing_no=row.get('productFigNo') or '', unit=unit, remark=row.get('remark') or '',
                    mes_category=row['productCat'], mes_model=row.get('productModel') or '',
                    mes_source_type=str(row['originType']) if row.get('originType') is not None else '',
                    mes_color=row.get('colour') or '',
                    mes_size=row.get('dimensions') or '', mes_definition=group)


class Command(BaseCommand):
    help = '按 MES 来源 ID 与全局编码核对，默认只预检；--apply 后两类一起写入，不覆盖既有行。'

    def add_arguments(self, parser):
        parser.add_argument('source', type=Path, help='供应商/产品授权列表 JSON 快照')
        parser.add_argument('--count', type=int, default=100)
        parser.add_argument('--apply', action='store_true')

    def handle(self, source, count, apply, **kwargs):
        if not 1 <= count <= 100:
            raise CommandError('每类导入目标须为 1 至 100')
        try:
            raw = json.loads(source.read_text(encoding='utf-8'))
            for kind in ('supplier', 'product'):
                if not isinstance(raw[kind], list):
                    raise ValueError('缺少列表')
        except (ValueError, TypeError, KeyError, OSError) as exc:
            raise CommandError('无法读取两类来源列表') from exc
        try:
            with transaction.atomic():
                planned, reserved = [], set()
                summaries = {}
                for kind, model, build in (('supplier', Supplier, supplier_from), ('product', Material, product_from)):
                    stats = {'insert': 0, 'unchanged': 0, 'conflict': 0, 'excluded': 0}
                    chosen = 0
                    seen_ids = set()
                    for record in raw[kind]:
                        if chosen == count:
                            break
                        try:
                            source_id = record['id']
                            if type(source_id) is not int or source_id <= 0:
                                raise ValueError('来源 ID 无效')
                            obj = build(record)
                            obj.full_clean(validate_unique=False, validate_constraints=False)
                        except (ValidationError, AttributeError, KeyError, TypeError, ArithmeticError, ValueError):
                            stats['excluded'] += 1
                            continue
                        norm = obj.code.strip().lower()
                        if norm in reserved or obj.mes_source_id in seen_ids:
                            stats['conflict'] += 1
                            continue
                        seen_ids.add(obj.mes_source_id)
                        existing = model.objects.filter(mes_source_id=obj.mes_source_id).first()
                        if existing:
                            if existing.code == obj.code:
                                stats['unchanged'] += 1
                                reserved.add(norm)
                                chosen += 1
                            else:
                                stats['conflict'] += 1
                            continue
                        if BusinessCode.objects.filter(pk=norm).exists() or model.objects.filter(code__iexact=obj.code).exists():
                            stats['conflict'] += 1
                            continue
                        reserved.add(norm)
                        planned.append(obj)
                        chosen += 1
                        stats['insert'] += 1
                    summaries[kind] = stats
                    self.stdout.write(f'{kind}: {stats}, 选中 {chosen}/{count}')
                    if chosen != count:
                        raise CommandError(f'{kind} 合格记录不足；本次没有写入')
                if apply:
                    for obj in planned:
                        obj.save(force_insert=True)
        except IntegrityError as exc:
            raise CommandError('导入遇到编码或数据库约束冲突；两类本次写入已回滚') from exc
        self.stdout.write(self.style.SUCCESS('导入已提交' if apply else '仅预检，没有写入'))
