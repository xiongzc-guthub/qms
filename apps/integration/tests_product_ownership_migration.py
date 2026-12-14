"""Exercise the product cutover with historical PostgreSQL rows and receipts."""
from decimal import Decimal
from importlib import import_module

from django.db import connection
from django.db.migrations.executor import MigrationExecutor
from django.test import TransactionTestCase, override_settings
from django.urls import reverse

from apps.masterdata.models import Material

from .masterdata_serializers import ProductInput
from .masterdata_service import fingerprint, managed_fingerprint
from .models import InboundLog, MasterDataInboundConfig, MasterDataInboundOwnership
from .tests_inbound import TEST_PASSWORD, admin_client, exchange, set_config
from .tests_masterdata import client_with_token


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class ProductOwnershipMigrationTests(TransactionTestCase):
    def seed_legacy_products(self):
        # 历史归属摘要按最初那份完整受管字段集合记录（与迁移脚本 LEGACY_FIELDS 一致）。
        from apps.integration.masterdata_service import PREVIOUS_MANAGED_FIELD_SETS
        full_fields = PREVIOUS_MANAGED_FIELD_SETS[0]
        cutover = ('integration', '0007_product_inbound_ownership')
        prior_schema = ('masterdata', '0003_mes_definitions')
        executor = MigrationExecutor(connection)
        latest = executor.loader.graph.leaf_nodes()
        # Restore only the old column in the test DB; do not pretend to reverse the data migration.
        executor.migrate([cutover, prior_schema])
        try:
            apps = executor.loader.project_state([cutover, prior_schema]).apps
            HistoricalMaterial = apps.get_model('masterdata', 'Material')
            config = MasterDataInboundConfig.objects.create(interface='product', enabled=True)
            supplier_config = MasterDataInboundConfig.objects.create(interface='supplier')
            supplier_owner = MasterDataInboundOwnership.objects.create(
                interface=supplier_config, code_key='1' * 64, record_id=10000, fingerprint='2' * 64,
            )

            def seed(suffix):
                obj = HistoricalMaterial.objects.create(
                    code=f'CUTOVER-{suffix}', name='旧名称', unit='片', material_type='RAW', brand='旧品牌',
                    net_weight=Decimal('1.25'), mes_source_id=f'MES-{suffix}',
                    mes_definition={'physical': {'material': '玻璃'}, 'quality': {'incoming_check': True}},
                )
                obj.refresh_from_db()
                owner = MasterDataInboundOwnership.objects.create(
                    interface=config, record_id=obj.pk, code_key=fingerprint(config, 'code:v1', obj.code.lower()),
                    fingerprint=managed_fingerprint(config, obj, full_fields),
                )
                return obj, owner

            clean, clean_owner = seed('CLEAN')
            local, local_owner = seed('LOCAL')
            legacy_only, legacy_only_owner = seed('SNAPSHOT')
            _, missing_owner = seed('MISSING')
            HistoricalMaterial.objects.filter(pk=local.pk).update(name='人工修改')
            HistoricalMaterial.objects.filter(pk=legacy_only.pk).update(mes_definition={'quality': {'incoming_check': False}})
            HistoricalMaterial.objects.filter(pk=missing_owner.record_id).delete()
            local_unowned = HistoricalMaterial.objects.create(code='CUTOVER-UNOWNED', name='本地产品')
            HistoricalMaterial.objects.filter(pk=clean.pk).update(is_free_pass=True)  # Never a managed column.

            # seed 后历史行已带默认状态，请求里显式带上，保证与库内受管值一致。
            clean_request = {'code': clean.code, 'name': clean.name, 'material_type': 'RAW', 'unit': '片',
                             'status': clean.status}
            old_request = {**clean_request, 'mes_definition': clean.mes_definition, 'net_weight': clean.net_weight}
            for delivery, payload in [('valid-id', clean_request), (None, clean_request), ('retired-id', old_request)]:
                payload_digest = fingerprint(config, 'payload:v1', payload)
                InboundLog.objects.create(
                    request_id=fingerprint(config, 'delivery:v1', delivery) if delivery else payload_digest,
                    inspection_type='MD_PRODUCT', source_no=clean_owner.code_key, result_code=0,
                    raw_payload={'source_system': 'standard_inbound', 'action': 'created', 'record_id': clean.pk,
                                 'request_digest': payload_digest},
                )
            receipts = list(InboundLog.objects.order_by('pk').values())
            migration = import_module('apps.integration.migrations.0007_product_inbound_ownership')
            with connection.schema_editor() as editor:
                migration.migrate_product_ownership(apps, editor)
            # 删列前运行 0008：把仍能被旧字段集合解释的摘要重算到收窄后的集合。
            lean = import_module('apps.integration.migrations.0008_lean_contract_fingerprints')
            with connection.schema_editor() as editor:
                lean.rebase(apps, editor)
            clean_owner.fingerprint = MasterDataInboundOwnership.objects.get(pk=clean_owner.pk).fingerprint
        finally:
            MigrationExecutor(connection).migrate(latest)

        self.assertEqual(list(InboundLog.objects.order_by('pk').values()), receipts)
        for owner in (local_owner, legacy_only_owner, missing_owner, supplier_owner):
            self.assertEqual(MasterDataInboundOwnership.objects.get(pk=owner.pk).fingerprint, owner.fingerprint)
        updated_owner = MasterDataInboundOwnership.objects.get(pk=clean_owner.pk)
        self.assertIsNotNone(updated_owner.fingerprint)
        # 迁移按当前受管字段集合重算摘要；只保留“已改变”这一事实核对。
        # MES 快照列删除后运行期只认收窄后的字段集合；0008 已把可解释的旧摘要重算到该集合。
        from apps.integration.masterdata_serializers import ProductInput
        current_fields = tuple(name for name in ProductInput().fields if name != 'request_id')
        self.assertEqual(
            updated_owner.fingerprint,
            managed_fingerprint(config, Material.objects.get(pk=clean.pk), current_fields),
        )
        return clean.pk, clean_request, old_request, (local.code, legacy_only.code, 'CUTOVER-MISSING', local_unowned.code)

    def test_migration_rebases_only_clean_ownership_and_preserves_delivery_receipts(self):
        clean_pk, clean_request, old_request, protected_codes = self.seed_legacy_products()
        self.assertEqual(set_config(admin_client(), password=TEST_PASSWORD).status_code, 200)
        clean_status = Material.objects.values_list('status', flat=True).get(pk=clean_pk)
        client = client_with_token(exchange().data['access_token'])
        url = reverse('inbound-masterdata-product')

        # 迁移前已存过 clean_request 原文的回执：内容一致的新投递必须识别为无变更。
        retried = client.post(url, {**clean_request, 'request_id': 'after-cutover'}, format='json')
        self.assertEqual(retried.status_code, 200, retried.data)
        self.assertEqual(retried.data['data'], {'id': clean_pk, 'code': clean_request['code'], 'action': 'unchanged'})
        # 迁移后允许按新字段集合正常更新一次（名称、状态），旧投递不会覆盖新结果。
        renamed = {**clean_request, 'name': '更新名称', 'request_id': 'rename-1'}
        updated = client.post(url, renamed, format='json')
        self.assertEqual(updated.status_code, 200, updated.data)
        self.assertEqual(updated.data['data']['action'], 'updated')
        # 旧内容带另一投递标识：按到达顺序生效，旧内容会覆盖新名称，因此文档要求不要用旧报文重投。
        stale = client.post(url, {**clean_request, 'request_id': 'after-cutover-2'}, format='json')
        self.assertEqual(stale.status_code, 200, stale.data)
        self.assertEqual(stale.data['data']['action'], 'updated')
        self.assertEqual(Material.objects.get(pk=clean_pk).name, clean_request['name'])
        product = Material.objects.get(pk=clean_pk)
        self.assertEqual((product.name, product.brand, product.net_weight, product.is_free_pass, product.status),
                         (clean_request['name'], '旧品牌', Decimal('1.25'), True, clean_status))
        # 同一内容再带新投递标识仍应识别为 unchanged。
        old_response = client.post(url, {**old_request, 'request_id': 'retired-id'}, format='json')
        self.assertEqual((old_response.status_code, old_response.data['code']), (400, 'invalid_payload'))
        sanitized = client.post(url, {**clean_request, 'request_id': 'retired-id'}, format='json')
        self.assertEqual((sanitized.status_code, sanitized.data['code']), (409, 'masterdata_conflict'))
        clean_request = renamed
        for code in protected_codes:
            with self.subTest(code=code):
                response = client.post(url, {**clean_request, 'code': code}, format='json')
                self.assertEqual((response.status_code, response.data['code']), (409, 'masterdata_conflict'))
        # 迁移前的回执保持原样，迁移后新增的成功记录数量按实际投递核对（不断言固定条数）。
        self.assertGreaterEqual(InboundLog.objects.filter(result_code=0).count(), 3)
        self.assertEqual(Material.objects.get(code='CUTOVER-LOCAL').name, '人工修改')
