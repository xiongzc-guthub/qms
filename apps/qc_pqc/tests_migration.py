from django.contrib.auth import get_user_model
from django.db import IntegrityError, connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase


class PqcGroupMigrationTests(TransactionTestCase):
    old = ('qc_pqc', '0003_local_item_definition')
    new = ('qc_pqc', '0004_inspection_content_groups')

    def test_backfill_only_adds_group_and_preserves_business_code_and_frozen_standard(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate([self.old])
        executor = MigrationExecutor(connection)
        owner_migration = ('qc_config', '0004_category_work_type')
        before_apps = executor.loader.project_state([self.old, owner_migration]).apps
        category = before_apps.get_model('qc_config', 'InspectionCategory').objects.create(code='ICT-BACKFILL', name='首检')
        process = before_apps.get_model('qc_config', 'ProcessStep').objects.create(code='PROC-BACKFILL', name='研磨')
        methods = [before_apps.get_model('qc_config', 'CheckMethod').objects.create(code=f'CM-BACKFILL-{n}', name=str(n))
                   for n in (1, 2)]
        material = before_apps.get_model('masterdata', 'Material').objects.create(code='MAT-BACKFILL', name='透镜')
        content = before_apps.get_model('qc_pqc', 'PqcInspectionContent')
        for n, (product, method) in enumerate(((None, methods[0]), (None, methods[0]), (None, methods[1]), (material, methods[0]))):
            content.objects.create(
                code=f'PQC-BACKFILL-{n}', item_name=' 历史项目 ' if n < 2 else f'项目{n}',
                material=product, process_step=process, inspection_category=category, check_method=method,
                value_type='TEXT', standard=f'历史标准{n}', is_active=n != 1, legacy_name_conflict=n == 1,
            )
        before = list(content.objects.order_by('pk').values())
        setting = before_apps.get_model('qc_pqc', 'PqcCategorySetting').objects.create(
            code='PCS-BACKFILL', process_step=process, inspection_category=category,
        )
        plan = before_apps.get_model('qc_pqc', 'PqcControlPlan').objects.create(
            code='PCP-BACKFILL', category_setting=setting, content_id=before[0]['id'], frequency_type='per_batch', sample_size=1,
        )
        user = get_user_model().objects.create_user(username='pqc-group-migration')
        source = before_apps.get_model('qc_order', 'ProcessSamplingItem').objects.create(
            inspection_type='PROCESS', source_row_id='PQC-group-migration',
        )
        frozen = {'fingerprint': 'unchanged-historical-fingerprint', 'items': [{'id': before[0]['id'], 'standard': before[0]['standard']}]}
        order = before_apps.get_model('qc_order', 'ProcessExecutionOrder').objects.create(
            source=source, created_by_id=user.pk, submitted_quantity=1, unit='件', sample_quantity=1, standard_snapshot=frozen,
        )
        executor.migrate([self.new])
        apps = executor.loader.project_state([self.new, owner_migration]).apps
        result = list(apps.get_model('qc_pqc', 'PqcInspectionContent').objects.order_by('pk').values())
        group_ids = [row.pop('group_id') for row in result]
        self.assertEqual(result, before)
        self.assertEqual(group_ids[0], group_ids[1])
        self.assertEqual(len(set(group_ids)), 3)
        self.assertEqual(apps.get_model('qc_pqc', 'PqcControlPlan').objects.get(pk=plan.pk).content_id, before[0]['id'])
        self.assertEqual(apps.get_model('qc_order', 'ProcessExecutionOrder').objects.get(pk=order.pk).standard_snapshot, frozen)
        registry = apps.get_model('business_codes', 'BusinessCode')
        self.assertEqual(registry.objects.get(pk=before[0]['code'].lower()).owner_id, before[0]['id'])
        with self.assertRaises(IntegrityError), transaction.atomic():
            apps.get_model('qc_pqc', 'PqcInspectionContent').objects.filter(pk=before[1]['id']).update(code=before[0]['code'])


class OptionalPqcStepMigrationTests(TransactionTestCase):
    old = ('qc_pqc', '0004_inspection_content_groups')
    new = ('qc_pqc', '0005_optional_content_process_step')
    owner = ('qc_config', '0004_category_work_type')

    def test_preserves_stepped_rows_and_frozen_order_then_accepts_null_scope(self):
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        self.addCleanup(lambda: MigrationExecutor(connection).migrate(latest))
        executor.migrate([self.old, self.owner])
        executor = MigrationExecutor(connection)
        before = executor.loader.project_state([self.old, self.owner]).apps
        step = before.get_model('qc_config', 'ProcessStep').objects.create(code='MIG-STP', name='原工序')
        category = before.get_model('qc_config', 'InspectionCategory').objects.create(
            code='MIG-CAT', name='发货检', work_type='SHIPMENT',
        )
        method = before.get_model('qc_config', 'CheckMethod').objects.create(code='MIG-MET', name='目视')
        groups = before.get_model('qc_pqc', 'PqcInspectionContentGroup').objects
        contents = before.get_model('qc_pqc', 'PqcInspectionContent').objects
        group = groups.create(process_step=step, inspection_category=category, check_method=method)
        item = contents.create(group=group, code='MIG-ITEM', process_step=step, inspection_category=category,
                               check_method=method, item_name='旧项目', value_type='TEXT', standard='旧标准')
        source = before.get_model('qc_order', 'ProcessSamplingItem').objects.create(
            source_row_id='local:pqc-optional-migration', inspection_type='SHIPMENT',
        )
        user = get_user_model().objects.create_user(username='pqc-optional-migration')
        frozen = {'scope': {'material_id': None, 'process_step_id': step.pk, 'inspection_category_id': category.pk},
                  'items': [{'id': item.pk, 'standard': item.standard}], 'fingerprint': 'historical-unchanged'}
        order = before.get_model('qc_order', 'ProcessExecutionOrder').objects.create(
            source=source, created_by_id=user.pk, submitted_quantity=1, unit='件', sample_quantity=1,
            standard_snapshot=frozen,
        )
        expected_group, expected_item = groups.get_queryset().values().get(), contents.get_queryset().values().get()
        executor.migrate([self.new])
        after = executor.loader.project_state([self.new]).apps
        groups = after.get_model('qc_pqc', 'PqcInspectionContentGroup').objects
        contents = after.get_model('qc_pqc', 'PqcInspectionContent').objects
        self.assertEqual(groups.values().get(pk=group.pk), expected_group)
        self.assertEqual(contents.values().get(pk=item.pk), expected_item)
        self.assertEqual(after.get_model('qc_order', 'ProcessExecutionOrder').objects.get(pk=order.pk).standard_snapshot, frozen)
        scope = dict(inspection_category_id=category.pk, check_method_id=method.pk)
        no_step_group = groups.create(**scope)
        no_step_item = contents.create(**scope, group=no_step_group, code='MIG-OPTIONAL', item_name='旧项目',
                                       value_type='TEXT', standard='新增无工序标准')
        self.assertIsNone(no_step_item.process_step_id)
        registry = after.get_model('business_codes', 'BusinessCode').objects
        self.assertEqual(registry.get(pk='mig-item').owner_id, item.pk)
        self.assertEqual(registry.get(pk='mig-optional').owner_id, no_step_item.pk)
