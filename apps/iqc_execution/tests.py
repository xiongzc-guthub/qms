from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory
from apps.qc_iqc.models import IqcContent, IqcContentGroup, IqcSamplingRatio
from .models import IncomingInspection


class IncomingFlowTests(TestCase):
    def setUp(self):
        self.base = '/api/v1/qc/incoming/'
        self.client = APIClient()
        self.admin = get_user_model().objects.create_superuser(username='incoming-admin', password='test')
        self.client.force_authenticate(self.admin)
        self.mat = Material.objects.create(name='物料', code='EXEC-M01', material_type='RAW')
        cat = InspectionCategory.objects.create(name='来料', code='EXEC-C01')
        self.points = []
        for index, name in enumerate(['目视', '尺寸'], 1):
            method = CheckMethod.objects.create(name=name, code=f'EXEC-METHOD{index}')
            group = IqcContentGroup.objects.create(category=cat, check_method=method, code=f'EXEC-G{index}')
            self.points.append(IqcContent.objects.create(group=group, code=f'EXEC-ITEM{index}', item_name=name,
                                                        value_type='NUMERIC', lower_limit=1, upper_limit=5))
        IqcSamplingRatio.objects.create(category=cat, ratio_percent='10', code='EXEC-RATE')

    def test_two_methods_samples_snapshot_and_audit(self):
        arrival = self.client.post(self.base + 'arrivals/', {'po_number': 'QA-PO', 'material': self.mat.pk,
                             'supplier_code': 'SUP-001', 'received_qty': 11, 'received_at': timezone.now()}, format='json')
        self.assertEqual(arrival.status_code, 201, arrival.data)
        url = f"{self.base}arrivals/{arrival.data['data']['id']}/sampling/"
        methods = self.client.get(url).data['data']['methods']
        self.assertEqual([m['suggested_count'] for m in methods], [2, 2])
        payload = {'methods': [{'id': m['id'], 'sample_count': 1} for m in methods]}
        sampled = self.client.post(url, payload, format='json')
        self.assertEqual(sampled.status_code, 201, sampled.data)
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 400)
        doc = f"{self.base}inspections/{sampled.data['data']['id']}/"
        self.assertEqual(self.client.post(doc + 'complete/', {}, format='json').status_code, 400)
        self.points[0].item_name = '后续改名'
        self.points[0].save(update_fields=['item_name'])
        methods = self.client.get(doc).data['data']['methods']
        self.assertEqual(len(methods), 2)
        for i, m in enumerate(methods):
            self.assertNotEqual(m['items'][0]['name'], '后续改名')
            entry = doc + f"samples/{m['samples'][0]['id']}/"
            values = {'results': {str(m['items'][0]['id']): {'value': '3' if i else '5.1', 'result': 'OK'}}}
            response = self.client.put(entry, values, format='json')
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data['data']['methods'][i]['result'], 'OK' if i else 'NG')
            if i:
                values['results'][str(m['items'][0]['id'])]['value'] = '4'
                self.assertEqual(self.client.put(entry, values, format='json').status_code, 400)
                values['reason'] = '复核录入'
                self.assertEqual(self.client.put(entry, values, format='json').status_code, 200)
        finished = self.client.post(doc + 'complete/', {}, format='json')
        self.assertEqual(finished.data['data']['status'], 'NG')
        self.assertEqual(self.client.put(entry, values, format='json').status_code, 400)
        actual = IncomingInspection.objects.get()
        self.assertEqual(actual.audit.count(), 5)
        self.assertTrue(actual.audit.filter(reason='复核录入').exists())
        self.assertEqual(self.client.get(self.base + 'inspections/').data['data']['total'], 0)
        self.assertEqual(self.client.get(self.base + 'inspections/?include_completed=true').data['data']['total'], 1)

    def test_external_arrival_adapter_is_idempotent(self):
        from .inbound import import_purchase_arrival
        payload = {'po_number': 'EXT-001', 'supplier_code': 'EXT-SUP', 'received_qty': 11, 'received_at': timezone.now()}
        def receive(values):
            return import_purchase_arrival(source_system='erp', external_id='row-1', material_code=self.mat.code,
                                           payload=values, actor=self.admin)
        first, created = receive(payload)
        self.assertTrue(created)
        again, created = receive({**payload, 'received_qty': 999})
        self.assertFalse(created)
        self.assertEqual((again.pk, again.received_qty), (first.pk, 11))

    def test_requires_granted_role(self):
        user = get_user_model().objects.create_user(username='no-incoming')
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(self.base + 'inspections/').status_code, 403)
        self.assertEqual(self.client.post('/api/v1/roles/', {}, format='json').status_code, 403)
