"""发货送检：本地登记、类别、权限以及明细批次判定。"""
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

from .models import ProcessExecutionResultAudit, ProcessSamplingItem, ShipmentCategory, ShipmentRegistration


ROOT = '/api/v1/qc/shipment/'
REG = f'{ROOT}registrations/'
FINISHED_ROOT = '/api/v1/qc/finished-receipt/'


def client_for(user):
    client = APIClient()
    client.force_authenticate(user=user)
    return client


class ShipmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        for stage in ('register', 'sampling', 'inspection'):
            user = User.objects.create_user(username=f'shipment-{stage}')
            role = Role.objects.create(name=f'shipment-{stage}', code=f'shipment-{stage}')
            role.menus.add(Menu.objects.get(code=f'qc_shipment_{stage}'))
            user.roles.add(role)
            setattr(cls, stage, user)
        cls.admin = User.objects.create_user(username='shipment-admin', is_superuser=True)
        cls.material = Material.objects.create(code='SHIPMENT-P', name='发货产品', spec='登记规格')
        cls.disabled = Material.objects.create(code='SHIPMENT-OFF', name='停用产品', status='DISABLED')
        cls.step = ProcessStep.objects.create(code='SHIPMENT-STEP', name='发货工序')
        cls.method = CheckMethod.objects.create(code='SHIPMENT-CM', name='目测')
        cls.category = InspectionCategory.objects.create(code='SHIPMENT-CAT', name='发货专用类别')

    def payload(self, **changes):
        return {'document_no': ' SH-01 ', 'line_no': '0001', 'lot_no': ' LOT-1 ', 'material_id': self.material.pk,
                'submitted_quantity': '2.5', 'unit': '件'} | changes

    def post(self, **changes):
        return client_for(self.register).post(REG, self.payload(**changes), format='json')

    def test_registration_dedup_is_per_type_and_quantity_is_validated(self):
        admin = client_for(self.admin)
        self.assertEqual(admin.post(f'{FINISHED_ROOT}registrations/', self.payload(), format='json').status_code, 201)
        for overrides in ({'submitted_quantity': '0'}, {'submitted_quantity': '-2'}, {'submitted_quantity': '0.0000001'},
                          {'submitted_quantity': '1000000000000'}, {'material_id': self.disabled.pk},
                          {'lot_no': ' '}, {'unit': ' '}):
            self.assertEqual(self.post(**overrides).status_code, 400)
        api = client_for(self.register)
        materials = api.get(f'{REG}materials/', {'search': 'SHIPMENT-'}).data['data']['records']
        self.assertEqual([row['id'] for row in materials], [self.material.pk])
        response = self.post(inspection_type='PROCESS')
        self.assertEqual(response.status_code, 201, response.data)
        row = response.data['data']
        self.assertEqual(set(row), {'id', 'inspection_type', 'source_label', 'document_no', 'line_no', 'lot_no', 'material_id',
                                   'product_code', 'product_name', 'product_spec', 'submitted_quantity', 'unit', 'registered_at'})
        self.assertEqual((row['inspection_type'], row['document_no'], row['line_no'], row['lot_no']),
                         ('SHIPMENT', 'SH-01', '0001', 'LOT-1'))
        self.assertEqual(row['submitted_quantity'], '2.500000')
        source = ProcessSamplingItem.objects.get(pk=row['id'])
        self.assertTrue(source.source_row_id.startswith('local:'))
        self.assertEqual((source.task_card_id, source.work_order_id, source.process_id), ('', '', ''))
        self.assertEqual(ShipmentRegistration.objects.get(source=source).registered_by_id, self.register.pk)
        duplicate = self.post(document_no='SH-01', lot_no='LOT-1', submitted_quantity='10')
        self.assertEqual((duplicate.status_code, duplicate.data['reason_code']), (409, 'duplicate_registration'))
        self.assertEqual(ProcessSamplingItem.objects.filter(inspection_type='SHIPMENT').count(), 1)
        self.assertEqual(self.post(line_no='0002').status_code, 201)
        self.assertEqual(self.post(lot_no='LOT-2').status_code, 201)
        self.assertEqual(api.get(REG, {'search': '0002'}).data['data']['total'], 1)
        self.assertEqual(admin.delete(f'{REG}{row["id"]}/').status_code, 404)

    def test_category_assignment_does_not_take_existing_configuration(self):
        call_command('assign_shipment_category', self.category.pk, stdout=StringIO())
        self.assertFalse(ShipmentCategory.objects.exists())
        blocked = {
            'iqc-content': IqcContentGroup,
            'iqc-ratio': IqcSamplingRatio,
            'pqc-category': PqcCategorySetting,
            'pqc-content': PqcInspectionContent,
        }
        for name, model in blocked.items():
            cat = InspectionCategory.objects.create(code=f'SHIP-{name}', name=name)
            if model is IqcContentGroup:
                model.objects.create(code='SHIP-IQC-G', category=cat, check_method=self.method, is_active=False)
            elif model is IqcSamplingRatio:
                model.objects.create(code='SHIP-IQC-R', category=cat, ratio_percent='5')
            else:
                kwargs = {'item_name': '外观', 'check_method': self.method, 'value_type': 'TEXT',
                          'standard': '旧标准'} if model is PqcInspectionContent else {}
                model.objects.create(code=f'SHIP-CONFIG-{name}', inspection_category=cat, process_step=self.step,
                                     is_active=False, **kwargs)
            with self.assertRaisesMessage(CommandError, '已配置'):
                call_command('assign_shipment_category', cat.pk, apply=True, stdout=StringIO())
        for slug in ('last_piece', 'finished_receipt'):
            cat = InspectionCategory.objects.create(code=f'SHIP-{slug}', name=slug)
            call_command(f'assign_{slug}_category', cat.pk, apply=True, stdout=StringIO())
            with self.assertRaisesMessage(CommandError, '已分配'):
                call_command('assign_shipment_category', cat.pk, apply=True, stdout=StringIO())
        call_command('assign_shipment_category', self.category.pk, apply=True, stdout=StringIO())
        api = client_for(self.admin)
        self.assertEqual([row['id'] for row in api.get(f'{ROOT}categories/').data['data']['records']], [self.category.pk])
        for slug in ('last-piece', 'finished-receipt', 'process'):
            categories = api.get(f'/api/v1/qc/{slug}/categories/').data['data']['records']
            self.assertNotIn(self.category.pk, [row['id'] for row in categories])
        for cmd in ('assign_last_piece_category', 'assign_finished_receipt_category'):
            with self.assertRaisesMessage(CommandError, '已分配给发货检'):
                call_command(cmd, self.category.pk, apply=True, stdout=StringIO())

    def test_sampling_and_inspection_are_isolated_and_ng_is_per_detail(self):
        call_command('assign_shipment_category', self.category.pk, apply=True, stdout=StringIO())
        item = PqcInspectionContent.objects.create(
            code='SHIP-WORK-CONTENT', material=self.material, process_step=self.step, inspection_category=self.category,
            check_method=self.method, item_name='外观', value_type='TEXT', standard='无划痕',
        )
        reg, sampler, inspector, admin = (client_for(user) for user in (self.register, self.sampling, self.inspection, self.admin))
        self.assertEqual(sampler.post(REG, self.payload(), format='json').status_code, 403)
        self.assertEqual(inspector.get(REG).status_code, 403)
        self.assertEqual(reg.get(f'{ROOT}sampling/').status_code, 403)
        self.assertEqual(inspector.get(f'{ROOT}categories/').status_code, 403)
        response = self.post()
        self.assertEqual(response.status_code, 201, response.data)
        source_id = response.data['data']['id']
        sibling_id = self.post(line_no='0002').data['data']['id']
        fg_id = admin.post(f'{FINISHED_ROOT}registrations/', self.payload(), format='json').data['data']['id']
        for root, foreign_id in ((ROOT, fg_id), (FINISHED_ROOT, source_id),
                                 ('/api/v1/qc/process/', source_id), ('/api/v1/qc/last-piece/', source_id)):
            foreign = f'{root}sampling/{foreign_id}/'
            self.assertEqual(admin.get(foreign).status_code, 404)
            for action in ('standard-preview', 'take'):
                self.assertEqual(admin.post(f'{foreign}{action}/', {}, format='json').status_code, 404)
        scope = {'material_id': self.material.pk, 'process_step_id': self.step.pk,
                 'inspection_category_id': self.category.pk}
        sample_url = f'{ROOT}sampling/{source_id}/'
        for bad_scope, reason in ((scope | {'material_id': self.disabled.pk}, 'material_mismatch'),
                                  (scope | {'material_id': None}, 'standard_unavailable')):
            resp = sampler.post(f'{sample_url}standard-preview/', {'scope': bad_scope}, format='json')
            self.assertEqual(resp.data['reason_code'], reason)
        preview = sampler.post(f'{sample_url}standard-preview/', {'scope': scope}, format='json')
        self.assertEqual(preview.status_code, 200, preview.data)
        take = dict(scope=scope, fingerprint=preview.data['data']['fingerprint'], sample_count=2)
        for extra in ({'unit': None}, {'submitted_quantity': '10'}):
            resp = sampler.post(f'{sample_url}take/', take | extra, format='json')
            self.assertEqual(resp.data['reason_code'], 'registered_quantity_immutable')
        resp = sampler.post(f'{sample_url}take/', take | {'sample_count': 3}, format='json')
        self.assertEqual(resp.data['reason_code'], 'invalid_sample_quantity')
        created = sampler.post(f'{sample_url}take/', take, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        order_id = created.data['data']['id']
        order = f'{ROOT}inspections/{order_id}/'
        self.assertEqual(sampler.get(order).status_code, 403)
        self.assertEqual(reg.post(f'{order}complete/', {}, format='json').status_code, 403)
        for other in ('process', 'last-piece', 'finished-receipt'):
            foreign = f'/api/v1/qc/{other}/inspections/{order_id}/'
            self.assertEqual(admin.get(foreign).status_code, 404)
            self.assertEqual(admin.post(f'{foreign}complete/', {}, format='json').status_code, 404)
        self.assertEqual(inspector.post(f'{order}complete/', {}, format='json').data['reason_code'], 'incomplete_order')
        PqcInspectionContent.objects.filter(pk=item.pk).update(standard='已更改的新标准')
        for number, result in ((1, 'OK'), (2, 'NG')):
            record = dict(sample_number=number, revision=0, results={str(item.pk): {'value': '外观结果', 'result': result}})
            self.assertEqual(inspector.post(f'{order}record/', record, format='json').status_code, 200)
        completed = inspector.post(f'{order}complete/', {}, format='json').data['data']
        self.assertEqual((completed['status'], completed['judgement'], completed['submitted_quantity'], completed['unit']),
                         ('COMPLETED', 'NG', '2.500000', '件'))
        self.assertEqual(completed['standard_snapshot']['items'][0]['standard'], '无划痕')
        self.assertEqual(ProcessExecutionResultAudit.objects.filter(result__sample__order_id=order_id).count(), 2)
        self.assertEqual(inspector.post(f'{order}record/', record, format='json').data['reason_code'], 'order_completed')
        self.assertEqual([row['id'] for row in sampler.get(f'{ROOT}sampling/').data['data']['records']], [sibling_id])
        self.assertFalse(ProcessSamplingItem.objects.filter(pk=sibling_id, execution_order__isnull=False).exists())

    def test_no_step_shipment_previews_and_freezes_only_exact_null_scope(self):
        InspectionCategory.objects.filter(pk=self.category.pk).update(work_type='SHIPMENT')
        source_id = self.post().data['data']['id']
        sampler, inspector = (client_for(user) for user in (self.sampling, self.inspection))
        common = dict(material=self.material, inspection_category=self.category, check_method=self.method,
                      item_name='外观', value_type='TEXT')
        no_step = PqcInspectionContent.objects.create(**common, code='SHIP-STEP-OPTIONAL', standard='无工序标准')
        old_step = PqcInspectionContent.objects.create(**common, code='SHIP-STEP-EXISTING', process_step=self.step,
                                                       standard='既有工序标准')
        scope = dict(material_id=self.material.pk, inspection_category_id=self.category.pk)
        sample_url = f'{ROOT}sampling/{source_id}/'
        preview_url = f'{sample_url}standard-preview/'
        omitted, explicit_null, explicit_step = [sampler.post(preview_url, {'scope': scope | step}, format='json')
                                                 for step in ({}, {'process_step_id': None}, {'process_step_id': self.step.pk})]
        for response in (omitted, explicit_null, explicit_step):
            self.assertEqual(response.status_code, 200, response.data)
        preview = omitted.data['data']
        self.assertEqual(preview, explicit_null.data['data'])
        self.assertEqual(preview['scope'], scope | {'process_step_id': None})
        self.assertEqual([item['id'] for item in preview['items']], [no_step.pk])
        self.assertEqual([item['id'] for item in explicit_step.data['data']['items']], [old_step.pk])
        self.assertNotEqual(preview['fingerprint'], explicit_step.data['data']['fingerprint'])
        take = dict(scope=scope, fingerprint=preview['fingerprint'], sample_count=1)
        mismatched = sampler.post(f'{sample_url}take/', take | {'scope': scope | {'process_step_id': self.step.pk}},
                                  format='json')
        self.assertEqual(mismatched.data['reason_code'], 'stale_fingerprint')
        created = sampler.post(f'{sample_url}take/', take, format='json')
        self.assertEqual(created.status_code, 201, created.data)
        order_url = f'{ROOT}inspections/{created.data["data"]["id"]}/'
        detail = inspector.get(order_url).data['data']
        self.assertEqual(detail['standard_snapshot'], preview)

    def test_database_rejects_mes_fields_and_invalid_registered_quantity(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProcessSamplingItem.objects.create(inspection_type='SHIPMENT', source_row_id='local:bypass', work_order_id='MES')
        response = self.post()
        self.assertEqual(response.status_code, 201, response.data)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ShipmentRegistration.objects.filter(pk=response.data['data']['id']).update(submitted_quantity=0)
