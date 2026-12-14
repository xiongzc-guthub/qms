from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from django.core.management import call_command
from django.db import IntegrityError, close_old_connections, connection, connections, transaction
from django.test import TestCase, TransactionTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.models import Menu, Role, User, UserRoleDisabled

from .models import ScrapAction, ScrapConfirmation, ScrapSimulationReceipt, ScrapStatus, ScrapTransitionAudit
from .services import ScrapTransitionError, transition_scrap
from .views import SCRAP_CONFIRMATION_MENU_CODE


def create_order(serial, card='SIM-TC-001'):
    return ScrapConfirmation.objects.create(
        scrap_no=f'SIM-TEST-{serial}', task_card_no=card, work_order_no='SIM-WO-001', product_code='SIM-MAT-001',
        product_name='演示光学样件', product_spec='演示规格', drawing_no='SIM-DRAW-001', process_name='切割',
        scrap_type='崩边', declared_quantity=Decimal('8.125'), unit='件', declared_reason='边缘缺损',
        applicant='虚构申请人', declared_at=timezone.now(),
    )


class ScrapConfirmationApiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create(username='scrap_tester', name='模拟质检员')
        cls.menu, _ = Menu.objects.get_or_create(code=SCRAP_CONFIRMATION_MENU_CODE, defaults={'name': '报废确认'})
        cls.role = Role.objects.create(code='scrap_confirmation_test', name='报废确认测试角色')
        cls.role.menus.add(cls.menu)
        cls.user.roles.add(cls.role)
        cls.order = create_order('001')

    def setUp(self):
        self.api = APIClient()
        self.api.force_authenticate(self.user)
        self.list_url = reverse('scrap-confirmation-list')

    def url(self, action='detail', order=None):
        return reverse(f'scrap-confirmation-{action}', args=[(order or self.order).pk])

    def confirm(self, *, prior='PENDING', quantity='7.125', reason='复核属实'):
        return self.api.post(self.url('confirm'), {
            'expected_status': prior, 'confirmed_quantity': quantity, 'reason': reason,
        }, format='json')

    def test_list_search_exact_scanner_and_pagination(self):
        other = create_order('002', card='SIM-TC-0010')
        create_order('003', card='SIM-TC-001')
        self.api.post(self.url('transfer', other), {'reason': '核对申报'}, format='json')
        response = self.api.get(self.list_url, {'status': 'PENDING', 'search': '演示光学', 'task_card': ' SIM-TC-001 ',
                                               'page': 2, 'pageSize': 1}).data['data']
        self.assertEqual((response['total'], response['current'], response['pageSize']), (2, 2, 1))
        self.assertEqual(response['records'][0]['id'], self.order.pk)
        self.assertIsNone(response['records'][0]['simulation_receipt'])
        self.assertEqual(self.api.get(self.list_url, {'task_card': 'sim-tc-001'}).data['data']['total'], 0)
        self.assertEqual(self.api.get(self.list_url, {'task_card': 'SIM-TC'}).data['data']['total'], 0)
        self.assertEqual(self.api.get(self.list_url, {'status': 'REVIEW', 'search': 'sim-tc-001'}).data['data']['total'], 1)
        self.assertEqual(self.api.get(self.list_url, {'status': 'UNKNOWN'}).status_code, 400)
        self.assertEqual(self.api.get(self.list_url, {'task_card': ' '}).status_code, 400)

    def test_gate_requires_active_exact_menu_and_limits_mutations(self):
        self.api.force_authenticate(user=None)
        self.assertEqual(self.api.get(self.list_url).status_code, 401)
        denied = User.objects.create(username='no_scrap_access')
        unrelated = Role.objects.create(code='wrong_scrap_role', name='只有同组权限')
        unrelated.menus.add(Menu.objects.get_or_create(code='qc_scrap', defaults={'name': '报废管理'})[0])
        denied.roles.add(unrelated)
        self.api.force_authenticate(denied)
        self.assertEqual(self.api.get(self.list_url).status_code, 403)
        self.assertEqual(self.api.get(self.url()).status_code, 403)
        self.assertEqual(self.confirm().status_code, 403)
        self.api.force_authenticate(self.user)
        UserRoleDisabled.objects.create(user=self.user, role=self.role)
        self.assertEqual(self.api.get(self.list_url).status_code, 403)
        UserRoleDisabled.objects.filter(user=self.user).delete()
        self.menu.menu_type = 'BUTTON'
        self.menu.save(update_fields=['menu_type'])
        self.assertEqual(self.api.get(self.list_url).status_code, 403)
        self.menu.menu_type = 'MENU'
        self.menu.save(update_fields=['menu_type'])
        self.assertEqual(self.api.get(self.list_url).status_code, 200)
        self.assertEqual(self.api.post(self.list_url, {}, format='json').status_code, 405)
        self.assertEqual(self.api.patch(self.url(), {'status': 'COMPLETED'}, format='json').status_code, 405)
        self.assertEqual(self.api.delete(self.url()).status_code, 405)
        self.user.must_change_password = True
        self.assertEqual(self.api.get(self.list_url).status_code, 403)

    def test_initial_confirm_validations_and_single_local_receipt(self):
        for value in ('0', '-1', '8.126', '7.1234', '123456789012', 'NaN'):
            with self.subTest(value=value):
                self.assertEqual(self.confirm(quantity=value).status_code, 400)
        self.assertEqual(self.confirm(reason='  ').status_code, 400)
        self.assertEqual(self.confirm(reason='a' * 501).status_code, 400)
        self.assertEqual(self.api.post(self.url('confirm'), {'reason': '旧提交', 'confirmed_quantity': '1'}, format='json').status_code, 400)
        self.assertEqual(self.api.post(self.url('reject'), {'reason': '禁止直接驳回'}, format='json').status_code, 409)
        self.assertEqual(ScrapTransitionAudit.objects.count(), 0)
        self.assertEqual(ScrapSimulationReceipt.objects.count(), 0)
        result = self.confirm(quantity='8.125', reason='  上限等于申报数量  ')
        self.assertEqual(result.status_code, 200, result.data)
        data = result.data['data']
        self.assertEqual((data['status'], data['decision'], data['confirmed_quantity'], data['decision_reason']),
                         ('COMPLETED', 'CONFIRMED', '8.125', '上限等于申报数量'))
        event = ScrapSimulationReceipt.objects.get(confirmation=self.order)
        self.assertEqual(data['simulation_receipt']['receipt_no'], event.receipt_no)
        self.assertEqual((event.mode, event.state), ('SIMULATION', 'MOCK_RECORDED'))
        self.assertEqual(event.payload['event_id'], event.receipt_no)
        self.assertEqual(event.payload['confirmed_quantity'], '8.125')
        self.assertEqual(data['audit_history'][0]['operator'], '模拟质检员')
        self.assertEqual(data['audit_history'][0]['from_status'], 'PENDING')
        self.assertEqual(self.confirm().status_code, 409)
        self.assertEqual(self.api.post(self.url('transfer'), {'reason': '重复'}, format='json').status_code, 409)
        self.assertEqual(ScrapSimulationReceipt.objects.count(), 1)
        self.assertEqual(ScrapTransitionAudit.objects.count(), 1)

    def test_reject_or_confirm_after_review_and_stale_submit(self):
        no_reason = self.api.post(self.url('transfer'), {'reason': ''}, format='json')
        self.assertEqual(no_reason.status_code, 400)
        transfer = self.api.post(self.url('transfer'), {'reason': '需核对'}, format='json')
        self.assertEqual(transfer.status_code, 200)
        self.assertEqual(transfer.data['data']['status'], 'REVIEW')
        self.assertIsNone(transfer.data['data']['simulation_receipt'])
        self.assertEqual(self.confirm().status_code, 409)
        self.assertEqual(self.api.post(self.url('transfer'), {'reason': '再次转复判'}, format='json').status_code, 409)
        self.assertEqual(self.api.post(self.url('reject'), {}, format='json').status_code, 400)
        rejected = self.api.post(self.url('reject'), {'reason': '无损伤'}, format='json').data['data']
        self.assertEqual((rejected['status'], rejected['decision'], rejected['confirmed_quantity']),
                         ('COMPLETED', 'REJECTED', None))
        self.assertEqual([row['action'] for row in rejected['audit_history']], ['TRANSFER', 'REJECT'])
        self.assertEqual(rejected['audit_history'][0]['reason'], '需核对')
        self.assertIsNone(ScrapSimulationReceipt.objects.get(confirmation=self.order).payload['confirmed_quantity'])
        self.assertEqual(self.api.post(self.url('reject'), {'reason': '再次驳回'}, format='json').status_code, 409)
        self.order = create_order('004')
        self.api.post(self.url('transfer'), {'reason': '需核对'}, format='json')
        approved = self.confirm(prior='REVIEW').data['data']
        self.assertEqual([row['action'] for row in approved['audit_history']], ['TRANSFER', 'CONFIRM'])
        self.assertEqual(approved['decision'], 'CONFIRMED')
        self.assertEqual(len(set(ScrapSimulationReceipt.objects.values_list('receipt_no', flat=True))), 2)
        self.assertEqual(self.api.get(self.url()).data['data'], approved)

    def test_failure_of_local_receipt_rolls_back_decision_and_audit(self):
        with patch('apps.qc_scrap.services._record_simulation', side_effect=IntegrityError('simulated insert failure')):
            with self.assertRaises(IntegrityError):
                transition_scrap(pk=self.order.pk, action=ScrapAction.CONFIRM, expected_status=ScrapStatus.PENDING,
                                 reason='初判', actor=self.user, confirmed_quantity=Decimal('2.000'))
        self.order.refresh_from_db()
        self.assertEqual(self.order.status, ScrapStatus.PENDING)
        self.assertFalse(ScrapTransitionAudit.objects.exists())
        self.assertFalse(ScrapSimulationReceipt.objects.exists())

    def test_database_rejects_incomplete_confirmed_state(self):
        with self.assertRaises(IntegrityError), transaction.atomic():
            ScrapConfirmation.objects.filter(pk=self.order.pk).update(
                status='COMPLETED', decision='CONFIRMED', decision_reason='恶意绕过服务', completed_at=timezone.now(),
            )

    def test_postgresql_table_and_column_comments_are_populated(self):
        if connection.vendor != 'postgresql':
            self.skipTest('数据库注释须在 PostgreSQL 验证')
        for model in (ScrapConfirmation, ScrapTransitionAudit, ScrapSimulationReceipt):
            with self.subTest(table=model._meta.db_table), connection.cursor() as cursor:
                cursor.execute(
                    "SELECT obj_description(%s::regclass), "
                    "COUNT(*) FILTER (WHERE NULLIF(col_description(attrelid, attnum), '') IS NULL) "
                    "FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped",
                    [model._meta.db_table, model._meta.db_table],
                )
                table_comment, missing = cursor.fetchone()
                self.assertEqual(table_comment, model._meta.db_table_comment)
                self.assertEqual(missing, 0)

    def test_seed_requires_explicit_opt_in_and_is_idempotent(self):
        from django.core.management.base import CommandError

        with self.assertRaises(CommandError):
            call_command('seed_scrap_demo', confirm_synthetic=True, stdout=StringIO())
        with override_settings(DEBUG=True):
            with self.assertRaises(CommandError):
                call_command('seed_scrap_demo', stdout=StringIO())
            call_command('seed_scrap_demo', confirm_synthetic=True, stdout=StringIO())
            call_command('seed_scrap_demo', confirm_synthetic=True, stdout=StringIO())
        self.assertEqual(ScrapConfirmation.objects.filter(scrap_no__startswith='SIM-BAOFEI-').count(), 5)
        self.assertEqual(ScrapSimulationReceipt.objects.count(), 2)
        self.assertEqual(ScrapTransitionAudit.objects.count(), 4)


class ScrapConcurrencyTests(TransactionTestCase):
    @skipUnlessDBFeature('has_select_for_update')
    def test_simultaneous_confirms_save_only_one_final_attempt(self):
        order = create_order('parallel')
        actor = User.objects.create(username='parallel_scrap')
        ready = Barrier(2, timeout=10)

        def confirm():
            close_old_connections()
            try:
                worker_actor = User.objects.get(pk=actor.pk)
                ready.wait()
                transition_scrap(pk=order.pk, action=ScrapAction.CONFIRM, expected_status=ScrapStatus.PENDING,
                                 reason='并发确认', actor=worker_actor, confirmed_quantity=Decimal('1.000'))
                return 'ok'
            except ScrapTransitionError as exc:
                return exc.code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = pool.submit(confirm), pool.submit(confirm)
            self.assertCountEqual([first.result(timeout=15), second.result(timeout=15)], ['ok', 'STATE_CONFLICT'])
        self.assertEqual(ScrapTransitionAudit.objects.count(), 1)
        self.assertEqual(ScrapSimulationReceipt.objects.count(), 1)
