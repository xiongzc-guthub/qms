from django.contrib.auth import get_user_model
from django.test import TestCase
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import Menu, Role
from apps.masterdata.models import Material, Supplier
from apps.qc_config.models import CheckMethod, InspectionCategory
from apps.qc_iqc.models import IqcContent, IqcContentGroup, IqcSamplingRatio
from .models import IncomingInspection, PurchaseArrival


class IncomingFlowTests(TestCase):
    def setUp(self):
        self.base = '/api/v1/qc/incoming/'
        self.client = APIClient()
        self.admin = get_user_model().objects.create_superuser(username='incoming-admin', password='test')
        self.client.force_authenticate(self.admin)
        self.mat = Material.objects.create(name='物料', code='EXEC-M01', material_type='RAW')
        self.supplier = Supplier.objects.create(code='SUP-001', name='精密器材')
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
                             'supplier_code': self.supplier.code, 'received_qty': 11, 'received_at': timezone.now()}, format='json')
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
            values = {'results': {str(m['items'][0]['id']): {'value': '3' if i else '5.1'}}}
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

    def _start_recording(self, point):
        IqcContentGroup.objects.exclude(pk=point.group_id).update(is_required=False)
        arrival = PurchaseArrival.objects.create(
            po_number='QA-POINTS', material=self.mat, supplier_code=self.supplier.code,
            supplier_name=self.supplier.name, received_qty=1, received_at=timezone.now(), created_by=self.admin,
        )
        response = self.client.post(f'{self.base}arrivals/{arrival.pk}/sampling/', {
            'methods': [{'id': point.group.check_method_id, 'sample_count': 1}],
        }, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        doc = IncomingInspection.objects.get(pk=response.data['data']['id'])
        sample = doc.methods.get().samples.get()
        doc_url = f'{self.base}inspections/{doc.pk}/'
        return sample, doc_url, f'{doc_url}samples/{sample.pk}/'

    def test_numeric_uses_frozen_inclusive_limits_and_ignores_manual_override(self):
        point = self.points[0]
        sample, _, url = self._start_recording(point)
        point.upper_limit = 2
        point.save(update_fields=['upper_limit'])
        key = str(point.pk)
        for value, supplied, expected in [
            ('1', None, 'OK'), ('5', 'NG', 'OK'), ('5.000001', 'OK', 'NG'), ('0.999999', None, 'NG'),
        ]:
            with self.subTest(value=value, supplied=supplied):
                row = {'value': value}
                if supplied:
                    row['result'] = supplied
                response = self.client.put(url, {'results': {key: row}, 'reason': '复测'}, format='json')
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data['data']['methods'][0]['samples'][0]['results'][key],
                                 {'value': value, 'result': expected})
                sample.refresh_from_db()
                self.assertEqual(sample.result, expected)
        for row in ({'result': 'OK'}, {'value': 'NaN'}, {'value': 'Infinity'}, {'value': '0.0000001'},
                    {'value': '10000000000000'}, {'value': 'abc'}, {'value': '   '}):
            with self.subTest(row=row):
                response = self.client.put(url, {'results': {key: row}, 'reason': '复测'}, format='json')
                self.assertEqual(response.status_code, 400, response.data)
        sample.refresh_from_db()
        self.assertEqual(sample.results[key], {'value': '0.999999', 'result': 'NG'})

    def test_stale_preview_does_not_consume_arrival(self):
        point = self.points[0]
        IqcContentGroup.objects.exclude(pk=point.group_id).update(is_required=False)
        arrival = PurchaseArrival.objects.create(
            po_number='QA-STALE-PLAN', material=self.mat, supplier_code=self.supplier.code,
            supplier_name=self.supplier.name, received_qty=11, received_at=timezone.now(), created_by=self.admin,
        )
        url = f'{self.base}arrivals/{arrival.pk}/sampling/'
        preview = self.client.get(url).data['data']
        self.assertTrue(all(m['suggested_count'] == 2 for m in preview['methods']))
        IqcContent.objects.filter(pk=point.pk).update(upper_limit=4)
        IqcSamplingRatio.objects.update(ratio_percent=50)
        payload = {'methods': [{'id': point.group.check_method_id, 'sample_count': 1}],
                   'fingerprint': preview['fingerprint']}
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 400)
        self.assertFalse(IncomingInspection.objects.filter(arrival=arrival).exists())
        refreshed = self.client.get(url).data['data']
        self.assertTrue(all(m['suggested_count'] == 6 for m in refreshed['methods']))
        self.assertNotEqual(preview['fingerprint'], refreshed['fingerprint'])
        payload['fingerprint'] = refreshed['fingerprint']
        self.assertEqual(self.client.post(url, payload, format='json').status_code, 201)
        method = IncomingInspection.objects.get(arrival=arrival).methods.get()
        self.assertEqual(method.sample_count, 1)
        self.assertEqual(method.items[0]['upper_limit'], '4.000000')

    def test_sampling_requires_category_and_scopes_methods(self):
        """取样先选检验类别：类别决定带出哪些检验方法，越权类别和空类别都要拦住。"""
        other = InspectionCategory.objects.create(name='外观', code='EXEC-C02', work_type='INCOMING')
        method = CheckMethod.objects.create(name='外观检', code='EXEC-METHOD3')
        group = IqcContentGroup.objects.create(category=other, check_method=method, code='EXEC-G3')
        IqcContent.objects.create(group=group, code='EXEC-ITEM3', item_name='外观', value_type='SELECT')
        arrival = PurchaseArrival.objects.create(
            po_number='QA-CATEGORY', material=self.mat, supplier_code=self.supplier.code,
            supplier_name=self.supplier.name, received_qty=10, received_at=timezone.now(), created_by=self.admin,
        )
        url = f'{self.base}arrivals/{arrival.pk}/sampling/'
        preview = self.client.get(url).data['data']
        self.assertEqual({row['name'] for row in preview['categories']}, {'来料', '外观'})
        self.assertIsNone(preview['category_id'])
        self.assertEqual(len(preview['methods']), 3)

        incoming = next(row for row in preview['categories'] if row['name'] == '来料')
        scoped = self.client.get(f"{url}?category_id={incoming['id']}").data['data']
        self.assertEqual(scoped['category_id'], incoming['id'])
        self.assertEqual({m['name'] for m in scoped['methods']}, {'目视', '尺寸'})
        self.assertEqual(len(scoped['methods'][0]['sections']), 1)

        foreign = InspectionCategory.objects.create(name='发货', code='EXEC-C03', work_type='SHIPMENT')
        denied = self.client.get(f"{url}?category_id={foreign.pk}")
        self.assertEqual(denied.status_code, 400)
        self.assertEqual(denied.data['code'], 'category_invalid')
        self.assertEqual(self.client.get(f'{url}?category_id=abc').status_code, 400)

        # 只取所选类别的方法；未选类别的检查方法不能混进来
        payload = {'methods': [{'id': m['id'], 'sample_count': 1} for m in scoped['methods']],
                   'fingerprint': scoped['fingerprint'], 'category_id': incoming['id']}
        created = self.client.post(url, payload, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        doc = IncomingInspection.objects.get(arrival=arrival)
        self.assertEqual(set(doc.methods.values_list('method_name', flat=True)), {'目视', '尺寸'})

    def test_submit_rejects_category_without_methods(self):
        empty = InspectionCategory.objects.create(name='空类别', code='EXEC-C04', work_type='INCOMING')
        arrival = PurchaseArrival.objects.create(
            po_number='QA-EMPTY', material=self.mat, supplier_code=self.supplier.code,
            supplier_name=self.supplier.name, received_qty=5, received_at=timezone.now(), created_by=self.admin,
        )
        url = f'{self.base}arrivals/{arrival.pk}/sampling/'
        orphan = CheckMethod.objects.create(name='孤立方法', code='EXEC-METHOD9')
        bare = IqcContentGroup.objects.create(category=empty, check_method=orphan, code='EXEC-G9')
        self.assertEqual(bare.planned_items if hasattr(bare, 'planned_items') else IqcContent.objects.filter(group=bare).count(), 0)
        preview = self.client.get(f'{url}?category_id={empty.pk}')
        self.assertEqual(preview.status_code, 200, preview.data)
        methods = preview.data['data']['methods']
        # 有类别、有方法但没有启用点检项目：提示缺少点检项目，提交必须被拦下
        self.assertEqual([m['name'] for m in methods], ['孤立方法'])
        self.assertTrue(all(section['item_names'] == [] for m in methods for section in m['sections']))
        payload = {'methods': [{'id': 1, 'sample_count': 1}], 'category_id': empty.pk}
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, 400)
        self.assertIn('检查方法已变化', str(response.data))
        self.assertFalse(IncomingInspection.objects.filter(arrival=arrival).exists())

    def test_invalid_numeric_definition_blocks_sampling_without_consuming_arrival(self):
        point = self.points[0]
        IqcContentGroup.objects.exclude(pk=point.group_id).update(is_required=False)
        IqcContent.objects.filter(pk=point.pk).update(lower_limit=None, upper_limit=None)
        arrival = PurchaseArrival.objects.create(
            po_number='QA-NO-BOUND', material=self.mat, supplier_code=self.supplier.code,
            supplier_name=self.supplier.name, received_qty=6, received_at=timezone.now(), created_by=self.admin,
        )
        url = f'{self.base}arrivals/{arrival.pk}/sampling/'
        payload = {'methods': [{'id': point.group.check_method_id, 'sample_count': 1}]}
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, 400, response.data)
        self.assertIn('未配置判定上下限', str(response.data))
        self.assertFalse(IncomingInspection.objects.filter(arrival=arrival).exists())
        IqcContent.objects.filter(pk=point.pk).update(upper_limit=5)
        response = self.client.post(url, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        doc = IncomingInspection.objects.get(arrival=arrival)
        self.assertEqual(doc.methods.get().items[0]['upper_limit'], '5.000000')

    def test_numeric_with_one_limit_and_without_usable_limits(self):
        point = self.points[0]
        sample, _, url = self._start_recording(point)
        method = sample.method
        key = str(point.pk)
        for lower, upper, expected in [(None, '2', 'OK'), ('3', None, 'NG'), (None, None, None),
                                       ('3', '1', None), ('NaN', '2', None)]:
            with self.subTest(lower=lower, upper=upper):
                method.items[0].update(lower_limit=lower, upper_limit=upper)
                method.save(update_fields=['items'])
                response = self.client.put(url, {'results': {key: {'value': '2'}}, 'reason': '复测'}, format='json')
                self.assertEqual(response.status_code, 200 if expected else 400, response.data)
                sample.refresh_from_db()
                # 无效配置只报错，不覆盖此前的记录。
                self.assertEqual(sample.result, expected or 'NG')

    def test_select_and_text_apply_different_requirements(self):
        point = self.points[0]
        point.value_type = 'SELECT'
        point.save(update_fields=['value_type'])
        text = IqcContent.objects.create(group=point.group, code='EXEC-TEXT', item_name='描述点', value_type='TEXT')
        sample, doc_url, url = self._start_recording(point)
        select_key, text_key = str(point.pk), str(text.pk)
        valid_select, valid_text = {'result': 'OK'}, {'value': ' 边缘毛刺 ', 'result': 'NG'}
        for select, description in [({}, valid_text), ({'result': 'PASS'}, valid_text),
                                    (valid_select, {'result': 'NG'}), (valid_select, {'value': '   ', 'result': 'NG'}),
                                    (valid_select, {'value': '边缘毛刺'}), (valid_select, {'value': 'x' * 501, 'result': 'NG'})]:
            with self.subTest(select=select, description=description):
                response = self.client.put(url, {'results': {select_key: select, text_key: description}}, format='json')
                self.assertEqual(response.status_code, 400, response.data)
        sample.refresh_from_db()
        self.assertEqual(sample.results, {})
        response = self.client.put(url, {'results': {select_key: valid_select, text_key: valid_text}}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        sample.refresh_from_db()
        self.assertEqual(sample.results, {select_key: {'value': '', 'result': 'OK'},
                                          text_key: {'value': '边缘毛刺', 'result': 'NG'}})
        self.assertEqual(sample.result, 'NG')
        # 旧 PDA 可以多传选项文字，但它既不影响判定也不再入库。
        response = self.client.put(url, {'results': {select_key: {**valid_select, 'value': '旧客户端额外文字'},
                                                     text_key: valid_text}}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.post(f'{doc_url}complete/', {}, format='json').data['data']['status'], 'NG')

    def test_existing_saved_values_and_judgement_are_not_recalculated_on_read_or_completion(self):
        point = self.points[0]
        sample, doc_url, _ = self._start_recording(point)
        historical = {str(point.pk): {'value': '2', 'result': 'NG'}}
        sample.results, sample.result, sample.recorded_at = historical, 'NG', timezone.now()
        sample.save(update_fields=['results', 'result', 'recorded_at'])
        current = self.client.get(doc_url).data['data']['methods'][0]['samples'][0]
        self.assertEqual(current['results'], historical)
        self.assertEqual(current['result'], 'NG')
        response = self.client.post(f'{doc_url}complete/', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data['data']['status'], 'NG')
        sample.refresh_from_db()
        self.assertEqual(sample.results, historical)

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

    def test_supplier_options_filter_and_paginate(self):
        second = Supplier.objects.create(code='SUP-002', name='光学部件', contact_name='不应返回')
        Supplier.objects.create(code='SUP-003', name='已停用光学部件', is_active=False)
        endpoint = self.base + 'arrivals/supplier-options/'
        result = self.client.get(endpoint, {'search': ' sup-00 ', 'page': 2, 'pageSize': 1})
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data['data'], {
            'records': [{'id': second.pk, 'code': second.code, 'name': second.name}],
            'total': 2, 'current': 2, 'pageSize': 1,
        })
        result = self.client.get(endpoint, {'search': '光学部件'})
        self.assertEqual(result.data['data']['records'], [{'id': second.pk, 'code': second.code, 'name': second.name}])

    def test_supplier_options_requires_sampling_menu(self):
        user = get_user_model().objects.create_user(username='supplier-options-test')
        self.client.force_authenticate(user)
        endpoint = self.base + 'arrivals/supplier-options/'
        self.assertEqual(self.client.get(endpoint).status_code, 403)
        inspection = Role.objects.create(code='TEST_INCOMING_INSPECTOR', name='仅来料检验')
        inspection.menus.add(Menu.objects.get(code='qc_iqc_execution.inspection'))
        user.roles.add(inspection)
        self.assertEqual(self.client.get(self.base + 'arrivals/').status_code, 200)
        self.assertEqual(self.client.get(endpoint).status_code, 403)
        sampling = Role.objects.create(code='TEST_INCOMING_SAMPLER', name='仅来料取样')
        sampling.menus.add(Menu.objects.get(code='qc_iqc_execution.sampling'))
        user.roles.set([sampling])
        self.assertEqual(self.client.get(endpoint).status_code, 200)
        self.assertEqual(self.client.get('/api/v1/md/suppliers/').status_code, 403)

    def test_manual_arrival_uses_supplier_snapshot(self):
        endpoint = self.base + 'arrivals/'
        payload = {'po_number': 'QA-PO-SUPPLIER', 'material': self.mat.pk, 'received_qty': 11,
                   'received_at': timezone.now(), 'supplier_code': self.supplier.code, 'supplier_name': '伪造名称'}
        response = self.client.post(endpoint, payload, format='json')
        self.assertEqual(response.status_code, 201, response.data)
        data = response.data['data']
        self.assertEqual((data['supplier_code'], data['supplier_name']), (self.supplier.code, self.supplier.name))
        original_name = self.supplier.name
        self.supplier.name = '随后修改的名称'
        self.supplier.is_active = False
        self.supplier.save(update_fields=['name', 'is_active'])
        saved = PurchaseArrival.objects.get(pk=data['id'])
        self.assertEqual((saved.supplier_code, saved.supplier_name), (self.supplier.code, original_name))

    def test_manual_arrival_rejects_invalid_supplier_codes(self):
        inactive = Supplier.objects.create(code='SUP-STOP', name='停用供应商', is_active=False)
        payload = {'po_number': 'QA-PO-INVALID', 'material': self.mat.pk, 'received_qty': 11,
                   'received_at': timezone.now()}
        for code in ({}, {'supplier_code': ''}, {'supplier_code': 'SUP-UNKNOWN'}, {'supplier_code': inactive.code}):
            with self.subTest(code=code):
                response = self.client.post(self.base + 'arrivals/', {**payload, **code}, format='json')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn('supplier_code', response.data)
        self.assertFalse(PurchaseArrival.objects.exists())

    def test_requires_granted_role(self):
        user = get_user_model().objects.create_user(username='no-incoming')
        self.client.force_authenticate(user)
        self.assertEqual(self.client.get(self.base + 'inspections/').status_code, 403)
        self.assertEqual(self.client.post('/api/v1/roles/', {}, format='json').status_code, 403)
