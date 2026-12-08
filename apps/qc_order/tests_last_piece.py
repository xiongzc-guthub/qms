"""末件检全流程及两种检验的访问隔离；只在测试库中操作。"""
import json
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Menu, Role, User
from apps.qc_config.models import CheckMethod, InspectionCategory, ProcessStep
from apps.qc_pqc.models import PqcInspectionContent

from .execution_services import (
    ProcessExecutionError, complete_process_execution, create_process_execution,
    preview_process_execution, record_process_sample,
)
from .models import LastPieceCategory, ProcessExecutionOrder, ProcessExecutionResultAudit, ProcessSamplingItem
from .process_standards import ProcessStandardScope
from .tests import mes_row


PROCESS = ProcessSamplingItem.InspectionType.PROCESS
LAST = ProcessSamplingItem.InspectionType.LAST_PIECE
API = '/api/v1/qc/'


class LastPieceImportTests(TestCase):
    def test_typed_imports_allow_same_mes_id_but_never_mix_types_or_overwrite(self):
        with TemporaryDirectory() as directory:
            path = Path(directory, 'pending.json')
            path.write_text(json.dumps({'records': [mes_row(qualityType=9, productName='last')]}), encoding='utf8')
            with self.assertNumQueries(0):
                call_command('import_last_piece_sampling', str(path), stdout=StringIO())
            with self.assertRaises(CommandError):
                call_command('import_process_sampling', str(path), apply=True, stdout=StringIO())
            self.assertFalse(ProcessSamplingItem.objects.exists())
            for _ in range(2):
                call_command('import_last_piece_sampling', str(path), apply=True, stdout=StringIO())
            path.write_text(json.dumps({'records': [mes_row(qualityType=9, id=902), mes_row()]}), encoding='utf8')
            with self.assertRaisesMessage(CommandError, '第 2 条'):
                call_command('import_last_piece_sampling', str(path), apply=True, stdout=StringIO())
            path.write_text(json.dumps({'records': [mes_row(productName='process')]}), encoding='utf8')
            call_command('import_process_sampling', str(path), apply=True, stdout=StringIO())
        records = ProcessSamplingItem.objects.filter(source_row_id='901')
        self.assertEqual(dict(records.values_list('inspection_type', 'product_name')), {LAST: 'last', PROCESS: 'process'})
        self.assertEqual(ProcessSamplingItem.objects.count(), 2)


class LastPieceExecutionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.sampler = cls.user_with_menu('last-sampler', 'qc_last_piece_sampling')
        cls.inspector = cls.user_with_menu('last-inspector', 'qc_last_piece_inspection')
        cls.process_sampler = cls.user_with_menu('process-sampler', 'qc_process_sampling')
        cls.process_inspector = cls.user_with_menu('process-inspector', 'qc_process_inspection')
        cls.admin = User.objects.create_user(username='last-test-admin', is_superuser=True)
        cls.last = cls.make_source(LAST)
        cls.process = cls.make_source(PROCESS)
        step = ProcessStep.objects.create(code='STEP-END', name='末道工序')
        method = CheckMethod.objects.create(code='CM-QCO-LAST', name='本地测量')
        # 名称故意颠倒：归属只认数据库显式分配，不认名称或编码。
        cls.default_category = InspectionCategory.objects.create(name='末件检', code='LAST_PIECE')
        cls.last_category = InspectionCategory.objects.create(name='专用类别', code='ASSIGNED')
        call_command('assign_last_piece_category', cls.last_category.pk, apply=True, stdout=StringIO())
        cls.inactive = InspectionCategory.objects.create(name='停用类别', code='ICT-LAST-INACTIVE', is_active=False)
        LastPieceCategory.objects.create(inspection_category=cls.inactive)
        cls.last_item = PqcInspectionContent.objects.create(
            code='PQC-QCO-LAST', process_step=step, inspection_category=cls.last_category, check_method=method,
            item_name='测量直径', value_type='NUMERIC', standard='检验员明确判定',
        )
        PqcInspectionContent.objects.create(
            code='PQC-QCO-PROCESS', process_step=step, inspection_category=cls.default_category, check_method=method,
            item_name='过程外观', value_type='TEXT', standard='目检',
        )
        cls.last_scope = dict(material_id=None, process_step_id=step.pk, inspection_category_id=cls.last_category.pk)
        cls.process_scope = cls.last_scope | {'inspection_category_id': cls.default_category.pk}

    @classmethod
    def user_with_menu(cls, username, code):
        actor = User.objects.create_user(username=username)
        role = Role.objects.create(name=username, code=username)
        role.menus.add(Menu.objects.get(code=code))
        actor.roles.add(role)
        return actor

    @classmethod
    def make_source(cls, inspection_type):
        return ProcessSamplingItem.objects.create(
            inspection_type=inspection_type, source_row_id='901', task_card_id='1', work_order_id='2', process_id='3',
        )

    def client_for(self, actor):
        client = APIClient()
        client.force_authenticate(user=actor)
        return client

    def start(self, client, route_type, source, scope):
        route = f'{API}{route_type}/sampling/{source.pk}/'
        preview = client.post(f'{route}standard-preview/', {'scope': scope}, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        payload = dict(scope=scope, fingerprint=preview.data['data']['fingerprint'],
                       submitted_quantity='2.5', unit='件', sample_count=2)
        result = client.post(f'{route}take/', payload, format='json')
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(set(result.data['data']), {'id'})
        self.assertEqual(client.post(f'{route}take/', payload, format='json').status_code, 400)
        return result.data['data']['id']

    def test_last_piece_can_take_without_step_using_only_null_standard(self):
        no_step = PqcInspectionContent.objects.create(
            code='PQC-QCO-LAST-NO-STEP', inspection_category=self.last_category, check_method=self.last_item.check_method,
            item_name=self.last_item.item_name, value_type='TEXT', standard='无工序末件标准',
        )
        sampler = self.client_for(self.sampler)
        scope = {key: value for key, value in self.last_scope.items() if key != 'process_step_id'}
        order_id = self.start(sampler, 'last-piece', self.last, scope)
        snapshot = ProcessExecutionOrder.objects.get(pk=order_id).standard_snapshot
        self.assertIsNone(snapshot['scope']['process_step_id'])
        self.assertEqual([item['id'] for item in snapshot['items']], [no_step.pk])

    def test_categories_are_read_only_mutually_exclusive_and_require_the_correct_sampling_menu(self):
        sampler = self.client_for(self.sampler)
        process_sampler = self.client_for(self.process_sampler)
        last_url = f'{API}last-piece/categories/'
        process_url = f'{API}process/categories/'
        self.assertEqual(sampler.get(process_url).status_code, 403)
        self.assertEqual(process_sampler.get(last_url).status_code, 403)
        self.assertEqual(self.client_for(self.inspector).get(last_url).status_code, 403)
        self.assertEqual(sampler.post(last_url, {}, format='json').status_code, 405)
        options = sampler.get(last_url).data['data']
        self.assertEqual(options['records'], [{'id': self.last_category.pk, 'name': '专用类别', 'code': 'ASSIGNED'}])
        process_ids = [r['id'] for r in process_sampler.get(process_url).data['data']['records']]
        self.assertIn(self.default_category.pk, process_ids)
        self.assertNotIn(self.last_category.pk, process_ids)
        self.assertNotIn(self.inactive.pk, process_ids)
        for user, route_type, source, wrong_scope in (
            (sampler, 'last-piece', self.last, self.process_scope),
            (process_sampler, 'process', self.process, self.last_scope),
        ):
            route = f'{API}{route_type}/sampling/{source.pk}/'
            preview = user.post(f'{route}standard-preview/', {'scope': wrong_scope}, format='json')
            self.assertEqual(preview.status_code, 400, preview.data)
            self.assertEqual(preview.data['reason_code'], 'standard_unavailable')
            take = user.post(f'{route}take/', dict(scope=wrong_scope, fingerprint='a' * 64,
                                                 submitted_quantity='1', unit='件', sample_count=1), format='json')
            self.assertEqual(take.status_code, 400, take.data)
            self.assertEqual(take.data['reason_code'], 'stale_fingerprint')
        self.assertFalse(ProcessExecutionOrder.objects.exists())

    def test_even_superuser_cannot_cross_queue_types_by_pk_or_action(self):
        api = self.client_for(self.admin)
        for route_type, own, foreign in (('last-piece', self.last, self.process), ('process', self.process, self.last)):
            root = f'{API}{route_type}/sampling/'
            self.assertEqual([entry['id'] for entry in api.get(root).data['data']['records']], [own.pk])
            for tail in ('', 'standard-preview/', 'take/'):
                response = api.post(f'{root}{foreign.pk}/{tail}', {}, format='json') if tail else api.get(f'{root}{foreign.pk}/')
                self.assertEqual(response.status_code, 404, response.data)
        last = self.start(api, 'last-piece', self.last, self.last_scope)
        process = self.start(api, 'process', self.process, self.process_scope)
        for route_type, own, foreign in (('last-piece', last, process), ('process', process, last)):
            root = f'{API}{route_type}/inspections/'
            self.assertEqual([entry['id'] for entry in api.get(root).data['data']['records']], [own])
            self.assertEqual(api.get(f'{root}{foreign}/').status_code, 404)
            for action in ('record', 'complete'):
                self.assertEqual(api.post(f'{root}{foreign}/{action}/', {}, format='json').status_code, 404)

    def test_last_piece_quantities_ng_aggregation_revision_and_finish(self):
        sampler = self.client_for(self.sampler)
        inspector = self.client_for(self.inspector)
        process_sampler = self.client_for(self.process_sampler)
        process_inspector = self.client_for(self.process_inspector)
        root = f'{API}last-piece/'
        source = f'{root}sampling/{self.last.pk}/'
        self.assertEqual(process_sampler.get(source).status_code, 403)
        self.assertEqual(inspector.post(f'{source}standard-preview/', {'scope': self.last_scope}, format='json').status_code, 403)
        plan = sampler.post(f'{source}standard-preview/', {'scope': self.last_scope}, format='json').data['data']
        bad = dict(scope=self.last_scope, fingerprint=plan['fingerprint'], submitted_quantity='1.5', unit='件', sample_count=2)
        self.assertEqual(sampler.post(f'{source}take/', bad, format='json').data['reason_code'], 'invalid_sample_quantity')
        pk = self.start(sampler, 'last-piece', self.last, self.last_scope)
        self.assertEqual(sampler.get(f'{root}sampling/').data['data']['total'], 0)
        order = f'{root}inspections/{pk}/'
        self.assertEqual(process_inspector.get(order).status_code, 403)
        self.assertEqual(sampler.get(order).status_code, 403)
        self.assertEqual(inspector.post(f'{order}complete/', {}, format='json').data['reason_code'], 'incomplete_order')
        data = {'sample_number': 1, 'revision': 0, 'results': {str(self.last_item.pk): {'value': '1.5', 'result': 'OK'}}}
        self.assertEqual(inspector.post(f'{order}record/', data, format='json').status_code, 200)
        self.assertEqual(inspector.post(f'{order}record/', data, format='json').data['reason_code'], 'stale_sample_revision')
        ng = {str(self.last_item.pk): {'value': '1.9', 'result': 'NG'}}
        self.assertEqual(inspector.post(f'{order}record/', data | {'sample_number': 2, 'results': ng}, format='json').status_code, 200)
        complete = inspector.post(f'{order}complete/', {}, format='json')
        self.assertEqual(complete.status_code, 200, complete.data)
        self.assertEqual((complete.data['data']['status'], complete.data['data']['judgement']), ('COMPLETED', 'NG'))
        self.assertEqual(inspector.post(f'{order}record/', data, format='json').data['reason_code'], 'order_completed')
        self.assertEqual(ProcessExecutionResultAudit.objects.filter(result__sample__order_id=pk).count(), 2)

    def test_service_calls_are_also_type_scoped(self):
        scope = ProcessStandardScope(**self.last_scope)
        plan = preview_process_execution(inspection_type=LAST, source_id=self.last.pk, scope=scope)
        params = dict(source_id=self.last.pk, scope=scope, fingerprint=plan['fingerprint'],
                      submitted_quantity=2, sample_quantity=1, unit='件', actor=self.sampler)
        for action in (preview_process_execution, create_process_execution):
            inputs = dict(source_id=self.last.pk, scope=scope) if action == preview_process_execution else params
            with self.assertRaises(ProcessExecutionError) as wrong_source:
                action(inspection_type=PROCESS, **inputs)
            self.assertEqual(wrong_source.exception.code, 'source_not_found')
        order = create_process_execution(inspection_type=LAST, **params)
        for action in (record_process_sample, complete_process_execution):
            payload = dict(sample_number=1, results=[], revision=0) if action == record_process_sample else {}
            with self.assertRaises(ProcessExecutionError) as wrong_order:
                action(inspection_type=PROCESS, order_id=order.pk, actor=self.inspector, **payload)
            self.assertEqual(wrong_order.exception.code, 'order_not_found')
        self.assertEqual(order.samples.get().revision, 0)

    def test_process_preview_cannot_be_reused_after_category_assignment(self):
        scope = ProcessStandardScope(**self.process_scope)
        old_digest = preview_process_execution(inspection_type=PROCESS, source_id=self.process.pk, scope=scope)['fingerprint']
        call_command('assign_last_piece_category', self.default_category.pk, apply=True, stdout=StringIO())
        for source, inspection_type in ((self.process, PROCESS), (self.last, LAST)):
            with self.assertRaises(ProcessExecutionError) as rejected:
                create_process_execution(
                    inspection_type=inspection_type, source_id=source.pk, scope=scope, fingerprint=old_digest,
                    submitted_quantity=1, sample_quantity=1, unit='件', actor=self.sampler,
                )
            self.assertEqual(rejected.exception.code, 'stale_fingerprint')
        self.assertFalse(ProcessExecutionOrder.objects.exists())

    def test_assignment_requires_explicit_apply_and_does_not_steal_process_category(self):
        api = self.client_for(self.process_sampler)
        self.start(api, 'process', self.process, self.process_scope)
        with self.assertRaisesMessage(CommandError, '已被过程检执行单引用'):
            call_command('assign_last_piece_category', self.default_category.pk, apply=True, stdout=StringIO())
        self.assertFalse(LastPieceCategory.objects.filter(pk=self.default_category.pk).exists())
        eligible = InspectionCategory.objects.create(name='新末件类别', code='ICT-LAST-NEW')
        call_command('assign_last_piece_category', eligible.pk, stdout=StringIO())
        self.assertFalse(LastPieceCategory.objects.filter(pk=eligible.pk).exists())
        for _ in range(2):
            call_command('assign_last_piece_category', eligible.pk, apply=True, stdout=StringIO())
        self.assertEqual(LastPieceCategory.objects.filter(pk=eligible.pk).count(), 1)
