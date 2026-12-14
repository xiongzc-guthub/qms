"""接口管理 -> 接口监控：接口清单、执行明细、权限与菜单迁移的回归测试。

只在隔离 PostgreSQL 上运行：
    QMS_DB_NAME=<unique> QMS_DB_HOST=127.0.0.1 QMS_DB_PORT=55584 \
    QMS_DB_USER=integration_qa QMS_DB_PASSWORD= manage.py test apps.integration.tests_interfaces
"""
from datetime import timedelta
from importlib import import_module

from django.apps import apps as django_apps
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import Menu, Role

from . import interface_monitor as monitor
from .inbound_service import INSPECTION_TYPE
from .models import (
    InboundLog,
    MasterDataInboundConfig,
    OutboundConfig,
    OutboundEvent,
    OutboundReceipt,
    PurchaseArrivalConfig,
    StandardInboundAuthConfig,
)

# 仅用于隔离测试的固定假值，不是运行环境凭证。
LEAKY_PASSWORD = 'never-return-this-password'
LEAKY_TOKEN = 'never-return-this-token'
LEAKY_EXTERNAL_ID = 'secret-external-id-0001'
CONFIG_INPUT = {'target_system': 'MES', 'target_url': 'https://example.test/qc/receive',
                'field_mapping': {'docNo': 'inspection_no', 'judge': 'result', 'qty': 'received_qty'}}
MENU_CODES = ('sys.integration.config', 'sys.integration.debug', 'sys.integration.monitor')


def user_client(user=None, **kwargs):
    client = APIClient()
    client.force_authenticate(user or get_user_model().objects.create_user(**kwargs))
    return client


def granted_client(codes=MENU_CODES):
    """给新账号分配指定权限点；返回 (账号, 客户端)。"""
    user = get_user_model().objects.create_user(username=f'integration-reader-{abs(hash(codes))}')
    role = Role.objects.create(code=f'role-{abs(hash(codes))}', name=f'集成只读{abs(hash(codes))}')
    for code in codes:
        menu, _ = Menu.objects.get_or_create(code=code, defaults={'name': code, 'menu_type': 'MENU'})
        role.menus.add(menu)
    user.roles.add(role)
    return user, user_client(user)


class _Editor:
    """迁移函数只需要 schema_editor.connection.alias，这里给默认库即可。"""

    connection = connection


def _editor():
    return _Editor()


def log(inspection_type=INSPECTION_TYPE, *, result_code=0, source_no='ref-0001', raw=None, minutes=0):
    """minutes 为负表示更早；auto_now_add 之后显式覆盖时间，用于验证「最后状态」。"""
    record = InboundLog.objects.create(
        request_id=f'request-{InboundLog.objects.count() + 1}-{inspection_type}-{result_code}',
        inspection_type=inspection_type, source_no=source_no, result_code=result_code,
        raw_payload=raw if raw is not None else {},
    )
    if minutes:
        InboundLog.objects.filter(pk=record.pk).update(created_at=timezone.now() + timedelta(minutes=minutes))
    return record


@override_settings(ROOT_URLCONF='apps.integration.outbound_urls')
class InterfaceListTests(TestCase):
    def setUp(self):
        self.list_url = reverse('integration-interfaces')
        self.admin = get_user_model().objects.create(username='integration-admin', is_superuser=True)
        self.api = user_client(self.admin)

    def rows(self, **params):
        response = self.api.get(self.list_url, params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def test_default_switches_are_off_and_rows_follow_configuration(self):
        page = self.rows()
        self.assertEqual(set(page), {'records', 'total', 'current', 'pageSize'})
        self.assertEqual(page['total'], 6)
        by_key = {row['key']: row for row in page['records']}
        self.assertEqual(list(by_key), ['unified-auth', 'masterdata-product', 'masterdata-supplier',
                                        'masterdata-personnel', 'masterdata-process', 'purchase-arrivals'])
        for key, row in by_key.items():
            with self.subTest(key=key):
                self.assertFalse(row['enabled'])
                self.assertEqual(row['direction'], 'INBOUND')
                self.assertEqual(row['method'], 'POST')
                self.assertEqual((row['success_count'], row['failure_count']), (0, 0))
                self.assertEqual((row['last_status'], row['last_at'], row['last_error']), ('', None, ''))
        self.assertEqual(by_key['unified-auth']['group'], '公共鉴权')
        self.assertEqual(by_key['unified-auth']['name'], '统一鉴权')
        self.assertEqual(by_key['unified-auth']['path'], '/api/v1/integration/inbound/token/')
        self.assertEqual(by_key['masterdata-product']['group'], '基础数据')
        self.assertEqual(by_key['masterdata-product']['name'], '产品信息')
        self.assertEqual(by_key['purchase-arrivals']['group'], '检验管理')
        self.assertEqual(by_key['purchase-arrivals']['name'], '采购到货接收')
        self.assertEqual(by_key['purchase-arrivals']['path'], '/api/v1/integration/mes/purchase-arrivals/')

    def test_switches_drive_enabled_flag(self):
        auth, _ = StandardInboundAuthConfig.objects.get_or_create(pk=StandardInboundAuthConfig.SINGLETON_ID)
        auth.enabled = True
        auth.save(update_fields=['enabled'])
        PurchaseArrivalConfig.objects.create(pk=PurchaseArrivalConfig.SINGLETON_ID, enabled=True)
        MasterDataInboundConfig.objects.create(interface='product', enabled=True)
        MasterDataInboundConfig.objects.create(interface='process', enabled=False)
        by_key = {row['key']: row['enabled'] for row in self.rows()['records']}
        self.assertEqual(by_key, {
            'unified-auth': True, 'masterdata-product': True, 'masterdata-supplier': False,
            'masterdata-personnel': False, 'masterdata-process': False, 'purchase-arrivals': True,
        })

    def test_outbound_configs_each_become_one_row(self):
        first = OutboundConfig.objects.create(**CONFIG_INPUT, is_active=True)
        second = OutboundConfig.objects.create(
            **CONFIG_INPUT | {'target_system': 'ERP'}, is_active=False)
        page = self.rows()
        self.assertEqual(page['total'], 8)
        outbound = {row['key']: row for row in page['records'] if row['group'] == '出站配置'}
        self.assertEqual(set(outbound), {monitor.outbound_key(first), monitor.outbound_key(second)})
        self.assertEqual(list(outbound), [monitor.outbound_key(first), monitor.outbound_key(second)])
        row = outbound[monitor.outbound_key(first)]
        self.assertEqual((row['name'], row['direction'], row['enabled']), ('MES 出站', 'OUTBOUND', True))
        self.assertEqual(row['path'], CONFIG_INPUT['target_url'])
        self.assertFalse(outbound[monitor.outbound_key(second)]['enabled'])
        # 新键形如 outbound-<pk>-<小写目标系统>，前端据此拼执行明细地址。
        self.assertRegex(monitor.outbound_key(first), r'^outbound-\d+-mes$')

    def test_counts_and_last_status_come_from_inbound_logs(self):
        log(result_code=0, raw={'source_system': 'mes', 'arrival_id': 7, 'fingerprint': 'x'}, minutes=-30)
        log(result_code=0, raw={'source_system': 'mes', 'arrival_id': 8, 'fingerprint': 'y'}, minutes=-25)
        log(result_code=400, raw={'source_system': 'mes', 'error_code': 'invalid_payload',
                                  'error_detail': '请求字段未通过校验。（received_qty：不能小于 0）'}, minutes=-20)
        # 其它接口的留痕不应串到采购到货行。
        log(inspection_type='MD_PRODUCT', result_code=500, raw={'error_detail': '不该出现'})
        row = next(row for row in self.rows()['records'] if row['key'] == 'purchase-arrivals')
        self.assertEqual((row['success_count'], row['failure_count']), (2, 1))
        self.assertEqual(row['last_status'], 'FAILED')
        self.assertEqual(row['last_error'], '请求字段未通过校验。（received_qty：不能小于 0）')
        self.assertIsNotNone(row['last_at'])

    def test_success_after_failure_clears_last_error(self):
        log(result_code=422, raw={'error_detail': '存档不可用。'}, minutes=-20)
        log(result_code=0, raw={'source_system': 'mes', 'arrival_id': 9}, minutes=-10)
        row = next(row for row in self.rows()['records'] if row['key'] == 'purchase-arrivals')
        self.assertEqual(row['last_status'], 'SUCCESS')
        self.assertEqual(row['last_error'], '')

    def test_filters_pagination_and_invalid_query(self):
        page = self.rows(direction='OUTBOUND')
        self.assertEqual(page['total'], 0)
        self.assertEqual(self.rows(direction='INBOUND')['total'], 6)
        log(result_code=400, raw={'error_detail': '失败一次。'})
        self.assertEqual(self.rows(status='FAILED')['total'], 1)
        self.assertEqual(self.rows(status='SUCCESS')['total'], 0)
        self.assertEqual(self.rows(search='采购')['total'], 1)
        self.assertEqual(self.rows(search='INBOUND')['total'], 6)
        self.assertEqual(self.rows(search='nothing')['total'], 0)
        paged = self.rows(pageSize=2)
        self.assertEqual((paged['total'], paged['current'], paged['pageSize'], len(paged['records'])), (6, 1, 2, 2))
        second = self.rows(pageSize=2, page=3)
        self.assertEqual((second['current'], len(second['records'])), (3, 2))
        self.assertEqual(self.api.get(self.list_url, {'direction': 'SIDEWAYS'}).status_code, 400)
        self.assertEqual(self.api.get(self.list_url, {'status': 'RECEIVED'}).status_code, 400)


@override_settings(ROOT_URLCONF='apps.integration.outbound_urls')
class InterfaceExecutionTests(TestCase):
    def setUp(self):
        self.admin = get_user_model().objects.create(username='execution-admin', is_superuser=True)
        self.api = user_client(self.admin)

    def url(self, key):
        return reverse('integration-interface-executions', args=[key])

    def rows(self, key, **params):
        response = self.api.get(self.url(key), params)
        self.assertEqual(response.status_code, 200, response.data)
        return response.data['data']

    def test_purchase_arrival_details_expose_safe_reason_not_payload(self):
        log(result_code=400, source_no='hashed-reference', minutes=-10, raw={
            'source_system': 'mes', 'error_code': 'invalid_payload',
            'error_detail': '请求字段未通过校验。（material_code：未匹配唯一启用的物料编码。）',
            'password': LEAKY_PASSWORD, 'token': LEAKY_TOKEN,
        })
        log(result_code=0, source_no='hashed-reference', minutes=-5, raw={
            'source_system': 'mes', 'arrival_id': 12, 'fingerprint': 'digest-only',
        })
        page = self.rows('purchase-arrivals')
        self.assertEqual(page['total'], 2)
        succeeded, failed = page['records']
        self.assertEqual(failed['status'], 'FAILED')
        self.assertEqual(failed['error'], '请求字段未通过校验。（material_code：未匹配唯一启用的物料编码。）')
        self.assertEqual(failed['source_ref'], 'hashed-reference')
        self.assertEqual(failed['fields'], {})
        self.assertEqual((succeeded['status'], succeeded['error']), ('SUCCESS', ''))
        self.assertEqual(succeeded['source_ref'], '到货记录 #12')
        # 技术摘要（fingerprint/source_system）不是业务字段，不回放。
        self.assertEqual(succeeded['fields'], {})
        self.assertIsNotNone(succeeded['occurred_at'])
        for leak in (LEAKY_PASSWORD, LEAKY_TOKEN, 'digest-only', 'error_code'):
            self.assertNotIn(leak, str(page))

    def test_masterdata_execution_shows_transmitted_fields(self):
        """基础数据执行明细展示本次传递的字段，但不回放投递标识与来源标识。"""
        log('MD_SUPPLIER', result_code=0, raw={'source_system': 'standard_inbound', 'action': 'created', 'record_id': 108,
                                'request_digest': 'digest-only',
                                'fields': {'code': 'QA-S-1', 'name': '样例供应商', 'tax_rate': '13.00',
                                           'contact_name': '张三'}})
        page = self.rows('masterdata-supplier')
        record = page['records'][0]
        self.assertEqual(record['fields'], {'code': 'QA-S-1', 'name': '样例供应商', 'tax_rate': '13.00',
                                            'contact_name': '张三'})
        self.assertEqual(record['source_ref'], '业务记录 #108')
        for leak in ('digest-only', 'standard_inbound', 'request_digest'):
            self.assertNotIn(leak, str(page))

    def test_execution_marks_receipts_without_field_snapshot(self):
        """早期留痕没有字段快照，需明确标记，避免被当成功能异常。"""
        log('MD_SUPPLIER', result_code=0, raw={'source_system': 'standard_inbound', 'action': 'created',
                                                'record_id': 120, 'request_digest': 'digest-only'})
        log('MD_SUPPLIER', result_code=0, raw={'source_system': 'standard_inbound', 'action': 'created',
                                                'record_id': 123, 'fields': {'code': 'QA-S-2'}})
        records = {record['source_ref']: record for record in self.rows('masterdata-supplier')['records']}
        self.assertEqual(len(records), 2)
        # 新记录带字段快照；旧的只存摘要，标记为未记录字段。
        current = next(record for record in records.values() if record['fields'])
        legacy = next(record for record in records.values() if not record['fields'])
        self.assertEqual(current['fields'], {'code': 'QA-S-2'})
        self.assertTrue(current['fields_recorded'])
        self.assertFalse(legacy['fields_recorded'])

    def test_status_filter_and_pagination(self):
        for _ in range(3):
            log(result_code=0, raw={'source_system': 'mes', 'arrival_id': 1})
        log(result_code=400, raw={'error_detail': '失败一次。'})
        self.assertEqual(self.rows('purchase-arrivals')['total'], 4)
        self.assertEqual(self.rows('purchase-arrivals', status='FAILED')['total'], 1)
        self.assertEqual(self.rows('purchase-arrivals', status='SUCCESS')['total'], 3)
        paged = self.rows('purchase-arrivals', pageSize=3)
        self.assertEqual((paged['total'], paged['current'], paged['pageSize'], len(paged['records'])), (4, 1, 3, 3))
        self.assertEqual(len(self.rows('purchase-arrivals', pageSize=3, page=2)['records']), 1)
        self.assertEqual(self.api.get(self.url('purchase-arrivals'), {'status': 'RECEIVED'}).status_code, 400)

    def test_unified_auth_details_never_return_credentials(self):
        log(inspection_type='TOKEN_EXCHANGE', result_code=401, raw={
            'source_system': 'standard_inbound', 'error_code': 'invalid_credential',
            'error_detail': '接口账号或密码无效。',
        })
        page = self.rows('unified-auth')
        self.assertEqual(page['total'], 1)
        row = page['records'][0]
        self.assertEqual(row['status'], 'FAILED')
        self.assertEqual(row['error'], '接口账号或密码无效。')
        self.assertEqual(row['fields'], {})
        self.assertNotIn(LEAKY_PASSWORD, str(page))

    def test_master_data_details_keep_business_fields_only(self):
        log(inspection_type='MD_SUPPLIER', result_code=0, raw={
            'source_system': 'standard_inbound', 'action': 'created', 'record_id': 41,
            'request_digest': 'digest', 'bank_account': '6222-not-returned',
            'payment_terms': '30 天',
        })
        page = self.rows('masterdata-supplier')
        self.assertEqual(page['total'], 1)
        row = page['records'][0]
        self.assertEqual(row['source_ref'], '业务记录 #41')
        self.assertEqual(row['fields'], {'payment_terms': '30 天'})
        self.assertNotIn('not-returned', str(page))
        self.assertNotIn('request_digest', str(page))

    def test_outbound_details_return_mapped_payload_and_receipt_summary(self):
        self.api.post(reverse('integration-outbound-configs'), CONFIG_INPUT, format='json')
        config = OutboundConfig.objects.get()
        event = OutboundEvent.objects.create(event_type='IQC_COMPLETED', source_id=1, source_no='IQC-TEST')
        OutboundReceipt.objects.create(
            event=event, config=config, target_system=config.target_system, target_url=config.target_url,
            status='SIMULATED_FAILED', payload={'docNo': 'IQC-TEST', 'judge': 'NG', 'qty': 7},
            receipt={'simulated': True, 'accepted': False, 'code': 'SIMULATED_REJECTED', 'reason': '样例拒收'},
            error='模拟接收方返回失败。',
        )
        page = self.rows(monitor.outbound_key(config))
        self.assertEqual(page['total'], 1)
        row = page['records'][0]
        self.assertEqual((row['status'], row['error']), ('FAILED', '模拟接收方返回失败。'))
        self.assertEqual(row['source_ref'], 'IQC-TEST')
        self.assertEqual(row['fields'], {
            'docNo': 'IQC-TEST', 'judge': 'NG', 'qty': '7', 'reason': '样例拒收',
        })
        self.assertNotIn('simulated', row['fields'])
        # 出站配置行同样汇总回执统计。
        summary = next(row for row in self.api.get(reverse('integration-interfaces')).data['data']['records']
                       if row['key'] == monitor.outbound_key(config))
        self.assertEqual((summary['failure_count'], summary['last_status']), (1, 'FAILED'))
        self.assertEqual(summary['last_error'], '模拟接收方返回失败。')

    def test_field_values_are_truncated_and_limited(self):
        wide = {f'field_{index}': '值' for index in range(80)}
        wide['long'] = 'x' * 900
        log(inspection_type='MD_PRODUCT', result_code=0, raw=wide | {'record_id': 3})
        fields = self.rows('masterdata-product')['records'][0]['fields']
        self.assertEqual(len(fields), monitor.FIELD_COUNT_LIMIT)
        self.assertLessEqual(len(fields['field_0']), monitor.FIELD_VALUE_LIMIT)

    def test_unknown_and_malformed_keys_are_rejected(self):
        for key in ('unknown-interface', 'outbound-999-mes', 'x' * 101):
            with self.subTest(key=key):
                response = self.api.get(self.url(key))
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response.data['code'], 'invalid_interface')

    def test_legacy_monitor_endpoint_still_works_and_is_deprecated(self):
        log(result_code=0, raw={'source_system': 'mes', 'arrival_id': 1})
        response = self.api.get(reverse('integration-monitor'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['data']['total'], 1)
        # 旧接口只标注废弃，不改变行为；新接口单独暴露。
        from drf_spectacular.generators import SchemaGenerator
        from django.urls import include, path
        schema = SchemaGenerator(patterns=[
            path('api/v1/integration/', include('apps.integration.outbound_urls')),
        ]).get_schema(public=True)
        self.assertIs(schema['paths']['/api/v1/integration/monitor/']['get']['deprecated'], True)
        self.assertIn('/api/v1/integration/interfaces/', schema['paths'])
        self.assertIn('/api/v1/integration/interfaces/{key}/executions/', schema['paths'])


@override_settings(ROOT_URLCONF='apps.integration.outbound_urls')
class InterfacePermissionTests(TestCase):
    def setUp(self):
        self.list_url = reverse('integration-interfaces')
        self.detail_url = reverse('integration-interface-executions', args=['purchase-arrivals'])

    def test_every_child_menu_code_is_accepted(self):
        for code in MENU_CODES:
            with self.subTest(code=code):
                _, api = granted_client((code,))
                self.assertEqual(api.get(self.list_url).status_code, 200)
                self.assertEqual(api.get(self.detail_url).status_code, 200)
                self.assertEqual(api.get(reverse('integration-monitor')).status_code, 200)

    def test_parent_menu_code_still_accepted_for_legacy_roles(self):
        _, api = granted_client(('sys.integration',))
        self.assertEqual(api.get(self.list_url).status_code, 200)
        self.assertEqual(api.get(self.detail_url).status_code, 200)

    def test_unrelated_menu_or_missing_account_is_forbidden(self):
        _, api = granted_client(())
        self.assertEqual(api.get(self.list_url).status_code, 403)
        self.assertEqual(api.get(self.detail_url).status_code, 403)
        self.assertEqual(APIClient().get(self.list_url).status_code, 401)
        user, api = granted_client(('sys.integration.monitor',))
        user.is_active = False
        user.save(update_fields=['is_active'])
        self.assertEqual(api.get(self.list_url).status_code, 403)

    def test_read_only_methods(self):
        _, api = granted_client(('sys.integration.monitor',))
        self.assertEqual(api.post(self.list_url, {}, format='json').status_code, 405)
        self.assertEqual(api.post(self.detail_url, {}, format='json').status_code, 405)


class InterfaceMenuMigrationTests(TestCase):
    """直接执行迁移函数，确认菜单结构与角色授权都被正确复制。"""

    def run_forward(self):
        module = import_module('apps.core.migrations.0022_integration_management_menus')
        module.forward(django_apps, _editor())

    def test_children_parent_and_grants(self):
        # 迁移自带的初始数据已给 admin 建好一批菜单，这里只比较接口管理相关部分。
        admin = Role.objects.get(code='admin')
        admin.menus.clear()
        legacy_role = Role.objects.create(code='LEGACY', name='旧集成角色')
        other = Role.objects.create(code='OTHER', name='无集成角色')
        root, _ = Menu.objects.get_or_create(code='sys', defaults={'name': '系统管理'})
        parent, _ = Menu.objects.get_or_create(code='sys.integration', defaults={
            'name': '接口功能', 'path': '/sys/integration', 'parent': root, 'sort': 8,
        })
        legacy_role.menus.add(parent)
        self.run_forward()
        parent.refresh_from_db()
        self.assertEqual((parent.name, parent.path, parent.menu_type), ('接口管理', '/sys/integration', 'MENU'))
        children = {menu.code: menu for menu in Menu.objects.filter(parent=parent)}
        self.assertEqual(set(children), set(MENU_CODES))
        self.assertEqual([(menu.code, menu.name, menu.path, menu.sort) for menu in
                          Menu.objects.filter(parent=parent).order_by('sort')], [
            ('sys.integration.config', '接口配置', '/sys/integration', 1),
            ('sys.integration.debug', '接口调试', '/sys/integration/debug', 2),
            ('sys.integration.monitor', '接口监控', '/sys/integration/monitor', 3),
        ])
        self.assertTrue(all(menu.menu_type == 'MENU' for menu in children.values()))
        # 已有授权原样复制，未授权的角色不会凭空获得权限。
        self.assertEqual(set(legacy_role.menus.values_list('code', flat=True)),
                         {'sys.integration', *MENU_CODES})
        self.assertEqual(set(other.menus.values_list('code', flat=True)), set())
        admin = Role.objects.get(code='admin')
        self.assertEqual(set(admin.menus.values_list('code', flat=True)), {'sys.integration', *MENU_CODES})
        # 迁移可重复执行（幂等）。
        self.run_forward()
        self.assertEqual(Menu.objects.filter(code__in=MENU_CODES).count(), 3)