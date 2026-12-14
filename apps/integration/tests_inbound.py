"""Run explicitly: manage.py test apps.integration.tests_inbound (isolated DB)."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, UTC
from io import StringIO
from threading import Barrier
from unittest import skipUnless
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core import signing
from django.core.management import call_command, CommandError
from django.db import DatabaseError, connection, connections
from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.test import APIClient, APIRequestFactory, APITestCase
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from apps.iqc_execution.models import IncomingInspection, PurchaseArrival
from apps.masterdata.models import Material, Supplier

from . import inbound_service
from .inbound_credentials import (
    EXCHANGE_LIMIT, TOKEN_AUDIENCE, TOKEN_SALT, TOKEN_TTL,
    StandardInboundAuthentication, StandardInboundPrincipal,
)
from .inbound_service import ACTOR_USERNAME, INSPECTION_TYPE, is_inbound_actor
from .models import InboundLog, PurchaseArrivalConfig, StandardInboundAuthConfig

# 仅用于隔离测试的固定模拟值，不是运行环境凭证。
TEST_ACCOUNT = 'mes-fixture'
TEST_PASSWORD = 'fixture-inbound-password'
OLD_STATIC_TOKEN = 'fixture-old-static-' + 'x' * 32


def admin_client(user=None):
    client = APIClient()
    client.force_authenticate(user or get_user_model().objects.create(username='inbound-test-admin', is_superuser=True))
    return client


def set_config(client, **updates):
    return client.put(reverse('inbound-auth-config'),
                      {'enabled': True, 'account': TEST_ACCOUNT, **updates}, format='json')


def set_receiver(client, enabled):
    return client.put(reverse('mes-purchase-arrival-config'), {'enabled': enabled}, format='json')


def exchange(*, url_name='inbound-token', **updates):
    return APIClient().post(reverse(url_name), {'account': TEST_ACCOUNT, 'password': TEST_PASSWORD, **updates},
                            format='json')


def setup_service(client):
    config = set_config(client, password=TEST_PASSWORD)
    assert config.status_code == 200, config.data
    receiver = set_receiver(client, True)
    assert receiver.status_code == 200, receiver.data
    issued = exchange()
    assert issued.status_code == 200, issued.data
    return issued.data['access_token']


def request_data(**changes):
    return {
        "external_id": "arr-demo-001",
        "po_number": "PO-DEMO-001",
        "material_code": "000051",
        "supplier_code": "SUP-DEMO",
        "received_qty": 120,
        "received_at": "2026-12-10T08:15:42+08:00",
        **changes,
    }


def fixtures():
    call_command("create_inbound_service_actor", stdout=StringIO())
    Material.objects.create(code="000051", name="隔离物料", status="ENABLED")
    Supplier.objects.create(code="SUP-DEMO", name="隔离供应商", is_active=True)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class InboundPurchaseArrivalTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        fixtures()
        cls.admin = get_user_model().objects.create(username="inbound-test-admin", is_superuser=True, is_staff=True)

    def setUp(self):
        self.url = reverse("mes-purchase-arrival")
        self.mes_token = setup_service(admin_client(self.admin))
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {self.mes_token}")

    def test_creates_purchase_arrival_in_unsampled_queue_with_actual_time(self):
        result = self.client.post(self.url, request_data(project_name="示例项目", expected_date="2026-12-11"), format="json")
        self.assertEqual(result.status_code, 201, result.data)
        row = PurchaseArrival.objects.get()
        self.assertEqual(result.data, {"code": 0, "data": {
            "id": row.pk, "external_id": "arr-demo-001", "source_system": "mes", "created": True,
        }})
        self.assertEqual(row.material.code, "000051")
        self.assertEqual(row.supplier_code, "SUP-DEMO")
        self.assertEqual(row.supplier_name, "隔离供应商")
        self.assertEqual(row.received_at, datetime(2026, 12, 10, 0, 15, 42, tzinfo=UTC))
        self.assertEqual(str(row.expected_date), "2026-12-11")
        self.assertEqual(row.created_by.username, ACTOR_USERNAME)
        self.assertTrue(is_inbound_actor(row.created_by))
        self.assertFalse(IncomingInspection.objects.filter(arrival=row).exists())
        inspection_client = APIClient()
        inspection_client.force_authenticate(self.admin)
        queue = inspection_client.get(reverse("incoming-arrivals-list"), {"status": "UNSAMPLED", "search": "PO-DEMO-001"})
        self.assertEqual(queue.status_code, 200)
        self.assertEqual([item["id"] for item in queue.data["data"]["records"]], [row.pk])

    def test_retries_same_normalized_request_after_master_data_changes(self):
        original = self.client.post(self.url, request_data(), format="json")
        self.assertEqual(original.status_code, 201, original.data)
        Material.objects.update(code="NEW-MAT-CODE", status="DISABLED")
        Supplier.objects.update(is_active=False, name="供应商改名")
        retry = self.client.post(self.url, request_data(
            external_id=" arr-demo-001 ", po_number=" PO-DEMO-001 ", received_at="2026-12-10T00:15:42.000000Z",
            lot_no=" ", project_name="", expected_date=None,
        ), format="json")
        self.assertEqual(retry.status_code, 200, retry.data)
        self.assertEqual(retry.data["data"]["id"], original.data["data"]["id"])
        self.assertIs(retry.data["data"]["created"], False)
        self.assertEqual(PurchaseArrival.objects.count(), 1)
        self.assertEqual(InboundLog.objects.filter(result_code=0).count(), 1)
        self.assertEqual(PurchaseArrival.objects.get().supplier_name, "隔离供应商")

    def test_conflicts_leave_original_intact_and_log_only_whitelisted_metadata(self):
        original = self.client.post(self.url, request_data(lot_no="business-private"), format="json")
        self.assertEqual(original.status_code, 201)
        for change in ({"received_qty": 121}, {"project_name": "改动"}, {"material_code": "not-found"}):
            result = self.client.post(self.url, request_data(lot_no="business-private", **change), format="json")
            self.assertEqual(result.status_code, 409)
            self.assertEqual(result.data["code"], "external_id_conflict")
        row = PurchaseArrival.objects.get()
        self.assertEqual(row.received_qty, 120)
        receipts = InboundLog.objects.filter(inspection_type=INSPECTION_TYPE)
        receipt = receipts.get(result_code=0)
        self.assertEqual(receipt.raw_payload.keys(), {"source_system", "arrival_id", "fingerprint"})
        self.assertEqual(receipt.raw_payload["arrival_id"], row.pk)
        self.assertRegex(receipt.source_no, r"^[a-f0-9]{64}$")
        self.assertEqual(receipts.filter(result_code=409, source_no=receipt.source_no).count(), 3)
        for failure in receipts.filter(result_code=409):
            self.assertEqual(set(failure.raw_payload), {"source_system", "error_code", "error_detail"})
            self.assertEqual(failure.raw_payload["error_code"], "external_id_conflict")
            self.assertEqual(failure.raw_payload["error_detail"], "此外部到货标识已使用，不能提交不同内容。")
        for log in receipts:
            self.assertNotIn(self.mes_token, str(log.__dict__))
            self.assertNotIn(TEST_PASSWORD, str(log.__dict__))
            self.assertNotIn("business-private", str(log.__dict__))
            self.assertNotIn("arr-demo-001", str(log.__dict__))

    def test_mapping_exact_enabled_and_failed_external_id_is_reusable(self):
        Supplier.objects.update(is_active=False)
        result = self.client.post(self.url, request_data(material_code="51", supplier_code="sup-demo"), format="json")
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.data["code"], "master_data_unavailable")
        self.assertEqual(result.data["fields"].keys(), {"material_code", "supplier_code"})
        result = self.client.post(self.url, request_data(), format="json")
        self.assertEqual(result.status_code, 400)
        self.assertEqual(result.data["fields"].keys(), {"supplier_code"})
        Material.objects.update(status="DRAFT")
        Supplier.objects.update(is_active=True)
        result = self.client.post(self.url, request_data(), format="json")
        self.assertEqual(result.data["fields"].keys(), {"material_code"})
        self.assertFalse(PurchaseArrival.objects.exists())
        self.assertEqual(Material.objects.count(), 1)
        self.assertEqual(Supplier.objects.count(), 1)
        Material.objects.update(status="ENABLED")
        result = self.client.post(self.url, request_data(), format="json")
        self.assertEqual(result.status_code, 201, result.data)

    def test_strict_json_fields(self):
        for field, value in (
            ("material_code", 51), ("supplier_code", None), ("received_qty", "120"), ("received_qty", True),
            ("received_qty", 120.0), ("received_qty", 0), ("received_qty", 2147483648),
            ("received_at", "2026-12-10T08:15:42"), ("received_at", "2026-12-10T08:15:42+08:60"),
            ("received_at", "0001-01-01T00:00:00+08:00"), ("expected_date", "2026-02-29"),
            ("external_id", "x" * 129), ("external_id", "arr\u0000bad"), ("lot_no", None),
        ):
            with self.subTest(field=field, value=value):
                result = self.client.post(self.url, request_data(**{field: value}), format="json")
                self.assertEqual(result.status_code, 400)
                self.assertEqual(result.data["code"], "invalid_payload")
                self.assertIn(field, result.data["fields"])
        result = self.client.post(self.url, request_data(created_by=1234, unexpected="do not log"), format="json")
        self.assertEqual(result.data["code"], "invalid_payload")
        self.assertNotIn("unexpected", str(result.data))
        result = self.client.post(self.url, '{"external_id":"no raw"', content_type="application/json")
        self.assertEqual(result.data["code"], "invalid_json")
        self.assertFalse(PurchaseArrival.objects.exists())
        self.assertFalse(InboundLog.objects.filter(result_code=0).exists())

    def test_scope_excludes_user_jwt_and_rejects_non_json_and_read(self):
        normal_jwt = str(RefreshToken.for_user(self.admin).access_token)
        anonymous_client = APIClient()
        for header in ("", "Bearer invalid", f"Bearer {normal_jwt}"):
            result = anonymous_client.post(self.url, request_data(), format="json", HTTP_AUTHORIZATION=header)
            self.assertEqual(result.status_code, 401)
            self.assertEqual(result.data["code"], "invalid_service_credential")
            self.assertIn("Bearer", result["WWW-Authenticate"])
        self.assertFalse(InboundLog.objects.exists())
        result = self.client.get(reverse("incoming-arrivals-list"))
        self.assertEqual(result.status_code, 401)
        result = self.client.get(self.url)
        self.assertEqual(result.status_code, 405)
        result = self.client.post(self.url, request_data())
        self.assertEqual(result.status_code, 415)
        self.assertFalse(PurchaseArrival.objects.exists())

    def test_unsafe_actor_fails_closed(self):
        get_user_model().objects.filter(username=ACTOR_USERNAME).update(is_active=True)
        result = self.client.post(self.url, request_data(), format="json")
        self.assertEqual(result.status_code, 503)
        self.assertFalse(PurchaseArrival.objects.exists())
        self.assertFalse(InboundLog.objects.exists())
        with self.assertRaises(CommandError):
            call_command("create_inbound_service_actor", stdout=StringIO())
        self.assertTrue(get_user_model().objects.get(username=ACTOR_USERNAME).is_active)

    def test_service_actor_command_does_not_recreate_existing_user(self):
        original = get_user_model().objects.get(username=ACTOR_USERNAME)
        call_command("create_inbound_service_actor", stdout=StringIO())
        self.assertEqual(get_user_model().objects.get(username=ACTOR_USERNAME).pk, original.pk)

    def test_receipt_failure_rolls_back_arrival(self):
        with (
            patch.object(inbound_service.InboundLog.objects, "create", side_effect=DatabaseError("business-private")),
            self.assertLogs("apps.integration.inbound_views", level="ERROR") as logs,
        ):
            result = self.client.post(self.url, request_data(), format="json")
        self.assertNotIn("business-private", str(logs.output))
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.data["code"], "storage_unavailable")
        self.assertNotIn("business-private", str(result.data))
        self.assertFalse(PurchaseArrival.objects.exists())
        self.assertFalse(InboundLog.objects.exists())


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
class InboundCredentialTests(APITestCase):
    def setUp(self):
        self.admin = admin_client()
        self.config_url = reverse('inbound-auth-config')
        self.receiver_url = reverse('mes-purchase-arrival-config')
        self.token_url = reverse('inbound-token')

    def push(self, token):
        return self.client.post(reverse('mes-purchase-arrival'), request_data(), format='json',
                                HTTP_AUTHORIZATION=f'Bearer {token}')

    @override_settings(QMS_MES_PURCHASE_ARRIVAL_TOKEN=OLD_STATIC_TOKEN)
    def test_default_off_no_static_fallback_and_config_is_superuser_only(self):
        regular = get_user_model().objects.create(username='ordinary', is_staff=True)
        staff = admin_client(regular)
        for url in (self.config_url, self.receiver_url):
            self.assertEqual(self.client.get(url).status_code, 401)
            self.assertEqual(staff.get(url).status_code, 403)
        self.assertEqual(set_config(staff, password=TEST_PASSWORD).status_code, 403)
        self.assertEqual(set_receiver(staff, True).status_code, 403)
        self.assertEqual(self.admin.get(self.config_url).data, {'enabled': False, 'account': '', 'has_password': False})
        self.assertEqual(self.admin.get(self.receiver_url).data, {'enabled': False})
        self.assertFalse(PurchaseArrivalConfig.objects.exists())
        self.assertFalse(StandardInboundAuthConfig.objects.exists())
        self.assertEqual(exchange().status_code, 503)
        self.assertEqual(self.push(OLD_STATIC_TOKEN).status_code, 503)
        setup_service(self.admin)
        self.assertEqual(self.push(OLD_STATIC_TOKEN).status_code, 401)

    def test_shared_config_hashes_password_and_does_not_provision_actor(self):
        self.assertEqual(set_config(self.admin).status_code, 400)
        result = set_config(self.admin, password=TEST_PASSWORD)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data, {'account': TEST_ACCOUNT, 'enabled': True, 'has_password': True})
        self.assertEqual(result['Cache-Control'], 'no-store')
        row = StandardInboundAuthConfig.objects.get()
        self.assertFalse(get_user_model().objects.filter(username=ACTOR_USERNAME).exists())
        self.assertFalse(PurchaseArrivalConfig.objects.exists())
        self.assertNotEqual(row.password_hash, TEST_PASSWORD)
        self.assertTrue(check_password(TEST_PASSWORD, row.password_hash))
        for body in (result.content, self.admin.get(self.config_url).content):
            self.assertNotIn(TEST_PASSWORD.encode(), body)
            self.assertNotIn(row.password_hash.encode(), body)
        unchanged = set_config(self.admin)
        self.assertEqual(unchanged.status_code, 200)
        row.refresh_from_db()
        self.assertTrue(check_password(TEST_PASSWORD, row.password_hash))
        self.assertEqual(exchange().status_code, 200)

    def test_blocks_system_username_and_system_credentials(self):
        users = get_user_model().objects
        system = users.create_user(username='System-Fixture', password='fixture-system-password', is_active=False)
        for account in (system.username, system.username.lower(), ACTOR_USERNAME, 'inbound-test-admin'):
            result = set_config(self.admin, account=account, password=TEST_PASSWORD)
            self.assertEqual(result.status_code, 400)
            self.assertIn('account', result.data['fields'])
        token = setup_service(self.admin)
        self.assertEqual(exchange(account=system.username, password='fixture-system-password').status_code, 401)
        users.create(username=TEST_ACCOUNT.upper())
        self.assertEqual(exchange().status_code, 503)
        self.assertEqual(self.push(token).status_code, 503)

    def test_tokens_expire_and_validate_dedicated_salt_and_audience(self):
        setup_service(self.admin)
        row = StandardInboundAuthConfig.objects.get()
        claims = {'aud': TOKEN_AUDIENCE, 'generation': row.generation.hex}
        wrong_audience = signing.dumps({**claims, 'aud': 'some-other-service'}, salt=TOKEN_SALT)
        wrong_salt = signing.dumps(claims, salt='unrelated')
        legacy = signing.dumps({'aud': 'qms:integration:mes:purchase-arrival', 'generation': row.generation.hex},
                               salt='qms.integration.mes.purchase-arrival.v1')
        for invalid in (wrong_salt, wrong_audience, legacy):
            self.assertEqual(self.push(invalid).status_code, 401)
        with patch('django.core.signing.time.time', return_value=0):
            issued = exchange().data['access_token']
        self.assertEqual(TOKEN_TTL, 7_776_000)
        with patch('django.core.signing.time.time', return_value=TOKEN_TTL - 1):
            self.assertEqual(self.push(issued).status_code, 400)  # Valid token, no master data in this fixture.
        with patch('django.core.signing.time.time', return_value=TOKEN_TTL + 1):
            self.assertEqual(self.push(issued).status_code, 401)
        token = exchange()
        self.assertEqual(set(token.data), {'access_token', 'expires_in', 'token_type'})
        self.assertEqual(token.data['token_type'], 'Bearer')
        self.assertEqual(token.data['expires_in'], TOKEN_TTL)
        self.assertEqual(token['Cache-Control'], 'no-store')

    def test_global_and_receiver_switches_are_independent(self):
        fixtures()
        self.assertEqual(set_receiver(self.admin, True).data, {'enabled': True})
        self.assertEqual(exchange().status_code, 503)
        self.assertEqual(set_receiver(self.admin, False).data, {'enabled': False})
        self.assertEqual(set_config(self.admin, password=TEST_PASSWORD).status_code, 200)
        alias_response = exchange(url_name='mes-token')
        self.assertEqual(alias_response.status_code, 200, alias_response.data)
        token = alias_response.data['access_token']
        self.assertEqual(self.push(token).status_code, 503)
        self.assertEqual(self.client.get(self.receiver_url, HTTP_AUTHORIZATION=f'Bearer {token}').status_code, 401)
        self.assertEqual(self.client.get(self.config_url, HTTP_AUTHORIZATION=f'Bearer {token}').status_code, 401)
        for payload in ({'enabled': True, 'account': TEST_ACCOUNT}, {'enabled': 'true'}):
            self.assertEqual(self.admin.put(self.receiver_url, payload, format='json').status_code, 400)
        self.assertEqual(set_receiver(self.admin, True).data, {'enabled': True})
        self.assertEqual(self.push(token).status_code, 201)
        self.assertEqual(set_receiver(self.admin, False).data, {'enabled': False})
        self.assertEqual(self.push(token).status_code, 503)
        self.assertEqual(exchange().status_code, 200)
        self.assertEqual(set_receiver(self.admin, True).data, {'enabled': True})
        self.assertEqual(self.push(token).status_code, 200)
        self.assertEqual(set_config(self.admin, enabled=False).status_code, 200)
        self.assertEqual(self.admin.get(self.receiver_url).data, {'enabled': True})
        self.assertEqual(self.push(token).status_code, 503)
        self.assertEqual(set_config(self.admin).status_code, 200)
        self.assertEqual(self.push(token).status_code, 401)

    def test_reusable_authenticator_has_no_business_actor_dependency(self):
        class AnotherStandardInboundView(APIView):
            authentication_classes = [StandardInboundAuthentication]
            permission_classes = [IsAuthenticated]

            def post(self, request):
                return Response({'principal': isinstance(request.user, StandardInboundPrincipal),
                                 'auth': request.auth})

        view = AnotherStandardInboundView.as_view()
        factory = APIRequestFactory()
        self.assertEqual(set_config(self.admin, password=TEST_PASSWORD).status_code, 200)
        response = view(factory.post('/another-inbound/', HTTP_AUTHORIZATION='Bearer invalid'))
        self.assertEqual(response.status_code, 401)
        self.assertIn('Bearer', response['WWW-Authenticate'])
        token = exchange().data['access_token']
        self.assertFalse(PurchaseArrivalConfig.objects.exists())
        self.assertFalse(get_user_model().objects.filter(username=ACTOR_USERNAME).exists())
        response = view(factory.post('/another-inbound/', HTTP_AUTHORIZATION=f'Bearer {token}'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {'principal': True, 'auth': None})

    def test_disable_password_and_account_change_revoke_before_and_after_reenable(self):
        first = setup_service(self.admin)
        self.assertEqual(set_config(self.admin, enabled=False).status_code, 200)
        self.assertEqual(self.push(first).status_code, 503)
        self.assertEqual(exchange().status_code, 503)
        self.assertEqual(set_config(self.admin).status_code, 200)
        self.assertEqual(self.push(first).status_code, 401)
        second = exchange().data['access_token']
        self.assertEqual(set_config(self.admin, password='fixture-rotated-password').status_code, 200)
        self.assertEqual(self.push(second).status_code, 401)
        self.assertEqual(exchange().status_code, 401)
        third = exchange(password='fixture-rotated-password').data['access_token']
        renamed = 'mes-renamed-fixture'
        self.assertEqual(set_config(self.admin, account=renamed).status_code, 400)
        self.assertEqual(set_config(self.admin, account=renamed, password='fixture-rotated-password').status_code, 200)
        self.assertEqual(self.push(third).status_code, 401)
        self.assertEqual(exchange(account=renamed, password='fixture-rotated-password').status_code, 200)
        self.assertEqual(set_config(self.admin, enabled=False, account='').data,
                         {'enabled': False, 'account': '', 'has_password': False})

    def test_database_throttle_counts_malformed_and_wrong_credentials_across_clients(self):
        self.assertEqual(set_config(self.admin, password=TEST_PASSWORD).status_code, 200)
        parse_error = self.client.post(self.token_url, '{"password":"fixture-unclosed', content_type='application/json')
        self.assertEqual(parse_error.status_code, 400)
        self.assertNotIn(b'fixture-unclosed', parse_error.content)
        malformed = exchange(password=[TEST_PASSWORD])
        self.assertEqual(malformed.status_code, 400)
        self.assertNotIn(TEST_PASSWORD.encode(), malformed.content)
        for index in range(EXCHANGE_LIMIT - 2):
            wrong = exchange(account=f'fixture-{index}', password='fixture-wrong-password')
            self.assertEqual(wrong.status_code, 401)
            self.assertNotIn(b'fixture-wrong-password', wrong.content)
        for url_name in ('inbound-token', 'mes-token'):
            blocked = exchange(url_name=url_name)
            self.assertEqual(blocked.status_code, 429)
            self.assertGreater(int(blocked['Retry-After']), 0)
        self.assertEqual(StandardInboundAuthConfig.objects.get().exchange_count, EXCHANGE_LIMIT)
        StandardInboundAuthConfig.objects.update(exchange_window=datetime(2020, 1, 1, tzinfo=UTC))
        self.assertEqual(exchange().status_code, 200)

    def test_database_errors_in_config_and_exchange_are_sanitized(self):
        for view_operation, request in (('update_config', lambda: set_config(self.admin, password=TEST_PASSWORD)),
                                        ('reserve_exchange_attempt', exchange)):
            with (
                patch(f'apps.integration.inbound_credential_views.{view_operation}', side_effect=DatabaseError(TEST_PASSWORD)),
                self.assertLogs('apps.integration.inbound_credential_views', level='ERROR') as logs,
            ):
                result = request()
            self.assertEqual(result.status_code, 503)
            self.assertNotIn(TEST_PASSWORD, str(logs.output))
            self.assertNotIn(TEST_PASSWORD.encode(), result.content)


@override_settings(PASSWORD_HASHERS=['django.contrib.auth.hashers.MD5PasswordHasher'])
@skipUnless(connection.vendor == "postgresql", "SQLite has different concurrent write locking; run against isolated PostgreSQL.")
class InboundConcurrencyTests(TransactionTestCase):
    def setUp(self):
        fixtures()
        self.mes_token = setup_service(admin_client())

    def overlap(self, first, second):
        before_insert = Barrier(2)
        original = PurchaseArrival.objects.get_or_create

        def synchronized(*args, **kwargs):
            before_insert.wait(timeout=10)
            return original(*args, **kwargs)

        def post(data):
            try:
                response = APIClient().post(reverse("mes-purchase-arrival"), data, format="json",
                                            HTTP_AUTHORIZATION=f"Bearer {self.mes_token}")
                return response.status_code, response.data
            finally:
                connections.close_all()

        with patch.object(PurchaseArrival.objects, "get_or_create", side_effect=synchronized):
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = [future.result(timeout=20) for future in (executor.submit(post, first), executor.submit(post, second))]
        return results

    def test_identical_concurrent_submissions_share_one_record(self):
        responses = self.overlap(request_data(), request_data())
        self.assertEqual({status for status, _ in responses}, {200, 201})
        self.assertEqual({data["data"]["id"] for _, data in responses}, {PurchaseArrival.objects.get().pk})
        self.assertEqual(InboundLog.objects.filter(result_code=0).count(), 1)

    def test_conflicting_concurrent_submissions_do_not_overwrite(self):
        responses = self.overlap(request_data(), request_data(received_qty=121))
        self.assertEqual({status for status, _ in responses}, {201, 409})
        self.assertEqual(next(data["code"] for status, data in responses if status == 409), "external_id_conflict")
        self.assertEqual(PurchaseArrival.objects.count(), 1)
        self.assertEqual(InboundLog.objects.filter(result_code=0).count(), 1)
