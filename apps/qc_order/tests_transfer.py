"""手工移库检覆盖登记校验、专用类别及明细批次的独立检验作业。"""
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, transaction
from django.test import TestCase
from rest_framework.test import APIClient

from apps.core.models import Menu, Role, User
from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory, ProcessStep
from apps.qc_iqc.models import IqcContentGroup, IqcSamplingRatio
from apps.qc_pqc.models import PqcCategorySetting, PqcInspectionContent

from .models import ProcessSamplingItem, ShipmentCategory, TransferCategory, TransferRegistration


ROOT = '/api/v1/qc/transfer/'
REG = f'{ROOT}registrations/'
OTHER_TYPES = ('process', 'last-piece', 'finished-receipt', 'shipment')


class TransferTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for stage in ('register', 'sampling', 'inspection'):
            user = User.objects.create_user(username=f'transfer-{stage}')
            role = Role.objects.create(name=f'transfer-{stage}', code=f'transfer-{stage}')
            role.menus.add(Menu.objects.get(code=f'qc_transfer_{stage}'))
            user.roles.add(role)
            setattr(cls, stage, user)
        cls.admin = User.objects.create_user(username='transfer-admin', is_superuser=True)
        cls.material = Material.objects.create(code='MOVE-P', name='移库产品', spec='移库规格')
        cls.disabled = Material.objects.create(code='MOVE-OFF', name='停用产品', status='DISABLED')
        cls.step = ProcessStep.objects.create(code='MOVE-STEP', name='移库检验工序')
        cls.method = CheckMethod.objects.create(code='MOVE-CM', name='移库目测')
        cls.category = InspectionCategory.objects.create(code='MOVE-CAT', name='移库检专用类别')

    @staticmethod
    def api(user):
        client = APIClient()
        client.force_authenticate(user=user)
        return client

    def payload(self, **changes):
        return {'document_no': ' MV-01 ', 'line_no': '0001', 'lot_no': ' LOT-1 ', 'material_id': self.material.pk,
                'submitted_quantity': '2.5', 'unit': ' 件 ', 'from_warehouse': ' 来料仓 ', 'to_warehouse': ' 成品仓 '} | changes

    def post(self, **changes):
        return self.api(self.register).post(REG, self.payload(**changes), format='json')

    def assign(self, category, *, command='assign_transfer_category', apply=True):
        call_command(command, category.pk, apply=apply, stdout=StringIO())

    def test_warehouse_strings_and_document_identity_are_validated(self):
        admin = self.api(self.admin)
        for kind in ('shipment', 'finished-receipt'):
            legacy = admin.post(f'/api/v1/qc/{kind}/registrations/', self.payload(), format='json')
            self.assertEqual(legacy.status_code, 201, legacy.data)
            self.assertNotIn('from_warehouse', legacy.data['data'])
        for field in ('from_warehouse', 'to_warehouse'):
            missing = self.payload()
            del missing[field]
            self.assertEqual(admin.post(REG, missing, format='json').status_code, 400)
            for invalid in (' \t\u3000 ', None, 12, True, ['仓库'], '库' * 129, '\u0000'):
                with self.subTest(field=field, invalid=invalid):
                    self.assertEqual(self.post(**{field: invalid}).status_code, 400)
        same = self.post(from_warehouse=' 仓库A', to_warehouse='仓库A\n')
        self.assertEqual((same.status_code, same.data['reason_code']), (400, 'same_warehouse'))
        for overrides in ({'material_id': self.disabled.pk}, {'submitted_quantity': '0'}, {'unit': ' '}):
            self.assertEqual(self.post(**overrides).status_code, 400)
        self.assertFalse(ProcessSamplingItem.objects.filter(inspection_type='TRANSFER').exists())
        materials = self.api(self.register).get(f'{REG}materials/', {'search': 'MOVE-'}).data['data']['records']
        self.assertEqual([row['id'] for row in materials], [self.material.pk])
        response = self.post(inspection_type='SHIPMENT')
        self.assertEqual(response.status_code, 201, response.data)
        row = response.data['data']
        self.assertEqual((row['inspection_type'], row['document_no'], row['line_no'], row['lot_no']),
                         ('TRANSFER', 'MV-01', '0001', 'LOT-1'))
        self.assertEqual((row['from_warehouse'], row['to_warehouse'], row['submitted_quantity'], row['unit']),
                         ('来料仓', '成品仓', '2.500000', '件'))
        self.assertEqual(TransferRegistration.objects.get(pk=row['id']).registered_by_id, self.register.pk)
        duplicate = self.post(document_no='MV-01', lot_no='LOT-1', to_warehouse='备料仓')
        self.assertEqual((duplicate.status_code, duplicate.data['reason_code']), (409, 'duplicate_registration'))
        self.assertEqual(ProcessSamplingItem.objects.filter(inspection_type='TRANSFER').count(), 1)
        self.assertEqual(self.post(line_no='0002', from_warehouse='库' * 128).status_code, 201)
        self.assertEqual(self.post(lot_no='LOT-2', to_warehouse='备料仓').status_code, 201)
        rows = admin.get(REG, {'search': '成品仓'}).data['data']['records']
        self.assertEqual({result['line_no'] for result in rows}, {'0001', '0002'})
        self.assertEqual(len(rows), 2)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProcessSamplingItem.objects.create(inspection_type='TRANSFER', source_row_id='local:bad', work_order_id='MES')
        for invalid in ('', ' ', ' 成品仓 ', '来料仓'):
            with self.assertRaises(IntegrityError), transaction.atomic():
                TransferRegistration.objects.filter(pk=row['id']).update(to_warehouse=invalid)

    def test_category_assignment_is_explicit_and_old_commands_cannot_steal_it(self):
        self.assign(self.category, apply=False)
        self.assertFalse(TransferCategory.objects.exists())
        for slug in ('last_piece', 'finished_receipt', 'shipment'):
            category = InspectionCategory.objects.create(code=f'MOVE-{slug}', name=slug)
            command = f'assign_{slug}_category'
            self.assign(category, command=command)
            with self.assertRaisesMessage(CommandError, '已分配'):
                self.assign(category)
        for name, model in (('incoming-content', IqcContentGroup), ('incoming-ratio', IqcSamplingRatio),
                            ('process-setting', PqcCategorySetting), ('process-content', PqcInspectionContent)):
            category = InspectionCategory.objects.create(code=f'MOVE-{name}', name=name)
            if model is IqcContentGroup:
                model.objects.create(code='MOVE-IQC-C', category=category, check_method=self.method, is_active=False)
            elif model is IqcSamplingRatio:
                model.objects.create(code='MOVE-IQC-R', category=category, ratio_percent='5', is_active=False)
            else:
                kwargs = {'item_name': '外观', 'check_method': self.method, 'value_type': 'TEXT',
                          'standard': '旧标准'} if model is PqcInspectionContent else {}
                model.objects.create(code=f'MOVE-CONFIG-{name}', inspection_category=category, process_step=self.step,
                                     is_active=False, **kwargs)
            with self.assertRaisesMessage(CommandError, '已配置'):
                self.assign(category)
        self.assign(self.category)
        self.assign(self.category)
        for slug in ('last_piece', 'finished_receipt', 'shipment'):
            with self.assertRaisesMessage(CommandError, '已分配给移库检'):
                self.assign(self.category, command=f'assign_{slug}_category')
        admin = self.api(self.admin)
        self.assertEqual([row['id'] for row in admin.get(f'{ROOT}categories/').data['data']['records']], [self.category.pk])
        for kind in OTHER_TYPES:
            response = admin.get(f'/api/v1/qc/{kind}/categories/')
            self.assertNotIn(self.category.pk, [row['id'] for row in response.data['data']['records']])
        # A bypassed, inconsistent assignment fails closed for both types.
        ShipmentCategory.objects.create(inspection_category=self.category)
        for kind in ('transfer', 'shipment'):
            response = admin.get(f'/api/v1/qc/{kind}/categories/')
            self.assertNotIn(self.category.pk, [row['id'] for row in response.data['data']['records']])

    def test_sampling_and_final_judgement_are_scoped_to_detail(self):
        self.assign(self.category)
        standard = PqcInspectionContent.objects.create(
            code='MOVE-CONTENT', material=self.material, process_step=self.step, inspection_category=self.category,
            check_method=self.method, item_name='外观', value_type='TEXT', standard='无划痕',
        )
        process_cat = InspectionCategory.objects.create(code='MOVE-OTHER-CAT', name='过程检类别')
        PqcInspectionContent.objects.create(
            code='MOVE-OTHER-CONTENT', material=self.material, process_step=self.step, inspection_category=process_cat,
            check_method=self.method, item_name='外观', value_type='TEXT', standard='不可串用',
        )
        admin, register, sampler, inspector = [self.api(user) for user in
                                               (self.admin, self.register, self.sampling, self.inspection)]
        self.assertEqual(sampler.post(REG, self.payload(), format='json').status_code, 403)
        self.assertEqual(inspector.get(REG).status_code, 403)
        self.assertEqual(register.get(f'{ROOT}sampling/').status_code, 403)
        self.assertEqual(inspector.get(f'{ROOT}categories/').status_code, 403)
        source_id = self.post().data['data']['id']
        sibling_id = self.post(line_no='0002').data['data']['id']
        shipment_id = admin.post('/api/v1/qc/shipment/registrations/', self.payload(), format='json').data['data']['id']
        self.assertEqual(admin.get(f'{ROOT}sampling/{shipment_id}/').status_code, 404)
        for kind in OTHER_TYPES:
            foreign = f'/api/v1/qc/{kind}/sampling/{source_id}/'
            self.assertEqual(admin.get(foreign).status_code, 404)
            for action in ('standard-preview', 'take'):
                self.assertEqual(admin.post(f'{foreign}{action}/', {}, format='json').status_code, 404)
        scope = {'material_id': self.material.pk, 'process_step_id': self.step.pk, 'inspection_category_id': self.category.pk}
        sampling_url = f'{ROOT}sampling/{source_id}/'
        self.assertEqual(sampler.get(sampling_url).data['data']['from_warehouse'], '来料仓')
        for bad_scope, reason in ((scope | {'material_id': self.disabled.pk}, 'material_mismatch'),
                                  (scope | {'inspection_category_id': process_cat.pk}, 'standard_unavailable')):
            response = sampler.post(f'{sampling_url}standard-preview/', {'scope': bad_scope}, format='json')
            self.assertEqual(response.data['reason_code'], reason)
        preview = sampler.post(f'{sampling_url}standard-preview/', {'scope': scope}, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        take = dict(scope=scope, fingerprint=preview.data['data']['fingerprint'], sample_count=2)
        self.assertEqual(sampler.post(f'{sampling_url}take/', take | {'sample_count': 0}, format='json').status_code, 400)
        for extra, reason in (({'sample_count': 3}, 'invalid_sample_quantity'), ({'unit': '盒'}, 'registered_quantity_immutable'),
                              ({'submitted_quantity': '10'}, 'registered_quantity_immutable')):
            response = sampler.post(f'{sampling_url}take/', take | extra, format='json')
            self.assertEqual(response.data['reason_code'], reason)
        created = sampler.post(f'{sampling_url}take/', take, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        order_id = created.data['data']['id']
        order = f'{ROOT}inspections/{order_id}/'
        self.assertEqual(sampler.get(order).status_code, 403)
        for kind in OTHER_TYPES:
            foreign = f'/api/v1/qc/{kind}/inspections/{order_id}/'
            self.assertEqual(admin.get(foreign).status_code, 404)
            self.assertEqual(admin.post(f'{foreign}complete/', {}, format='json').status_code, 404)
        PqcInspectionContent.objects.filter(pk=standard.pk).update(standard='后续标准')
        for number, result in ((1, 'NG'), (2, 'OK')):
            response = inspector.post(f'{order}complete/', {}, format='json')
            self.assertEqual(response.data['reason_code'], 'incomplete_order')
            record = dict(sample_number=number, revision=0, results={str(standard.pk): {'value': '实测', 'result': result}})
            self.assertEqual(inspector.post(f'{order}record/', record, format='json').status_code, 200)
        completed = inspector.post(f'{order}complete/', {}, format='json').data['data']
        self.assertEqual((completed['status'], completed['judgement'], completed['submitted_quantity'], completed['unit']),
                         ('COMPLETED', 'NG', '2.500000', '件'))
        self.assertEqual(completed['standard_snapshot']['items'][0]['standard'], '无划痕')
        self.assertEqual((completed['source']['from_warehouse'], completed['source']['to_warehouse']), ('来料仓', '成品仓'))
        self.assertEqual([row['id'] for row in sampler.get(f'{ROOT}sampling/').data['data']['records']], [sibling_id])
        self.assertFalse(ProcessSamplingItem.objects.filter(pk=sibling_id, execution_order__isnull=False).exists())
