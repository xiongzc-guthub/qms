"""完工检 API、隔离与并发登记测试，仅在 Django 测试数据库运行。"""
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch
from uuid import UUID

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import close_old_connections, connection, connections
from django.test import TestCase, TransactionTestCase
from rest_framework.test import APIClient

from apps.core.models import Menu, Role, User
from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory, ProcessStep
from apps.qc_pqc.models import PqcInspectionContent

from .execution_services import ProcessExecutionError
from .finished_receipt_services import register_finished_receipt
from .models import FinishedReceiptCategory, FinishedReceiptRegistration, ProcessExecutionResultAudit, ProcessSamplingItem


ROOT = '/api/v1/qc/finished-receipt/'
FINISHED = ProcessSamplingItem.InspectionType.FINISHED_RECEIPT


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


def registration(material, **overrides):
    return {'document_no': ' FG-01 ', 'line_no': '0001', 'lot_no': ' LOT-1 ',
            'material_id': material.pk, 'submitted_quantity': '2.5', 'unit': '件'} | overrides


class FinishedReceiptTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for key in ('register', 'sampling', 'inspection'):
            user = User.objects.create_user(username=f'finished-{key}')
            role = Role.objects.create(name=f'finished-{key}', code=f'finished-{key}')
            role.menus.add(Menu.objects.get(code=f'qc_finished_receipt_{key}'))
            user.roles.add(role)
            setattr(cls, key, user)
        cls.admin = User.objects.create_user(username='finished-admin', is_superuser=True)
        cls.material = Material.objects.create(code='FG-TEST', name='完工产品', spec='冻结规格')
        cls.disabled = Material.objects.create(code='FG-OFF', name='停用产品', status='DISABLED')
        cls.step = ProcessStep.objects.create(code='FINISH-STEP', name='末道')
        cls.method = CheckMethod.objects.create(code='FINISH-CM', name='目测')
        cls.process_category = InspectionCategory.objects.create(code='FINISHED_RECEIPT', name='完工入库检')
        cls.finished_category = InspectionCategory.objects.create(code='FINISH-ASSIGN', name='显式完工类别')
        cls.last_category = InspectionCategory.objects.create(code='FINISH-LAST', name='末件类别')
        call_command('assign_last_piece_category', cls.last_category.pk, apply=True, stdout=StringIO())
        for inspection_type in ('PROCESS', 'LAST_PIECE'):
            ProcessSamplingItem.objects.create(inspection_type=inspection_type, source_row_id='1',
                                               task_card_id='10', work_order_id='20', process_id='30')

    def post_registration(self, **overrides):
        return client_for(self.register).post(f'{ROOT}registrations/', registration(self.material, **overrides), format='json')

    def assign_finished(self):
        call_command('assign_finished_receipt_category', self.finished_category.pk, apply=True, stdout=StringIO())

    def test_registrations_are_authorized_validated_and_unique(self):
        registrar, sampler = client_for(self.register), client_for(self.sampling)
        url = f'{ROOT}registrations/'
        self.assertEqual(sampler.get(url).status_code, 403)
        self.assertEqual(sampler.post(url, registration(self.material), format='json').status_code, 403)
        self.assertEqual(registrar.get(f'{ROOT}sampling/').status_code, 403)
        matches = registrar.get(f'{url}materials/', {'search': 'FG-', 'pageSize': 1}).data['data']
        self.assertEqual(matches['records'], [{'id': self.material.pk, 'name': '完工产品', 'code': 'FG-TEST',
                                              'spec': '冻结规格', 'unit': 'Pcs'}])
        self.assertEqual(matches['total'], 1)
        for change in ({'material_id': self.disabled.pk}, {'submitted_quantity': '0'}, {'lot_no': ' '}, {'unit': ' '}):
            self.assertEqual(self.post_registration(**change).status_code, 400)
        response = self.post_registration()
        self.assertEqual(response.status_code, 201, response.data)
        row = response.data['data']
        self.assertEqual(row['source_label'], 'QMS 本地登记')
        self.assertEqual(row['inspection_type'], FINISHED)
        self.assertEqual((row['document_no'], row['line_no'], row['lot_no']), ('FG-01', '0001', 'LOT-1'))
        self.assertNotIn('task_card_id', row)
        self.assertNotIn('source_row_id', row)
        source = ProcessSamplingItem.objects.get(pk=row['id'])
        self.assertEqual((source.task_card_id, source.work_order_id, source.process_id), ('', '', ''))
        self.assertTrue(source.source_row_id.startswith('local:'))
        self.assertEqual(source.finished_receipt.registered_by_id, self.register.pk)
        duplicate = self.post_registration(document_no='FG-01', submitted_quantity='9')
        self.assertEqual(duplicate.status_code, 409, duplicate.data)
        self.assertEqual(duplicate.data['reason_code'], 'duplicate_registration')
        self.assertEqual(1, ProcessSamplingItem.objects.filter(inspection_type=FINISHED).count())
        self.assertEqual(self.post_registration(lot_no='LOT-2').status_code, 201)
        self.assertEqual(registrar.get(url, {'search': 'LOT-2'}).data['data']['total'], 1)
        self.assertEqual(registrar.delete(f'{url}{source.pk}/').status_code, 404)

    def test_internal_key_collision_retries_without_reusing_source(self):
        first, second = UUID(int=1), UUID(int=2)
        with patch('apps.qc_order.finished_receipt_services.uuid4', side_effect=[first, first, second]):
            first_result = self.post_registration()
            second_result = self.post_registration(lot_no='LOT-2')
        self.assertEqual(first_result.status_code, 201)
        self.assertEqual(second_result.status_code, 201)
        self.assertNotEqual(first_result.data['data']['id'], second_result.data['data']['id'])

    def test_category_requires_explicit_assignment_and_is_disjoint(self):
        api = client_for(self.admin)
        url = f'{ROOT}categories/'
        self.assertEqual(api.get(url).data['data']['total'], 0)
        call_command('assign_finished_receipt_category', self.finished_category.pk, stdout=StringIO())
        self.assertFalse(FinishedReceiptCategory.objects.exists())
        PqcInspectionContent.objects.create(
            code='PQC-UNASSIGNED', process_step=self.step, inspection_category=self.process_category,
            check_method=self.method, item_name='不能移作完工的停用内容', value_type='TEXT', standard='旧标准', is_active=False,
        )
        with self.assertRaisesMessage(CommandError, '已配置过程检验内容'):
            call_command('assign_finished_receipt_category', self.process_category.pk, apply=True, stdout=StringIO())
        self.assign_finished()
        options = {name: [r['id'] for r in api.get(f'/api/v1/qc/{name}/categories/').data['data']['records']]
                   for name in ('process', 'last-piece', 'finished-receipt')}
        self.assertEqual(options['finished-receipt'], [self.finished_category.pk])
        self.assertIn(self.process_category.pk, options['process'])
        self.assertNotIn(self.finished_category.pk, options['process'])
        self.assertNotIn(self.finished_category.pk, options['last-piece'])
        with self.assertRaisesMessage(CommandError, '已分配给末件检'):
            call_command('assign_finished_receipt_category', self.last_category.pk, apply=True, stdout=StringIO())
        with self.assertRaisesMessage(CommandError, '已分配给完工入库检'):
            call_command('assign_last_piece_category', self.finished_category.pk, apply=True, stdout=StringIO())

    def test_scope_frozen_registration_recording_and_ng(self):
        self.assign_finished()
        self.item = PqcInspectionContent.objects.create(
            code='PQC-FINISH-1', material=self.material, process_step=self.step, inspection_category=self.finished_category,
            check_method=self.method, item_name='表面外观', value_type='TEXT', standard='无划痕',
        )
        sampler, inspector, admin = (client_for(actor) for actor in (self.sampling, self.inspection, self.admin))
        pk = self.post_registration().data['data']['id']
        root = f'{ROOT}sampling/{pk}/'
        process_root = '/api/v1/qc/process/'
        last_root = '/api/v1/qc/last-piece/'
        process_pk = ProcessSamplingItem.objects.get(inspection_type='PROCESS').pk
        last_pk = ProcessSamplingItem.objects.get(inspection_type='LAST_PIECE').pk
        for api_root, foreign_pk in ((process_root, pk), (last_root, pk), (ROOT, process_pk), (ROOT, last_pk)):
            foreign = f'{api_root}sampling/{foreign_pk}/'
            self.assertEqual(admin.get(foreign).status_code, 404)
            for action in ('standard-preview', 'take'):
                self.assertEqual(admin.post(f'{foreign}{action}/', {}, format='json').status_code, 404)
        scope = dict(material_id=self.material.pk, process_step_id=self.step.pk, inspection_category_id=self.finished_category.pk)
        self.assertEqual(sampler.post(f'{root}standard-preview/', {'scope': scope | {'material_id': self.disabled.pk}},
                                      format='json').data['reason_code'], 'material_mismatch')
        self.assertEqual(sampler.post(f'{root}standard-preview/', {'scope': scope | {'material_id': None}},
                                      format='json').data['reason_code'], 'standard_unavailable')
        self.assertEqual(sampler.post(f'{root}standard-preview/', {'scope': scope | {'inspection_category_id': self.last_category.pk}},
                                      format='json').data['reason_code'], 'standard_unavailable')
        # 后续主数据改编码、名称和规格不影响登记留档及专用标准按产品 ID 确认。
        Material.objects.filter(pk=self.material.pk).update(code='FG-NEW', name='更新后名称', spec='更新后规格')
        plan = sampler.post(f'{root}standard-preview/', {'scope': scope}, format='json')
        self.assertEqual(plan.status_code, 200, plan.data)
        self.assertEqual(plan.data['data']['items'][0]['standard'], '无划痕')
        take = dict(scope=scope, fingerprint=plan.data['data']['fingerprint'], sample_count=2)
        PqcInspectionContent.objects.filter(pk=self.item.pk).update(standard='预览后变更的标准')
        self.assertEqual(sampler.post(f'{root}take/', take, format='json').data['reason_code'], 'stale_fingerprint')
        PqcInspectionContent.objects.filter(pk=self.item.pk).update(standard='无划痕')
        self.assertEqual(sampler.post(f'{root}take/', take | {'sample_count': '1.5'}, format='json').status_code, 400)
        self.assertEqual(sampler.post(f'{root}take/', take | {'sample_count': 3}, format='json').data['reason_code'],
                         'invalid_sample_quantity')
        self.assertEqual(sampler.post(f'{root}take/', take | {'submitted_quantity': '10'}, format='json').data['reason_code'],
                         'registered_quantity_immutable')
        response = sampler.post(f'{root}take/', take, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(sampler.post(f'{root}take/', take, format='json').data['reason_code'], 'source_already_taken')
        self.assertEqual(sampler.get(f'{ROOT}sampling/').data['data']['total'], 0)
        order_id = response.data['data']['id']
        order = f'{ROOT}inspections/{order_id}/'
        self.assertEqual(sampler.get(order).status_code, 403)
        self.assertEqual(inspector.post(f'{order}complete/', {}, format='json').data['reason_code'], 'incomplete_order')
        for other in (process_root, last_root):
            foreign = f'{other}inspections/{order_id}/'
            self.assertEqual(admin.get(foreign).status_code, 404)
            for action in ('record', 'complete'):
                self.assertEqual(admin.post(f'{foreign}{action}/', {}, format='json').status_code, 404)
        PqcInspectionContent.objects.filter(pk=self.item.pk).update(standard='修改后的标准')
        for number, result in ((1, 'OK'), (2, 'NG')):
            record = dict(sample_number=number, revision=0, results={str(self.item.pk): {'value': '外观结果', 'result': result}})
            self.assertEqual(inspector.post(f'{order}record/', record, format='json').status_code, 200)
        complete = inspector.post(f'{order}complete/', {}, format='json').data['data']
        self.assertEqual((complete['status'], complete['judgement'], complete['submitted_quantity'], complete['unit']),
                         ('COMPLETED', 'NG', '2.500000', '件'))
        self.assertEqual(complete['source']['product_spec'], '冻结规格')
        self.assertEqual(complete['standard_snapshot']['items'][0]['standard'], '无划痕')
        self.assertEqual(ProcessExecutionResultAudit.objects.filter(result__sample__order_id=order_id).count(), 2)
        self.assertEqual(inspector.post(f'{order}record/', record, format='json').data['reason_code'], 'order_completed')


@skipUnless(connection.vendor == 'postgresql', '并发事务只在 PostgreSQL 验证')
class FinishedReceiptConcurrencyTests(TransactionTestCase):
    def test_concurrent_duplicate_is_decided_by_unique_index_and_leaves_no_orphan(self):
        actor = User.objects.create_user(username='finished-race')
        materials = [Material.objects.create(code=f'FG-RACE-0{i}', name=f'完工并发产品{i}') for i in (1, 2)]
        barrier = Barrier(2)

        def write(material):
            close_old_connections()
            try:
                # 不同产品使两个请求不会被同一把产品行锁提前串行；业务去重不依赖产品。
                barrier.wait(timeout=10)
                row = register_finished_receipt(actor=actor, **registration(material))
                return row.pk
            except ProcessExecutionError as exc:
                return exc.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as threads:
            results = list(threads.map(write, materials))
        row = FinishedReceiptRegistration.objects.get()
        self.assertCountEqual(results, [row.pk, 'duplicate_registration'])
        self.assertEqual(list(ProcessSamplingItem.objects.filter(inspection_type=FINISHED).values_list('pk', flat=True)), [row.pk])
