from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from apps.core.models import Menu, Role
from apps.qc_config.models import CheckMethod, InspectionCategory, ProcessStep
from apps.qc_pqc.models import PqcInspectionContent
from .models import ProcessSamplingItem


class ProcessExecutionApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.source = ProcessSamplingItem.objects.create(
            inspection_type='PROCESS', source_row_id='80001', task_card_id='20', work_order_id='21', process_id='22',
            task_card_no='TEST-CARD-01', product_code='TEST-PRODUCT-01',
        )
        step = ProcessStep.objects.create(code='TEST-EXEC-STEP', name='验收工序')
        category = InspectionCategory.objects.create(code='ICT-QCO-API', name='验收执行类别')
        method = CheckMethod.objects.create(code='CM-QCO-API', name='验收执行方法')
        cls.scope = {'material_id': None, 'process_step_id': step.pk, 'inspection_category_id': category.pk}
        cls.item = PqcInspectionContent.objects.create(
            code='PQC-QCO-API', process_step=step, inspection_category=category, check_method=method,
            item_name='测量高度', value_type='NUMERIC', standard='按标准测量',
        )
        user = get_user_model()
        cls.sampler = user.objects.create(username='process-test-sampler')
        cls.inspector = user.objects.create(username='process-test-inspector')
        for actor, name, code in ((cls.sampler, '验收取样角色', 'qc_process_sampling'),
                                  (cls.inspector, '验收检验角色', 'qc_process_inspection')):
            role = Role.objects.create(name=name, code=f'test_{actor.pk}')
            role.menus.add(Menu.objects.get(code=code))
            actor.roles.add(role)

    def _client(self, user):
        api = APIClient()
        api.force_authenticate(user=user)
        return api

    def _source_route(self, action):
        return reverse(f'qc-process-sampling-{action}', args=[self.source.pk])

    def test_sample_then_record_and_complete_with_distinct_grants(self):
        sampler = self._client(self.sampler)
        inspector = self._client(self.inspector)
        preview_url = self._source_route('standard-preview')
        take_url = self._source_route('take')
        self.assertEqual(inspector.post(preview_url, {'scope': self.scope}, format='json').status_code, 403)
        pending = sampler.get(reverse('qc-process-sampling-list')).json()['data']
        self.assertEqual(pending['total'], 1)
        preview = sampler.post(preview_url, {'scope': self.scope}, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        plan = preview.json()['data']
        quantity = {'scope': self.scope, 'fingerprint': plan['fingerprint'],
                    'submitted_quantity': '3', 'unit': '件', 'sample_count': 2}
        self.assertEqual(sampler.post(take_url, quantity | {'sample_count': 4}, format='json').status_code, 400)
        created = sampler.post(take_url, quantity, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        self.assertEqual(sampler.post(take_url, quantity, format='json').status_code, 400)
        self.assertEqual(sampler.get(reverse('qc-process-sampling-list')).json()['data']['total'], 0)
        order = created.json()['data']['id']
        self.assertEqual(set(created.json()['data']), {'id'})
        detail = reverse('qc-process-inspection-detail', args=[order])
        record = reverse('qc-process-inspection-record', args=[order])
        complete = reverse('qc-process-inspection-complete', args=[order])
        self.assertEqual(sampler.get(detail).status_code, 403)
        self.assertEqual(sampler.post(complete, {}, format='json').status_code, 403)
        self.assertEqual(inspector.post(complete, {}, format='json').status_code, 400)
        result = {'sample_number': 1, 'revision': 0, 'results': {str(self.item.pk): {'value': '2.5', 'result': 'OK'}}}
        self.assertEqual(inspector.post(record, result, format='json').status_code, 200)
        stale = inspector.post(record, result | {'reason': '旧窗口'}, format='json')
        self.assertEqual(stale.status_code, 400)
        self.assertEqual(stale.json()['reason_code'], 'stale_sample_revision')
        last = {'sample_number': 2, 'revision': 0, 'results': {str(self.item.pk): {'value': '2.7', 'result': 'NG'}}}
        self.assertEqual(inspector.post(record, last, format='json').status_code, 200)
        closed = inspector.post(complete, {}, format='json')
        self.assertEqual(closed.status_code, 200, closed.data)
        self.assertEqual(closed.json()['data']['judgement'], 'NG')
        self.assertEqual(closed.json()['data']['status'], 'COMPLETED')
        self.assertEqual(inspector.post(record, result, format='json').status_code, 400)

    def test_operation_role_can_read_but_not_mutate_process_standard(self):
        sampler = self._client(self.sampler)
        for url in ('/api/v1/qc/pqc/contents/', '/api/v1/qc/config/categories/',
                    '/api/v1/qc/config/check-methods/', '/api/v1/qc/config/processes/'):
            self.assertEqual(sampler.get(url).status_code, 200, url)
            self.assertEqual(sampler.post(url, {}, format='json').status_code, 403, url)
        menu = Menu.objects.get(code='qc_pqc_config.contents')
        role = self.sampler.roles.get()
        role.menus.add(menu)
        detail = f'/api/v1/qc/pqc/contents/{self.item.pk}/'
        self.assertEqual(sampler.patch(detail, {'standard': '授权配置变更'}, format='json').status_code, 200)

    def test_process_preview_and_take_require_a_step(self):
        sampler = self._client(self.sampler)
        for empty in ({}, {'process_step_id': None}):
            scope = {key: value for key, value in self.scope.items() if key != 'process_step_id'} | empty
            for action, extra in (
                ('standard-preview', {}),
                ('take', {'fingerprint': 'a' * 64, 'submitted_quantity': '1', 'unit': '件', 'sample_count': 1}),
            ):
                missing = sampler.post(self._source_route(action), {'scope': scope, **extra}, format='json')
                self.assertEqual(missing.status_code, 400, missing.data)
                self.assertEqual(missing.data['reason_code'], 'invalid_scope')

    def test_rejects_preview_that_changed_before_confirmation(self):
        sampler = self._client(self.sampler)
        preview = sampler.post(self._source_route('standard-preview'), {'scope': self.scope}, format='json').json()['data']
        PqcInspectionContent.objects.filter(pk=self.item.pk).update(standard='调整判定标准')
        response = sampler.post(self._source_route('take'), {
            'scope': self.scope, 'fingerprint': preview['fingerprint'], 'submitted_quantity': '1',
            'unit': '件', 'sample_count': 1,
        }, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertEqual(sampler.get(reverse('qc-process-sampling-list')).json()['data']['total'], 1)
