"""0007 → 0008 新增生产退料，保留历史来源、销售退货登记和执行记录。"""
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from apps.core.models import User


class ProductionReturnMigrationTests(TransactionTestCase):
    previous = ('qc_order', '0007_sales_return')
    target = ('qc_order', '0008_production_return')

    def restore_migrations(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_forward_migration_keeps_old_sources_registration_standards_and_results(self):
        self.addCleanup(self.restore_migrations)
        executor = MigrationExecutor(connection)
        # Roll back the dependent category-ownership schema before using historical category models.
        executor.migrate([('masterdata', '0003_mes_definitions'),
                               ('qc_config', '0003_processscraprule_code'), self.previous])
        old = executor.loader.project_state([self.previous, ('masterdata', '0003_mes_definitions')]).apps
        actor = User.objects.create_user(username='production-return-migration')
        material = old.get_model('masterdata', 'Material').objects.create(code='PR-MIG-P', name='现有产品')
        category = old.get_model('qc_config', 'InspectionCategory').objects.create(code='PR-MIG-SALE', name='现有销售退货类别')
        old.get_model('qc_order', 'SalesReturnCategory').objects.create(inspection_category=category)

        Source = old.get_model('qc_order', 'ProcessSamplingItem')
        process = Source.objects.create(inspection_type='PROCESS', source_row_id='1', shop_task_no='MES-000123')
        last_piece = Source.objects.create(inspection_type='LAST_PIECE', source_row_id='1', shop_task_no='MES-000124')
        source = Source.objects.create(inspection_type='SALES_RETURN', source_row_id='local:previous', product_code=material.code)
        details = dict(document_no='SAME-DOC', line_no='0001', lot_no='LOT-1', material_id=material.pk,
                       submitted_quantity=Decimal('3.125'), unit='pcs', registered_by_id=actor.pk)
        old.get_model('qc_order', 'SalesReturnRegistration').objects.create(source_id=source.pk, sales_order_no='000123', **details)
        snapshot = {'scope': {'inspection_category_id': category.pk}, 'items': [{'id': 57}], 'fingerprint': 'unchanged'}
        order = old.get_model('qc_order', 'ProcessExecutionOrder').objects.create(
            source_id=source.pk, submitted_quantity=Decimal('3.125'), unit='pcs', sample_quantity=1,
            standard_snapshot=snapshot, created_by_id=actor.pk,
        )
        sample = old.get_model('qc_order', 'ProcessExecutionSample').objects.create(order_id=order.pk, number=1)
        result = old.get_model('qc_order', 'ProcessExecutionResult').objects.create(sample_id=sample.pk, item_id=57)

        executor = MigrationExecutor(connection)
        executor.migrate([self.target])
        new = executor.loader.project_state([self.target]).apps
        Source = new.get_model('qc_order', 'ProcessSamplingItem')
        self.assertEqual(Source.objects.get(pk=process.pk).shop_task_no, 'MES-000123')
        self.assertEqual(Source.objects.get(pk=last_piece.pk).shop_task_no, 'MES-000124')
        self.assertEqual(Source.objects.get(pk=source.pk).inspection_type, 'SALES_RETURN')
        self.assertEqual(new.get_model('qc_order', 'SalesReturnCategory').objects.get().pk, category.pk)
        retained = new.get_model('qc_order', 'SalesReturnRegistration').objects.get(pk=source.pk)
        for key, value in (details | {'sales_order_no': '000123'}).items():
            self.assertEqual(getattr(retained, key), value)
        self.assertEqual(new.get_model('qc_order', 'ProcessExecutionOrder').objects.get(pk=order.pk).standard_snapshot, snapshot)
        retained_result = new.get_model('qc_order', 'ProcessExecutionResult').objects.get(pk=result.pk)
        self.assertEqual((retained_result.sample_id, retained_result.item_id), (sample.pk, 57))
        self.assertFalse(new.get_model('qc_order', 'ProductionReturnCategory').objects.exists())
        Registration = new.get_model('qc_order', 'ProductionReturnRegistration')
        self.assertFalse(Registration.objects.exists())
        returned = Source.objects.create(inspection_type='PRODUCTION_RETURN', source_row_id='local:previous')
        registration = Registration.objects.create(source_id=returned.pk, shop_task_no='000123', **details)
        self.assertNotEqual(registration.pk, retained.pk)
        self.assertEqual(Registration.objects.get(pk=returned.pk).shop_task_no, '000123')
        self.assertEqual(returned.shop_task_no, '')
