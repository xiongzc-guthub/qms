"""Focused tests for standard inbound master data; run on an isolated PostgreSQL DB."""
import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import DatabaseError, connections
from django.test import TransactionTestCase, override_settings
from django.urls import include, path, reverse
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient, APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.business_codes.models import BusinessCode
from apps.core.models import Dept, Menu, Role
from apps.masterdata.models import Material, Personnel, Supplier
from apps.qc_config.models import ProcessStep

from .masterdata_manifest import REQUEST_EXAMPLES
from .masterdata_serializers import INPUTS

INPUTS_FIELDS = {key.value: tuple(name for name in serializer().fields if name != 'request_id')
                 for key, serializer in INPUTS.items()}
from .models import InboundLog, MasterDataInboundOwnership
from .tests_inbound import TEST_PASSWORD, admin_client, exchange, set_config


def client_with_token(token):
    client = APIClient()
    client.credentials(HTTP_AUTHORIZATION=f'Bearer {token}')
    return client


def set_enabled(admin, interface, value=True):
    return admin.patch(reverse('inbound-masterdata-config', args=[interface]), {'enabled': value}, format='json')


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MasterDataEndpointTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.admin = get_user_model().objects.create(username='masterdata-admin', is_superuser=True, is_staff=True)
        config = set_config(admin_client(cls.admin), password=TEST_PASSWORD)
        assert config.status_code == 200, config.data
        issued = exchange()
        assert issued.status_code == 200, issued.data
        cls.token = issued.data['access_token']

    def setUp(self):
        self.external = client_with_token(self.token)
        self.admin_api = admin_client(self.admin)

    def post_data(self, key, data=None, **overrides):
        payload = deepcopy(data if data is not None else REQUEST_EXAMPLES[key])
        payload.update(overrides)
        return self.external.post(reverse(f'inbound-masterdata-{key}'), payload, format='json')

    def enable(self, *keys):
        for key in keys:
            response = set_enabled(self.admin_api, key)
            self.assertEqual(response.status_code, 200, response.data)

    def test_default_off_independent_and_shared_auth_is_not_system_login(self):
        status = self.admin_api.get(reverse('inbound-masterdata-configs'))
        self.assertEqual(status.data, {'code': 0, 'data': {**dict.fromkeys(INPUTS, {'enabled': False}), 'can_manage': True}})
        for key in INPUTS:
            self.assertEqual(self.post_data(key).status_code, 503)
        self.enable('product')
        self.assertEqual(self.post_data('product').status_code, 201)
        self.assertEqual(self.post_data('supplier').status_code, 503)
        self.assertEqual(set_enabled(self.admin_api, 'product', False).status_code, 200)
        self.assertEqual(self.post_data('product').status_code, 503)
        self.enable('product')
        self.assertEqual(self.post_data('product').data['data']['action'], 'unchanged')
        jwt = client_with_token(RefreshToken.for_user(self.admin).access_token)
        self.assertEqual(jwt.post(reverse('inbound-masterdata-product'), REQUEST_EXAMPLES['product'], format='json').status_code, 401)
        self.assertEqual(self.external.get(reverse('inbound-masterdata-manifest')).status_code, 401)
        self.assertEqual(set_config(self.admin_api, password=TEST_PASSWORD).status_code, 200)
        expired = self.post_data('product')
        self.assertEqual(expired.status_code, 401)
        self.assertIn('Bearer', expired['WWW-Authenticate'])

    def test_menu_allows_read_but_not_toggle(self):
        user = get_user_model().objects.create(username='integration-reader')
        client = admin_client(user)
        self.assertEqual(client.get(reverse('inbound-masterdata-manifest')).status_code, 403)
        menu, _ = Menu.objects.get_or_create(code='sys.integration', defaults={'name': '集成'})
        role = Role.objects.create(code='masterdata_read', name='集成只读')
        role.menus.add(menu)
        user.roles.add(role)
        self.assertEqual(client.get(reverse('inbound-masterdata-manifest')).status_code, 200)
        self.assertFalse(client.get(reverse('inbound-masterdata-configs')).data['data']['can_manage'])
        self.assertEqual(set_enabled(client, 'personnel').status_code, 403)
        self.assertEqual(set_enabled(self.admin_api, 'other').status_code, 404)
        self.assertEqual(set_enabled(self.admin_api, 'product', 'true').status_code, 400)

    def test_four_models_receive_business_fields_and_noop_retries(self):
        self.enable(*INPUTS)
        Dept.objects.create(name='虚构质检部', code='000002')
        payloads = {
            'product': {'drawing_no': 'A-001', 'status': 'ENABLED', 'remark': '样例产品'},
            'supplier': {'payment_terms': '30 天', 'bank_name': '样例银行', 'order_acceptance_method': '邮件',
                         'phone': '000-0001', 'email': 'supplier@example.com', 'quotation_enabled': False},
            'personnel': {'dept_code': '000002', 'phone': '000-0002', 'email': 'personnel@example.com'},
            'process': {'code': '000061', 'remark': '过程检验定义'},
        }
        for key, extra in payloads.items():
            with self.subTest(key=key):
                created = self.post_data(key, **extra)
                self.assertEqual(created.status_code, 201, created.data)
                replay = self.post_data(key, **extra)
                self.assertEqual(replay.status_code, 200, replay.data)
                self.assertEqual(replay.data['data'], {**created.data['data'], 'action': 'unchanged'})
        product = Material.objects.get()
        self.assertEqual((product.unit, product.drawing_no, product.status, product.remark), ('片', 'A-001', 'ENABLED', '样例产品'))
        # 早期 MES 快照来源字段已随数据库列一并删除。
        for retired in ('mes_source_id', 'mes_model', 'mes_category', 'mes_source_type', 'mes_color', 'mes_size'):
            self.assertFalse(hasattr(product, retired), retired)
        self.assertFalse(product.is_free_pass)
        supplier = Supplier.objects.get()
        self.assertEqual((supplier.payment_terms, supplier.bank_name, str(supplier.tax_rate)), ('30 天', '样例银行', '13.00'))
        self.assertFalse(supplier.quotation_enabled)
        self.assertEqual(Personnel.objects.get().dept.code, '000002')
        self.assertEqual(ProcessStep.objects.get().code, '000061')
        self.assertFalse(get_user_model().objects.filter(personnel__isnull=False).exists())
        self.assertEqual(InboundLog.objects.count(), 4)
        # 监控明细要展示本次传递的字段；投递标识与令牌仍不得落入回执。
        text = json.dumps(list(InboundLog.objects.values()), default=str, ensure_ascii=False)
        for forbidden in ('supplier-001-r1', 'product-001-r1', self.token):
            self.assertNotIn(forbidden, text)
        for recorded in ('personnel@example.com', '000-0001', '样例银行'):
            self.assertIn(recorded, text)

    def test_patchable_owned_fields_keep_omitted_and_qms_values_and_stale_retry_is_noop(self):
        self.enable('product')
        create = self.post_data('product', drawing_no='P-001')
        self.assertEqual(create.status_code, 201, create.data)
        product = Material.objects.get()
        # 只改 QMS 专属质量属性，不改受管字段，保证后续按原报文可以更新。
        Material.objects.filter(pk=product.pk).update(is_free_pass=True, brand='保留品牌', aql_level='A')
        edited = self.post_data('product', data={'code': product.code, 'name': '修改后', 'unit': '片',
                                                 'status': 'DISABLED', 'request_id': 'edit-2'})
        self.assertEqual(edited.status_code, 200, edited.data)
        self.assertEqual(edited.data['data']['action'], 'updated')
        product.refresh_from_db()
        self.assertEqual(product.status, 'DISABLED')
        # 用当前受管原文重放：内容一致应识别为重试或无变更。
        replay = self.post_data('product', data={'code': product.code, 'name': '修改后', 'unit': '片',
                                                 'status': 'DISABLED', 'drawing_no': 'P-001'})
        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(replay.data['data']['action'], 'unchanged')
        product.refresh_from_db()
        self.assertEqual((product.name, product.drawing_no, product.status), ('修改后', 'P-001', 'DISABLED'))
        self.assertEqual((product.brand, product.aql_level), ('保留品牌', 'A'))
        self.assertTrue(product.is_free_pass)
        self.assertGreaterEqual(product.history.count(), 2)
        self.assertEqual(set(product.history.values_list('history_change_reason', flat=True)), {'标准主数据入站'})
        self.assertEqual(self.post_data('product', name='参数不同').status_code, 409)
        # 已退役的来源标识不再是合法字段，直接按字段校验拒绝。
        retired = self.post_data('product', request_id='new-wrong-source', mes_source_id='different')
        self.assertEqual((retired.status_code, retired.data['code']), (400, 'invalid_payload'))
        Material.objects.filter(pk=product.pk).update(name='本地修改')
        locked = self.post_data('product', request_id='edit-3', name='不能覆盖')
        self.assertEqual(locked.status_code, 409, locked.data)
        product.refresh_from_db()
        self.assertEqual(product.name, '本地修改')

    def test_product_status_is_accepted_but_type_and_category_are_not(self):
        """状态可下发；物料类型与分类由 QMS 本地维护，报文带上即按未定义字段拒绝。"""
        from apps.masterdata.models import MaterialCategory
        category = MaterialCategory.objects.create(name='接口分类', code='API-CAT')
        self.enable('product')
        first = self.post_data('product', data={
            'code': 'API-P-001', 'name': '接口产品', 'unit': '片',
            'status': 'DRAFT', 'spec': '25x80', 'drawing_no': 'D-01', 'remark': '接口自测',
        })
        self.assertEqual(first.status_code, 201, first.data)
        product = Material.objects.get(code='API-P-001')
        self.assertEqual((product.status, product.spec, product.drawing_no), ('DRAFT', '25x80', 'D-01'))
        # 默认物料类型为原材料，分类为空。
        self.assertEqual(product.material_type, 'RAW')
        self.assertIsNone(product.category_id)
        keep = self.post_data('product', data={
            'code': 'API-P-001', 'name': '接口产品改名', 'unit': '片', 'request_id': 'api-p-2',
        })
        self.assertEqual(keep.status_code, 200, keep.data)
        product.refresh_from_db()
        self.assertEqual((product.name, product.status), ('接口产品改名', 'DRAFT'))
        enabled = self.post_data('product', data={
            'code': 'API-P-001', 'name': '接口产品改名', 'unit': '片', 'status': 'ENABLED', 'request_id': 'api-p-3',
        })
        self.assertEqual(enabled.status_code, 200, enabled.data)
        product.refresh_from_db()
        self.assertEqual(product.status, 'ENABLED')
        for field, value in (('material_type', 'SEMI'), ('category', category.pk)):
            with self.subTest(field=field):
                rejected = self.post_data('product', data={'code': 'API-P-001', 'name': '改名', 'unit': '片',
                                                           field: value, 'request_id': f'api-{field}'})
                self.assertEqual((rejected.status_code, rejected.data['code']), (400, 'invalid_payload'))

    def test_collisions_protect_legacy_and_cross_interface_codes(self):
        self.enable(*INPUTS)
        existing = Supplier.objects.create(code='Legacy-001', name='受保护的既有供应商')
        self.assertEqual(self.post_data('supplier', code=existing.code.upper()).status_code, 409)
        # 退役的 mes_source_id 已不属于契约：带上它按未定义字段拒绝，不再参与编码冲突判断。
        retired = self.post_data('supplier', code='NEW-001', mes_source_id='00042')
        self.assertEqual((retired.status_code, retired.data['code']), (400, 'invalid_payload'))
        self.assertEqual(self.post_data('personnel', code=existing.code).status_code, 409)
        self.assertTrue(BusinessCode.objects.filter(pk=existing.code.lower()).exists())
        existing.refresh_from_db()
        self.assertEqual(existing.name, '受保护的既有供应商')
        self.assertFalse(MasterDataInboundOwnership.objects.exists())
        self.assertEqual(self.post_data('process').status_code, 201)
        self.assertEqual(self.post_data('process', code='PROC-NEW', request_id='process-other').status_code, 409)

    def test_rejects_non_business_or_wrong_type_and_unsound_references(self):
        self.enable(*INPUTS)
        Dept.objects.create(name='一部', code='REPEATED')
        Dept.objects.create(name='二部', code='REPEATED')
        Dept.objects.create(name='停用部', code='DISABLED', is_active=False)
        for key, extra in (
            ('product', {'code': 1001}), ('product', {'mes_source_id': 10}), ('product', {'mes_model': 'P-1'}),
            ('product', {'is_free_pass': True}),
            ('product', {'name': '含\x00控制字符'}),
            ('supplier', {'portal_password': 'mock-secret'}), ('supplier', {'bank_account': 'mock-sensitive'}),
            ('supplier', {'tax_rate': '100.01'}), ('supplier', {'quotation_enabled': 'false'}),
            ('personnel', {'dept_code': 'REPEATED'}), ('personnel', {'dept_code': 'DISABLED'}),
            ('personnel', {'roles': ['permissions']}), ('process', {'is_active': 1}),
        ):
            with self.subTest(key=key, keys=extra.keys()):
                self.assertEqual(self.post_data(key, **extra).status_code, 400)
        self.assertFalse(MasterDataInboundOwnership.objects.exists())
        # 失败回执可保留已通过校验的字段，但必须剔除未知/敏感键名与密码类取值。
        text = json.dumps(list(InboundLog.objects.values('raw_payload')), default=str, ensure_ascii=False)
        for forbidden in ('portal_password', 'mock-secret', 'mock-sensitive', 'bank_account', 'roles'):
            self.assertNotIn(forbidden, text)

    def test_rejects_each_retired_product_key_even_with_previous_delivery_id(self):
        self.enable('product')
        self.assertEqual(self.post_data('product').status_code, 201)
        for field, value in {
            'mes_definition': {'physical': {'material': '玻璃'}}, 'brand': '示例', 'unit_convert': '1',
            'net_weight': '1.25', 'gross_weight': '2.50', 'mes_color': '透明', 'mes_size': 'S',
            # 2026-12 起 MES 来源字段也退役，不再接受外部写入。
            'mes_source_id': '00010001', 'mes_category': '光学片', 'mes_model': 'P-001', 'mes_source_type': '原料',
        }.items():
            with self.subTest(field=field):
                for request_id in (REQUEST_EXAMPLES['product']['request_id'], 'new-delivery'):
                    response = self.post_data('product', **{field: value, 'request_id': request_id})
                    self.assertEqual(response.status_code, 400, response.data)
                    self.assertEqual(response.data['code'], 'invalid_payload')
                    self.assertIn('non_field_errors', response.data['fields'])
        self.assertEqual(InboundLog.objects.filter(inspection_type='MD_PRODUCT', result_code=0).count(), 1)
        self.assertEqual(Material.objects.get().history.count(), 1)

    def test_audit_error_rolls_back_master_and_ownership_and_scrubs_exception(self):
        self.enable('supplier')
        with patch('apps.integration.masterdata_service.InboundLog.objects.create', side_effect=DatabaseError('private-row')):
            response = self.post_data('supplier')
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('private-row', str(response.data))
        self.assertFalse(Supplier.objects.exists())
        self.assertFalse(MasterDataInboundOwnership.objects.exists())

    def test_contract_matches_frontend_forms_and_database_columns(self):
        """接口字段必须与前端表单逐项一致，且都能落到数据库列上。"""
        # 期望顺序与各自表单的填写顺序一致。
        forms = {
            'product': ['code', 'name', 'spec', 'drawing_no', 'unit', 'status', 'remark'],
            'supplier': ['code', 'name', 'address', 'tax_rate', 'supplier_type', 'contact_name', 'phone', 'email',
                         'payment_terms', 'settlement_method', 'bank_name', 'order_acceptance_method', 'remark',
                         'quotation_enabled', 'is_active'],
            'personnel': ['code', 'name', 'dept_code', 'position', 'phone', 'email', 'remark', 'is_active'],
            'process': ['code', 'name', 'is_active', 'remark'],
        }
        for key, expected in forms.items():
            with self.subTest(key=key):
                serializer = INPUTS[key]()
                names = [name for name in serializer.fields if name != 'request_id']
                self.assertEqual(names, expected)
                columns = {field.name: field.column for field in serializer.Meta.model._meta.concrete_fields}
                # 部门按编码引用，落到 Dept 的外键列上。
                columns['dept_code'] = 'dept_id'
                for name in names:
                    column = columns[name]
                    self.assertIn(column, {field.column for field in serializer.Meta.model._meta.concrete_fields})

    def test_retired_product_snapshot_fields_are_not_in_contract(self):
        """MES 快照类历史字段不得再出现在任何入站契约里。"""
        retired = {'mes_source_id', 'mes_category', 'mes_model', 'mes_source_type', 'mes_color', 'mes_size',
                   'mes_definition', 'brand', 'unit_convert', 'net_weight', 'gross_weight'}
        for key, serializer in INPUTS.items():
            with self.subTest(key=key):
                self.assertFalse(retired & set(serializer().fields))

    def test_field_config_renames_and_disables_parameters(self):
        """参数字典：改名后旧名失效，关闭后报文带上即拒绝，接口调试文档同步变化。"""
        self.enable('product')
        first = self.post_data('product', data={'code': 'CFG-001', 'name': '配置前', 'unit': '片'})
        self.assertEqual(first.status_code, 201, first.data)

        # 改名 spec→specification，关闭 drawing_no。
        saved = self.admin_api.put(reverse('inbound-masterdata-field-config', args=['product']), {
            'fields': [
                {'field': 'code', 'enabled': True, 'external_name': 'code'},
                {'field': 'name', 'enabled': True, 'external_name': 'name'},
                {'field': 'spec', 'enabled': True, 'external_name': 'specification'},
                {'field': 'drawing_no', 'enabled': False, 'external_name': 'drawing_no'},
                {'field': 'unit', 'enabled': True, 'external_name': 'unit'},
            ],
        }, format='json')
        self.assertEqual(saved.status_code, 200, saved.data)
        names = [entry['field'] for entry in saved.data['data']['fields']]
        self.assertEqual(names, ['code', 'name', 'request_id', 'spec', 'drawing_no', 'unit', 'status', 'remark'])
        spec = next(entry for entry in saved.data['data']['fields'] if entry['field'] == 'spec')
        self.assertEqual((spec['external_name'], spec['enabled']), ('specification', True))

        # 用新名字提交成功，旧名字被当作未定义字段。
        renamed = self.post_data('product', data={'code': 'CFG-001', 'name': '配置后', 'unit': '片',
                                                  'specification': '20x20', 'request_id': 'cfg-2'})
        self.assertEqual(renamed.status_code, 200, renamed.data)
        self.assertEqual(renamed.data['data']['action'], 'updated')
        self.assertEqual(Material.objects.get(code='CFG-001').spec, '20x20')
        old_name = self.post_data('product', data={'code': 'CFG-001', 'name': '配置后', 'unit': '片',
                                                   'spec': '30x30', 'request_id': 'cfg-3'})
        self.assertEqual((old_name.status_code, old_name.data['code']), (400, 'invalid_payload'))
        # 关闭的字段带上同样拒绝。
        disabled = self.post_data('product', data={'code': 'CFG-001', 'name': '配置后', 'unit': '片',
                                                   'drawing_no': 'D-9', 'request_id': 'cfg-4'})
        self.assertEqual((disabled.status_code, disabled.data['code']), (400, 'invalid_payload'))

        # 文档与调试页面读取同一份配置。
        manifest = self.admin_api.get(reverse('inbound-masterdata-manifest')).data['data']['interfaces']
        product = next(item for item in manifest if item['key'] == 'product')
        self.assertEqual([entry['name'] for entry in product['fields']],
                         ['code', 'name', 'request_id', 'specification', 'unit', 'status', 'remark'])
        self.assertIn('specification', product['request_example'])
        self.assertNotIn('drawing_no', product['request_example'])

        # 恢复默认后旧名重新可用。
        restored = self.admin_api.delete(reverse('inbound-masterdata-field-config', args=['product']))
        self.assertEqual(restored.status_code, 200, restored.data)
        back = self.post_data('product', data={'code': 'CFG-001', 'name': '配置后', 'unit': '片',
                                               'spec': '30x30', 'request_id': 'cfg-5'})
        self.assertEqual(back.status_code, 200, back.data)
        self.assertEqual(Material.objects.get(code='CFG-001').spec, '30x30')

    def test_field_config_rejects_invalid_entries(self):
        """必填参数不能关闭、对外名不能重复也不能非法。"""
        url = reverse('inbound-masterdata-field-config', args=['supplier'])
        cases = [
            ([{'field': 'code', 'enabled': False}], 'code', '必填'),
            ([{'field': 'phone', 'external_name': '1bad'}], 'phone', '对外参数名'),
            ([{'field': 'not_a_field', 'enabled': True}], 'fields', '未定义'),
        ]
        for payload, key, keyword in cases:
            with self.subTest(key=key):
                response = self.admin_api.put(url, {'fields': payload}, format='json')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn(key, response.data['fields'])
                self.assertIn(keyword, str(response.data['fields'][key]))
        # 对外参数名与另一个字段撞车。
        for payload in ([{'field': 'name', 'external_name': 'code'}], [{'field': 'code', 'external_name': 'name'}]):
            with self.subTest(payload=payload):
                response = self.admin_api.put(url, {'fields': payload}, format='json')
                self.assertEqual(response.status_code, 400, response.data)
                self.assertIn('重复', str(response.data['fields']))
        self.assertEqual(self.admin_api.put(url, {'wrong': []}, format='json').status_code, 400)
        self.assertEqual(self.admin_api.get(reverse('inbound-masterdata-field-config', args=['other'])).status_code, 404)

    def test_manifest_request_response_examples_and_openapi_remain_in_sync(self):
        response = self.admin_api.get(reverse('inbound-masterdata-manifest'))
        self.assertEqual(response.status_code, 200)
        schema = SchemaGenerator(patterns=[
            path('api/v1/integration/inbound/', include('apps.integration.masterdata_urls')),
        ]).get_schema(public=True)
        for item in response.data['data']['interfaces']:
            key = item['key']
            serializer = INPUTS[key](data=item['request_example'])
            self.assertTrue(serializer.is_valid(), serializer.errors)
            operation = schema['paths'][item['path']]['post']
            self.assertEqual(operation['security'], [{'standardInboundBearer': []}])
            ref = operation['requestBody']['content']['application/json']['schema']['$ref'].split('/')[-1]
            fields = schema['components']['schemas'][ref]
            self.assertIs(fields['additionalProperties'], False)
            self.assertEqual(set(fields['properties']), {entry['name'] for entry in item['fields']})
            self.assertEqual(set(fields['required']), {entry['name'] for entry in item['fields'] if entry['required']})
            self.assertEqual(len(item['response_examples']), 3)
            self.assertIn('409', operation['responses'])
            for wire_field in serializer.fields:
                if wire_field not in ('dept_code', 'request_id'):
                    self.assertIsNotNone(serializer.Meta.model._meta.get_field(wire_field))
            if key == 'product':
                # 与产品信息定义表单逐项一致：编码、名称、物料类型、分类、规格、图号、基础单位、状态、备注。
                self.assertEqual(set(fields['properties']), {
                    'code', 'name', 'request_id', 'unit', 'spec', 'drawing_no', 'status', 'remark',
                })


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class MasterDataConcurrencyTests(TransactionTestCase):
    def test_two_deliveries_serialize_with_one_creation_and_receipt(self):
        admin = admin_client()
        self.assertEqual(set_config(admin, password=TEST_PASSWORD).status_code, 200)
        self.assertEqual(set_enabled(admin, 'supplier').status_code, 200)
        token = exchange().data['access_token']
        barrier = Barrier(2)

        def submit():
            try:
                barrier.wait(timeout=10)
                return client_with_token(token).post(reverse('inbound-masterdata-supplier'),
                                                     REQUEST_EXAMPLES['supplier'], format='json').status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(2) as executor:
            futures = [executor.submit(submit), executor.submit(submit)]
            self.assertEqual(sorted(f.result(timeout=15) for f in futures), [200, 201])
        self.assertEqual(Supplier.objects.count(), 1)
        self.assertEqual(InboundLog.objects.count(), 1)
