"""仅保存出站配置、来料检验结单和历史监控的回归测试。"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APIClient

from apps.core.models import Menu, Role
from apps.iqc_execution.models import IncomingInspection, InspectionAudit, InspectionMethod, InspectionSample, PurchaseArrival
from apps.iqc_execution.services import complete_inspection
from apps.masterdata.models import Material

from .models import InboundLog, OutboundConfig, OutboundEvent, OutboundReceipt, Outbox


@override_settings(ROOT_URLCONF='apps.integration.outbound_urls')
class OutboundConfigTests(TestCase):
    def setUp(self):
        self.actor = get_user_model().objects.create_user(username='iqc-agent')
        self.material = Material.objects.create(code='MAT-TEST', name='测试物料')
        self.client = APIClient()
        self.client.force_authenticate(self.actor)
        self.list_url = reverse('integration-outbound-configs')
        self.monitor_url = reverse('integration-monitor')
        self.options_url = reverse('integration-outbound-options')
        self.input = {'target_system': 'mes', 'target_url': 'https://example.test/qc/receive',
                      'field_mapping': {'docNo': 'inspection_no', 'judge': 'result', 'qty': 'received_qty'}}

    def _authorize(self):
        menu, _ = Menu.objects.get_or_create(code='sys.integration', defaults={'name': '系统集成'})
        role = Role.objects.create(code='INTEGRATION_QA', name='集成验证')
        role.menus.add(menu)
        self.actor.roles.add(role)
        return role

    def _inspection(self, result='NG', number='IQC-TEST'):
        arrival = PurchaseArrival.objects.create(po_number='PO-TEST', material=self.material, supplier_code='SUP-TEST',
                                                 received_qty=7, received_at=timezone.now(), created_by=self.actor,
                                                 external_id=f'secret-external-id-{number}')
        doc = IncomingInspection.objects.create(arrival=arrival, number=number, sampled_by=self.actor,
                                                 sampled_at=timezone.now())
        method = InspectionMethod.objects.create(inspection=doc, method_name='外观', sample_count=1)
        InspectionSample.objects.create(method=method, number=1, result=result)
        return doc

    def _config(self, **overrides):
        return OutboundConfig.objects.create(**({'target_system': 'MES', 'target_url': self.input['target_url'],
                                                 'field_mapping': self.input['field_mapping'], 'is_active': True} | overrides))

    def test_config_access_defaults_and_disable(self):
        self.assertEqual(self.client.get(self.monitor_url).status_code, 403)
        self.assertEqual(self.client.get(self.options_url).status_code, 403)
        self.assertEqual(self.client.post(self.list_url, self.input, format='json').status_code, 403)
        role = self._authorize()
        options = self.client.get(self.options_url).data['data']
        self.assertEqual(set(options), {'event_types', 'source_fields'})
        self.assertEqual([row['value'] for row in options['event_types']], ['IQC_COMPLETED'])
        self.assertNotIn('external_id', [row['value'] for row in options['source_fields']])
        response = self.client.post(self.list_url, self.input, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data['data']
        self.assertEqual(data['target_system'], 'MES')
        self.assertNotIn('simulation_result', data)
        self.assertFalse(data['is_active'])
        self.assertEqual(self.client.post(self.list_url, self.input | {'target_system': 'MES'}, format='json').status_code, 400)
        detail_url = reverse('integration-outbound-config-detail', args=[data['id']])
        self.assertEqual(self.client.patch(detail_url, {'simulation_result': 'FAILURE'}, format='json').status_code, 400)
        edited = self.client.patch(detail_url, {'target_url': 'https://example.test/new', 'is_active': True}, format='json')
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data['data']['target_url'], 'https://example.test/new')
        self.assertTrue(edited.data['data']['is_active'])
        self.assertNotIn('simulation_result', edited.data['data'])
        self.assertFalse(self.client.patch(detail_url, {'is_active': False}, format='json').data['data']['is_active'])
        self.assertEqual(self.client.delete(detail_url).status_code, 405)
        page = self.client.get(self.list_url, {'pageSize': 1}).data['data']
        self.assertEqual((page['total'], page['current'], page['pageSize']), (1, 1, 1))
        self.assertNotIn('simulation_result', page['records'][0])
        self.assertFalse(OutboundEvent.objects.exists())
        self.assertFalse(OutboundReceipt.objects.exists())
        self.assertFalse(Outbox.objects.exists())
        role.is_active = False
        role.save()
        self.assertEqual(self.client.get(self.list_url).status_code, 403)

    def test_config_rejects_credentials_unsupported_options_and_unsafe_mapping(self):
        self._authorize()
        invalid = [
            {'target_url': 'https://user:secret@example.test/push'},
            {'target_url': 'https://example.test/push?token=secret'},
            {'target_url': 'https://example.test/push#secret'},
            {'target_url': 'https://example.test/push?'},
            {'target_url': 'https://example.test/%40secret'},
            {'target_url': 'https://example.test/push\x00'},
            {'target_url': 'ftp://example.test/push'},
            {'target_url': 'https://example.test:99999/push'},
            {'headers': {'Authorization': 'secret'}},
            {'event_type': 'SHIPMENT_COMPLETED'},
            {'simulation_result': 'SUCCESS'}, {'simulation_results': ['SUCCESS', 'FAILURE']},
            {'field_mapping': {}}, {'field_mapping': ['result']},
            {'field_mapping': {'__proto__': 'result'}},
            {'field_mapping': {'other': 'arrival.external_id'}},
            {'field_mapping': {'other': ['result']}},
        ]
        for invalid_fields in invalid:
            with self.subTest(invalid_fields=invalid_fields):
                response = self.client.post(self.list_url, self.input | invalid_fields, format='json')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertNotIn('secret', str(response.data))
        self.assertFalse(OutboundConfig.objects.exists())

    def test_iqc_completion_creates_no_outbound_records_with_active_configs(self):
        self._config()
        self._config(target_system='ERP', simulation_result='FAILURE')
        self._config(target_system='DISABLED', is_active=False)
        for result in ('OK', 'NG'):
            with self.subTest(result=result):
                doc = self._inspection(result=result, number=f'IQC-{result}')
                with patch('socket.socket.connect', side_effect=AssertionError('不得发起网络连接')), \
                        patch('socket.getaddrinfo', side_effect=AssertionError('不得解析 DNS')):
                    complete_inspection(doc.pk, self.actor)
                    with self.assertRaises(ValidationError):
                        complete_inspection(doc.pk, self.actor)
                doc.refresh_from_db()
                self.assertEqual(doc.status, result)
                self.assertIsNotNone(doc.completed_at)
                self.assertEqual(InspectionAudit.objects.filter(inspection=doc, action='COMPLETE').count(), 1)
        self.assertFalse(OutboundEvent.objects.exists())
        self.assertFalse(OutboundReceipt.objects.exists())
        self.assertFalse(Outbox.objects.exists())

    def test_incomplete_and_rolled_back_inspections(self):
        pending = self._inspection(result='', number='IQC-PENDING')
        with self.assertRaises(ValidationError):
            complete_inspection(pending.pk, self.actor)
        doc = self._inspection(number='IQC-ROLLBACK')
        with self.assertRaises(RuntimeError), transaction.atomic():
            complete_inspection(doc.pk, self.actor)
            raise RuntimeError('模拟外层数据库事务失败')
        doc.refresh_from_db()
        self.assertEqual(doc.status, 'PENDING')
        self.assertIsNone(doc.completed_at)
        self.assertFalse(InspectionAudit.objects.filter(inspection=doc).exists())
        self.assertFalse(OutboundEvent.objects.exists())
        self.assertFalse(OutboundReceipt.objects.exists())

    def test_monitor_unions_and_filters_historical_receipts_read_only(self):
        self._authorize()
        config = self._config()
        event = OutboundEvent.objects.create(event_type='IQC_COMPLETED', source_id=1, source_no='IQC-TEST')
        receipt = OutboundReceipt.objects.create(
            event=event, config=config, target_system=config.target_system, target_url=config.target_url,
            status='SIMULATED_SUCCESS', payload={'docNo': 'IQC-TEST'},
            receipt={'simulated': True, 'accepted': True, 'code': 'SIMULATED_ACCEPTED'},
        )
        detail_url = reverse('integration-outbound-config-detail', args=[config.pk])
        self.assertEqual(self.client.patch(detail_url, {'target_url': 'https://example.test/new'}, format='json').status_code, 200)
        self.assertEqual(self.client.post(self.monitor_url, {}, format='json').status_code, 405)
        self.assertEqual(self.client.patch(self.monitor_url, {}, format='json').status_code, 405)
        receipt.refresh_from_db()
        self.assertEqual(receipt.target_url, self.input['target_url'])
        InboundLog.objects.create(request_id='hidden-request-reference', inspection_type='IQC_PURCHASE_ARRIVAL',
                                  source_no='safe-inbound-ref', raw_payload={'password': 'never-return-this'}, result_code=422)
        InboundLog.objects.create(request_id='explained-request-reference', inspection_type='IQC_PURCHASE_ARRIVAL',
                                  source_no='explained-inbound-ref', result_code=400,
                                  raw_payload={'source_system': 'mes', 'error_code': 'invalid_payload',
                                               'error_detail': '请求字段未通过校验。（received_qty：不能小于 0）'})
        InboundLog.objects.create(request_id='old-receipt', inspection_type='OTHER', source_no='old', raw_payload={})
        page = self.client.get(self.monitor_url, {'pageSize': 2, 'search': 'inbound-ref'}).data['data']
        self.assertEqual((page['total'], page['current'], page['pageSize']), (2, 1, 2))
        self.assertEqual([row['direction'] for row in page['records']], ['INBOUND', 'INBOUND'])
        newest, failed = page['records']
        self.assertEqual((newest['status'], newest['source_no']), ('FAILED', 'explained-inbound-ref'))
        self.assertEqual(newest['error'], '请求字段未通过校验。（received_qty：不能小于 0）')
        self.assertEqual((failed['system'], failed['status'], failed['source_no']), ('mes', 'FAILED', 'safe-inbound-ref'))
        # 历史失败没有安全说明时为空，不伪造原因。
        self.assertFalse(failed['error'])
        self.assertIsNone(failed['payload'])
        self.assertIsNone(failed['receipt'])
        self.assertNotIn('never-return-this', str(page))
        self.assertNotIn('hidden-request-reference', str(page))
        # 唯一一条出站回执可正常检索，业务引用被选中时也能看清成功摘要。
        success = self.client.get(self.monitor_url, {'direction': 'OUTBOUND'}).data['data']['records'][0]
        self.assertEqual((success['direction'], success['event_type'], success['system']), ('OUTBOUND', 'IQC_COMPLETED', 'MES'))
        self.assertTrue(success['receipt']['accepted'])
        self.assertFalse(success['error'])
        self.assertEqual(self.client.get(self.monitor_url, {'pageSize': 2}).data['data']['total'], 4)
        self.assertEqual(self.client.get(self.monitor_url, {'direction': 'INBOUND', 'status': 'FAILED'}).data['data']['total'], 2)
        self.assertEqual(self.client.get(self.monitor_url, {'status': 'SIMULATED_SUCCESS', 'search': 'iqc-test'}).data['data']['total'], 1)
        self.assertEqual(self.client.get(self.monitor_url, {'direction': 'OUTBOUND', 'status': 'RECEIVED'}).data['data']['total'], 0)
        self.assertEqual(self.client.get(self.monitor_url, {'status': 'BAD'}).status_code, 400)
