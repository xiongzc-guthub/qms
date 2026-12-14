"""验证 0004 → 0005 升级保留旧来源、完工登记及执行快照。"""
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from apps.core.models import User


class ShipmentMigrationTests(TransactionTestCase):
    previous = ('qc_order', '0004_finished_receipt')
    target = ('qc_order', '0005_shipment')

    def restore_migrations(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_forward_preserves_existing_sources_and_registration(self):
        self.addCleanup(self.restore_migrations)
        executor = MigrationExecutor(connection)
        # 还原历史检验类别结构，以便用当时的字段写入验收数据。
        executor.migrate([('masterdata', '0003_mes_definitions'),
                               ('qc_config', '0003_processscraprule_code'), self.previous])
        old = executor.loader.project_state([self.previous, ('masterdata', '0003_mes_definitions')]).apps
        Source = old.get_model('qc_order', 'ProcessSamplingItem')
        actor = User.objects.create_user(username='shipment-migration')
        material = old.get_model('masterdata', 'Material').objects.create(code='SHIP-MIG-P', name='原有完工产品')
        category = old.get_model('qc_config', 'InspectionCategory').objects.create(code='SHIP-MIG-FG', name='原有完工类别')
        old.get_model('qc_order', 'FinishedReceiptCategory').objects.create(inspection_category=category)
        for work in ('PROCESS', 'LAST_PIECE'):
            Source.objects.create(inspection_type=work, source_row_id='OLD-MES', task_card_id='10',
                                  work_order_id='20', process_id='30')
        finished = Source.objects.create(inspection_type='FINISHED_RECEIPT', source_row_id='local:existing',
                                         product_code=material.code, product_name=material.name, product_spec='原快照')
        details = dict(document_no='SAME-DOC', line_no='0001', lot_no='LOT-1', material_id=material.pk,
                       submitted_quantity=Decimal('3.125'), unit='pcs', registered_by_id=actor.pk)
        old.get_model('qc_order', 'FinishedReceiptRegistration').objects.create(source_id=finished.pk, **details)
        snapshot = {'scope': {'inspection_category_id': category.pk}, 'items': [], 'fingerprint': 'unchanged'}
        order = old.get_model('qc_order', 'ProcessExecutionOrder').objects.create(
            source_id=finished.pk, submitted_quantity=Decimal('3.125'), unit='pcs', sample_quantity=1,
            standard_snapshot=snapshot, created_by_id=actor.pk,
        )
        executor = MigrationExecutor(connection)
        executor.migrate([self.target])
        new = executor.loader.project_state([self.target]).apps
        Source = new.get_model('qc_order', 'ProcessSamplingItem')
        self.assertEqual(set(Source.objects.values_list('inspection_type', flat=True)),
                         {'PROCESS', 'LAST_PIECE', 'FINISHED_RECEIPT'})
        self.assertEqual(Source.objects.filter(source_row_id='OLD-MES', task_card_id='10', work_order_id='20').count(), 2)
        self.assertEqual(Source.objects.get(pk=finished.pk).product_spec, '原快照')
        retained = new.get_model('qc_order', 'FinishedReceiptRegistration').objects.get(pk=finished.pk)
        for key, value in details.items():
            self.assertEqual(getattr(retained, key), value)
        self.assertEqual(new.get_model('qc_order', 'FinishedReceiptCategory').objects.get().pk, category.pk)
        self.assertEqual(new.get_model('qc_order', 'ProcessExecutionOrder').objects.get(pk=order.pk).standard_snapshot, snapshot)
        self.assertFalse(new.get_model('qc_order', 'ShipmentCategory').objects.exists())
        shipment = Source.objects.create(inspection_type='SHIPMENT', source_row_id='local:existing')
        shipment_detail = new.get_model('qc_order', 'ShipmentRegistration').objects.create(source_id=shipment.pk, **details)
        self.assertNotEqual(shipment_detail.pk, retained.pk)
