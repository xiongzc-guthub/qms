"""销售退货检：追溯字段、登记去重、权限隔离和明细完结。"""
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Menu, Role, User
from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory, ProcessStep
from apps.qc_pqc.models import PqcInspectionContent

from .models import ProcessExecutionOrder, ProcessSamplingItem, SalesReturnCategory, SalesReturnRegistration, TransferCategory


ROOT = '/api/v1/qc/sales-return/'
REG = f'{ROOT}registrations/'
OTHER_TYPES = ('process', 'last-piece', 'finished-receipt', 'shipment', 'transfer')


class SalesReturnTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for stage in ('register', 'sampling', 'inspection'):
            user = User.objects.create_user(username=f'sales-return-{stage}')
            role = Role.objects.create(name=f'sales-return-{stage}', code=f'sales-return-{stage}')
            role.menus.add(Menu.objects.get(code=f'qc_sales_return_{stage}'))
            user.roles.add(role)
            setattr(cls, stage, user)
        cls.admin = User.objects.create_user(username='sales-return-admin', is_superuser=True)
        cls.material = Material.objects.create(code='RET-P', name='退货产品', spec='退货规格')
        cls.disabled = Material.objects.create(code='RET-OFF', name='停用产品', status='DISABLED')
        cls.step = ProcessStep.objects.create(code='RET-STEP', name='退货检验工序')
        cls.method = CheckMethod.objects.create(code='RET-CM', name='退货目测')
        cls.category = InspectionCategory.objects.create(code='RET-CAT', name='销售退货检专用类别')

    @staticmethod
    def api(user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def payload(self, **changes):
        return {'document_no': ' RT-01 ', 'line_no': '0001', 'lot_no': ' LOT-1 ', 'material_id': self.material.pk,
                'submitted_quantity': '2.5', 'unit': ' 件 ', 'sales_order_no': '\t 000123 \u3000'} | changes

    def post(self, **changes):
        return self.api(self.register).post(REG, self.payload(**changes), format='json')

    @staticmethod
    def assign(category, *, command='assign_sales_return_category', apply=True):
        call_command(command, category.pk, apply=apply, stdout=StringIO())

    def test_original_order_is_required_normalized_and_not_a_dedup_key(self):
        api = self.api(self.register)
        missing = self.payload()
        del missing['sales_order_no']
        self.assertEqual(api.post(REG, missing, format='json').status_code, 400)
        for value in (' \t\u3000 ', None, 12, True, ['SO-01'], '订' * 129, '\u0000'):
            with self.subTest(value=value):
                self.assertEqual(self.post(sales_order_no=value).status_code, 400)
        for overrides in ({'material_id': self.disabled.pk}, {'submitted_quantity': '0'}, {'unit': ' '}):
            self.assertEqual(self.post(**overrides).status_code, 400)
        self.assertFalse(ProcessSamplingItem.objects.filter(inspection_type='SALES_RETURN').exists())
        materials = api.get(f'{REG}materials/', {'search': 'RET-'}).data['data']['records']
        self.assertEqual([row['id'] for row in materials], [self.material.pk])

        response = self.post(inspection_type='TRANSFER')
        self.assertEqual(response.status_code, 201, response.data)
        row = response.data['data']
        self.assertEqual((row['inspection_type'], row['document_no'], row['line_no'], row['lot_no']),
                         ('SALES_RETURN', 'RT-01', '0001', 'LOT-1'))
        self.assertEqual((row['sales_order_no'], row['submitted_quantity'], row['unit']), ('000123', '2.500000', '件'))
        registration = SalesReturnRegistration.objects.get(pk=row['id'])
        self.assertEqual((registration.sales_order_no, registration.registered_by_id), ('000123', self.register.pk))
        duplicate = self.post(document_no='RT-01', lot_no='LOT-1', sales_order_no='SO-DIFFERENT')
        self.assertEqual((duplicate.status_code, duplicate.data['reason_code']), (409, 'duplicate_registration'))
        self.assertEqual(ProcessSamplingItem.objects.filter(inspection_type='SALES_RETURN').count(), 1)
        self.assertEqual(self.post(line_no='0002').status_code, 201)
        self.assertEqual(self.post(lot_no='LOT-2', sales_order_no='订' * 128).status_code, 201)
        listed = api.get(REG, {'search': '000123'}).data['data']['records']
        self.assertEqual({result['line_no'] for result in listed}, {'0001', '0002'})
        self.assertEqual(len(listed), 2)
        for invalid in ('', '  ', ' SO-01 '):
            with self.assertRaises(IntegrityError), transaction.atomic():
                SalesReturnRegistration.objects.filter(pk=registration.pk).update(sales_order_no=invalid)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProcessSamplingItem.objects.create(inspection_type='SALES_RETURN', source_row_id='local:bad', work_order_id='MES')

    def test_sales_return_categories_require_explicit_exclusive_assignment(self):
        admin = self.api(self.admin)
        self.assign(self.category, apply=False)
        self.assertFalse(SalesReturnCategory.objects.exists())
        self.assertEqual(admin.get(f'{ROOT}categories/').data['data']['records'], [])
        for slug in ('last_piece', 'finished_receipt', 'shipment', 'transfer'):
            old = InspectionCategory.objects.create(code=f'RET-{slug}', name=slug)
            self.assign(old, command=f'assign_{slug}_category')
            with self.assertRaisesMessage(CommandError, '已分配'):
                self.assign(old)
        self.assign(self.category)
        self.assign(self.category)
        for slug in ('last_piece', 'finished_receipt', 'shipment', 'transfer'):
            with self.assertRaisesMessage(CommandError, '已分配给销售退货检'):
                self.assign(self.category, command=f'assign_{slug}_category')
        self.assertEqual([row['id'] for row in admin.get(f'{ROOT}categories/').data['data']['records']], [self.category.pk])
        for kind in OTHER_TYPES:
            rows = admin.get(f'/api/v1/qc/{kind}/categories/').data['data']['records']
            self.assertNotIn(self.category.pk, [row['id'] for row in rows])
        # 非正常写入造成双重类别分配时，两个入口均不开放。
        TransferCategory.objects.create(inspection_category=self.category)
        for path in (ROOT, '/api/v1/qc/transfer/'):
            self.assertNotIn(self.category.pk, [row['id'] for row in admin.get(f'{path}categories/').data['data']['records']])

    def test_sampling_and_final_ng_apply_only_to_current_detail_after_all_samples(self):
        self.assign(self.category)
        standard = PqcInspectionContent.objects.create(
            code='RET-CONTENT', material=self.material, process_step=self.step, inspection_category=self.category,
            check_method=self.method, item_name='外观', value_type='TEXT', standard='无划痕',
        )
        foreign_category = InspectionCategory.objects.create(code='RET-PROCESS-CAT', name='过程检类别')
        PqcInspectionContent.objects.create(
            code='RET-OTHER-CONTENT', material=self.material, process_step=self.step, inspection_category=foreign_category,
            check_method=self.method, item_name='外观', value_type='TEXT', standard='不可串用',
        )
        admin, register, sampler, inspector = [self.api(user) for user in
                                               (self.admin, self.register, self.sampling, self.inspection)]
        self.assertEqual(sampler.post(REG, self.payload(), format='json').status_code, 403)
        self.assertEqual(inspector.get(REG).status_code, 403)
        self.assertEqual(register.get(f'{ROOT}sampling/').status_code, 403)
        self.assertEqual(inspector.get(f'{ROOT}categories/').status_code, 403)
        # 既有登记不依赖新字段，且不能被退货取样访问。
        legacy = admin.post('/api/v1/qc/transfer/registrations/',
                            self.payload(from_warehouse='A', to_warehouse='B'), format='json')
        self.assertEqual(legacy.status_code, 201, legacy.data)
        self.assertNotIn('sales_order_no', legacy.data['data'])
        self.assertEqual(admin.get(f"{ROOT}sampling/{legacy.data['data']['id']}/").status_code, 404)

        source_id = self.post().data['data']['id']
        sibling_id = self.post(line_no='0002', sales_order_no='OTHER-SO').data['data']['id']
        for kind in OTHER_TYPES:
            foreign = f'/api/v1/qc/{kind}/sampling/{source_id}/'
            self.assertEqual(admin.get(foreign).status_code, 404)
            for action in ('standard-preview', 'take'):
                self.assertEqual(admin.post(f'{foreign}{action}/', {}, format='json').status_code, 404)
        sampling_url = f'{ROOT}sampling/{source_id}/'
        self.assertEqual(sampler.get(sampling_url).data['data']['sales_order_no'], '000123')
        listed = sampler.get(f'{ROOT}sampling/', {'search': '000123'}).data['data']['records']
        self.assertEqual([row['id'] for row in listed], [source_id])
        scope = {'material_id': self.material.pk, 'process_step_id': self.step.pk, 'inspection_category_id': self.category.pk}
        for bad_scope, reason in ((scope | {'material_id': self.disabled.pk}, 'material_mismatch'),
                                  (scope | {'inspection_category_id': foreign_category.pk}, 'standard_unavailable')):
            response = sampler.post(f'{sampling_url}standard-preview/', {'scope': bad_scope}, format='json')
            self.assertEqual(response.data['reason_code'], reason)
        preview = sampler.post(f'{sampling_url}standard-preview/', {'scope': scope}, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        take = dict(scope=scope, fingerprint=preview.data['data']['fingerprint'], sample_count=2)
        for changes, reason in (({'sample_count': 3}, 'invalid_sample_quantity'), ({'unit': '盒'}, 'registered_quantity_immutable'),
                                ({'submitted_quantity': '10'}, 'registered_quantity_immutable')):
            response = sampler.post(f'{sampling_url}take/', take | changes, format='json')
            self.assertEqual(response.data['reason_code'], reason)
        created = sampler.post(f'{sampling_url}take/', take, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        order_id = created.data['data']['id']
        order = f'{ROOT}inspections/{order_id}/'
        self.assertEqual(sampler.get(order).status_code, 403)
        for kind in OTHER_TYPES:
            foreign = f'/api/v1/qc/{kind}/inspections/{order_id}/'
            self.assertEqual(admin.get(foreign).status_code, 404)
            for action in ('record', 'complete'):
                self.assertEqual(admin.post(f'{foreign}{action}/', {}, format='json').status_code, 404)
        PqcInspectionContent.objects.filter(pk=standard.pk).update(standard='后续标准')
        for number, result in ((1, 'NG'), (2, 'OK')):
            response = inspector.post(f'{order}complete/', {}, format='json')
            self.assertEqual(response.data['reason_code'], 'incomplete_order')
            pending = inspector.get(order).data['data']
            self.assertEqual((pending['status'], pending['judgement']), ('OPEN', ''))
            record = dict(sample_number=number, revision=0, results={str(standard.pk): {'value': '实测', 'result': result}})
            self.assertEqual(inspector.post(f'{order}record/', record, format='json').status_code, 200)
        response = inspector.post(f'{order}complete/', {}, format='json')
        self.assertEqual(response.status_code, 200, response.data)
        completed = response.data['data']
        self.assertEqual((completed['status'], completed['judgement'], completed['submitted_quantity'], completed['unit'],
                          completed['sample_count']), ('COMPLETED', 'NG', '2.500000', '件', 2))
        self.assertEqual(completed['standard_snapshot']['items'][0]['standard'], '无划痕')
        self.assertEqual((completed['source']['line_no'], completed['source']['sales_order_no']), ('0001', '000123'))
        listed = inspector.get(f'{ROOT}inspections/', {'search': '000123'}).data['data']['records']
        self.assertEqual([row['id'] for row in listed], [order_id])
        self.assertEqual([row['id'] for row in sampler.get(f'{ROOT}sampling/').data['data']['records']], [sibling_id])
        self.assertFalse(ProcessExecutionOrder.objects.filter(source_id=sibling_id).exists())
