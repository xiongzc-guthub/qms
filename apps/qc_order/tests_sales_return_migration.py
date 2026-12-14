"""0006 → 0007 仅新增销售退货，原移库登记和执行单保持不变。"""
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from apps.core.models import User


class SalesReturnMigrationTests(TransactionTestCase):
    previous = ('qc_order', '0006_transfer')
    target = ('qc_order', '0007_sales_return')

    def restore_migrations(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_forward_migration_preserves_transfer_and_adds_independent_sales_return(self):
        self.addCleanup(self.restore_migrations)
        executor = MigrationExecutor(connection)
        executor.migrate([('masterdata', '0003_mes_definitions'),
                               ('qc_config', '0003_processscraprule_code'), self.previous])
        old = executor.loader.project_state([self.previous, ('masterdata', '0003_mes_definitions')]).apps
        actor = User.objects.create_user(username='sales-return-migration')
        material = old.get_model('masterdata', 'Material').objects.create(code='RET-MIG-P', name='现有产品')
        category = old.get_model('qc_config', 'InspectionCategory').objects.create(code='RET-MIG-MV', name='现有移库类别')
        old.get_model('qc_order', 'TransferCategory').objects.create(inspection_category=category)
        source = old.get_model('qc_order', 'ProcessSamplingItem').objects.create(
            inspection_type='TRANSFER', source_row_id='local:previous', product_code=material.code,
        )
        details = dict(document_no='SAME-DOC', line_no='0001', lot_no='LOT-1', material_id=material.pk,
                       submitted_quantity=Decimal('3.125'), unit='pcs', registered_by_id=actor.pk)
        old.get_model('qc_order', 'TransferRegistration').objects.create(
            source_id=source.pk, from_warehouse='A', to_warehouse='B', **details,
        )
        snapshot = {'scope': {'inspection_category_id': category.pk}, 'items': [], 'fingerprint': 'unchanged'}
        order = old.get_model('qc_order', 'ProcessExecutionOrder').objects.create(
            source_id=source.pk, submitted_quantity=Decimal('3.125'), unit='pcs', sample_quantity=1,
            standard_snapshot=snapshot, created_by_id=actor.pk,
        )
        executor = MigrationExecutor(connection)
        executor.migrate([self.target])
        new = executor.loader.project_state([self.target]).apps
        Source = new.get_model('qc_order', 'ProcessSamplingItem')
        self.assertEqual(Source.objects.get(pk=source.pk).inspection_type, 'TRANSFER')
        self.assertEqual(new.get_model('qc_order', 'TransferCategory').objects.get().pk, category.pk)
        retained = new.get_model('qc_order', 'TransferRegistration').objects.get(pk=source.pk)
        for key, value in (details | {'from_warehouse': 'A', 'to_warehouse': 'B'}).items():
            self.assertEqual(getattr(retained, key), value)
        self.assertEqual(new.get_model('qc_order', 'ProcessExecutionOrder').objects.get(pk=order.pk).standard_snapshot, snapshot)
        self.assertFalse(new.get_model('qc_order', 'SalesReturnCategory').objects.exists())
        Registration = new.get_model('qc_order', 'SalesReturnRegistration')
        self.assertFalse(Registration.objects.exists())
        returned = Source.objects.create(inspection_type='SALES_RETURN', source_row_id='local:previous')
        registration = Registration.objects.create(source_id=returned.pk, sales_order_no='000123', **details)
        self.assertNotEqual(registration.pk, retained.pk)
        self.assertEqual(Registration.objects.get(pk=returned.pk).sales_order_no, '000123')
