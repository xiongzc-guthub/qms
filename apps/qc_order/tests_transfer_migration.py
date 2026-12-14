"""0005 → 0006 加入移库登记并保留原发货明细和已冻结的执行单。"""
from decimal import Decimal

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase

from apps.core.models import User


class TransferMigrationTests(TransactionTestCase):
    previous = ('qc_order', '0005_shipment')
    target = ('qc_order', '0006_transfer')

    def restore_migrations(self):
        executor = MigrationExecutor(connection)
        executor.migrate(executor.loader.graph.leaf_nodes())

    def test_existing_shipment_remains_intact_after_upgrade(self):
        self.addCleanup(self.restore_migrations)
        executor = MigrationExecutor(connection)
        # Roll back the dependent category-ownership schema too; core menus stay migrated.
        executor.migrate([('masterdata', '0003_mes_definitions'),
                               ('qc_config', '0003_processscraprule_code'), self.previous])
        old = executor.loader.project_state([self.previous, ('masterdata', '0003_mes_definitions')]).apps
        actor = User.objects.create_user(username='transfer-migration')
        material = old.get_model('masterdata', 'Material').objects.create(code='MOVE-MIG-P', name='现有产品')
        category = old.get_model('qc_config', 'InspectionCategory').objects.create(code='MOVE-MIG-SH', name='现有发货类别')
        old.get_model('qc_order', 'ShipmentCategory').objects.create(inspection_category=category)
        source = old.get_model('qc_order', 'ProcessSamplingItem').objects.create(
            inspection_type='SHIPMENT', source_row_id='local:previous', product_code=material.code,
        )
        details = dict(document_no='SAME-DOC', line_no='0001', lot_no='LOT-1', material_id=material.pk,
                       submitted_quantity=Decimal('3.125'), unit='pcs', registered_by_id=actor.pk)
        old.get_model('qc_order', 'ShipmentRegistration').objects.create(source_id=source.pk, **details)
        snapshot = {'scope': {'inspection_category_id': category.pk}, 'items': [], 'fingerprint': 'unchanged'}
        order = old.get_model('qc_order', 'ProcessExecutionOrder').objects.create(
            source_id=source.pk, submitted_quantity=Decimal('3.125'), unit='pcs', sample_quantity=1,
            standard_snapshot=snapshot, created_by_id=actor.pk,
        )
        executor = MigrationExecutor(connection)
        executor.migrate([self.target])
        new = executor.loader.project_state([self.target]).apps
        Source = new.get_model('qc_order', 'ProcessSamplingItem')
        self.assertEqual(Source.objects.get(pk=source.pk).inspection_type, 'SHIPMENT')
        self.assertEqual(new.get_model('qc_order', 'ShipmentCategory').objects.get().pk, category.pk)
        retained = new.get_model('qc_order', 'ShipmentRegistration').objects.get(pk=source.pk)
        for key, value in details.items():
            self.assertEqual(getattr(retained, key), value)
        self.assertEqual(new.get_model('qc_order', 'ProcessExecutionOrder').objects.get(pk=order.pk).standard_snapshot, snapshot)
        self.assertFalse(new.get_model('qc_order', 'TransferCategory').objects.exists())
        transfer = Source.objects.create(inspection_type='TRANSFER', source_row_id='local:previous')
        move = new.get_model('qc_order', 'TransferRegistration').objects.create(
            source_id=transfer.pk, from_warehouse='A', to_warehouse='B', **details,
        )
        self.assertNotEqual(move.pk, retained.pk)
