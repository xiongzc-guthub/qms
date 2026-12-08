"""过程检执行服务的隔离测试，不接触 MES 或运行库。"""

from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase

from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory, ProcessStep
from apps.qc_pqc.models import PqcInspectionContent

from .execution_models import (
    MAX_SAMPLE_QUANTITY, ProcessExecutionOrder, ProcessExecutionResult, ProcessExecutionResultAudit,
)
from .execution_services import (
    ProcessExecutionError, complete_process_execution, create_process_execution,
    preview_process_execution, record_process_sample,
)
from .models import ProcessSamplingItem
from .process_standards import ProcessStandardScope, get_process_standard_preview


class ProcessExecutionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.actor = get_user_model().objects.create_user(username='process-execution-inspector')
        cls.reviewer = get_user_model().objects.create_user(username='process-execution-reviewer')
        cls.material = Material.objects.create(code='TEST-PRODUCT', name='检验产品', material_type='RAW', status='ENABLED')
        cls.step = ProcessStep.objects.create(code='QMS-STEP', name='人工选择的本地工序')
        cls.category = InspectionCategory.objects.create(code='ICT-QCO-EXEC', name='执行测试类别')
        cls.method = CheckMethod.objects.create(code='CM-QCO-EXEC', name='同一检查方法')
        cls.source = ProcessSamplingItem.objects.create(
            inspection_type='PROCESS', source_row_id='mes-row-1', task_card_id='mes-card-1',
            work_order_id='mes-work-1', process_id='mes-process-1', process_code='MES-DIFFERENT-STEP',
            product_code=cls.material.code,
        )
        cls.scope = ProcessStandardScope(None, cls.step.pk, cls.category.pk)
        cls.numeric = cls._content('长度', 'NUMERIC', lower_limit=Decimal('1'), upper_limit=Decimal('2'))
        cls.select = cls._content('色泽', 'SELECT')
        cls.text = cls._content('外观', 'TEXT')
        cls.dedicated = cls._content('产品专用', 'TEXT', material=cls.material)

    @classmethod
    def _content(cls, name, value_type, **extra):
        return PqcInspectionContent.objects.create(
            code=f'PQC-QCO-EXEC-{PqcInspectionContent.objects.count() + 1}',
            process_step=cls.step, inspection_category=cls.category, check_method=cls.method,
            item_name=name, value_type=value_type, standard='图纸 v1', **extra,
        )

    def _preview(self, scope=None):
        return preview_process_execution(inspection_type='PROCESS', source_id=self.source.pk, scope=scope or self.scope)

    def _create(self, **extra):
        data = dict(inspection_type='PROCESS', source_id=self.source.pk, scope=self.scope, fingerprint='0' * 64,
                    submitted_quantity=Decimal('2.75'), unit='件', sample_quantity=2, actor=self.actor)
        if 'fingerprint' not in extra:
            data['fingerprint'] = self._preview(extra.get('scope'))['fingerprint']
        return create_process_execution(**(data | extra))

    def _points(self, *, numeric='3.50', select='非预设选项', text='表面清洁', judgement='OK'):
        return [dict(item_id=point.pk, value=value, judgement=decision) for point, value, decision in (
            (self.numeric, numeric, 'OK'), (self.select, select, 'OK'), (self.text, text, judgement),
        )]

    def _record(self, order, *, number=1, points=None, actor=None, revision=0, reason=''):
        return record_process_sample(inspection_type='PROCESS', order_id=order.pk, sample_number=number, actor=actor or self.actor,
                                     revision=revision, reason=reason, results=self._points() if points is None else points)

    def _expect_code(self, code, call, **kwargs):
        with self.assertRaises(ProcessExecutionError) as ctx:
            call(**kwargs)
        self.assertEqual(ctx.exception.code, code)

    def test_creates_all_sample_points_from_explicit_scope_and_retains_snapshot(self):
        preview = self._preview()
        self.assertEqual(preview, get_process_standard_preview(self.scope, inspection_type='PROCESS'))
        self.assertEqual({point['id'] for point in preview['items']}, {self.numeric.pk, self.select.pk, self.text.pk})
        order = self._create(unit=' 件 ')
        self.assertEqual(order.standard_snapshot, preview)
        self.assertEqual(order.submitted_quantity, Decimal('2.75'))
        self.assertEqual(order.unit, '件')
        self.assertEqual(order.status, ProcessExecutionOrder.Status.OPEN)
        self.assertEqual([sample.number for sample in order.samples.all()], [1, 2])
        for sample in order.samples.all():
            self.assertEqual(sample.revision, 0)
            self.assertEqual(list(sample.results.values_list('item_id', 'judgement')),
                             [(self.numeric.pk, ''), (self.select.pk, ''), (self.text.pk, '')])
        # 标准变动、停用或删除不影响冻结的项目、记录和后续完结。
        self.numeric.delete()
        PqcInspectionContent.objects.filter(pk=self.select.pk).update(standard='图纸 v2', value_type='NUMERIC')
        order.refresh_from_db()
        self.assertEqual(order.standard_snapshot, preview)
        self.assertEqual(self.source.execution_order.pk, order.pk)
        frozen = [dict(item_id=item['id'], value='2' if item['value_type'] == 'NUMERIC' else '观察原文', judgement='OK')
                  for item in preview['items']]
        self._record(order, points=frozen)
        self._record(order, number=2, points=frozen)
        self.assertEqual(complete_process_execution(inspection_type='PROCESS', order_id=order.pk, actor=self.reviewer).judgement, 'OK')

    def test_dedicated_scope_must_match_product_and_does_not_fall_back(self):
        scope = ProcessStandardScope(self.material.pk, self.step.pk, self.category.pk)
        self.assertEqual([point['id'] for point in self._preview(scope)['items']], [self.dedicated.pk])
        other = Material.objects.create(code='OTHER-PRODUCT', name='另一产品', material_type='RAW', status='ENABLED')
        self._content('另一产品专用', 'TEXT', material=other)
        mismatched = ProcessStandardScope(other.pk, self.step.pk, self.category.pk)
        self._expect_code('material_mismatch', self._preview, scope=mismatched)
        self.dedicated.delete()
        self._expect_code('standard_unavailable', self._preview, scope=scope)
        self.assertTrue(self._preview()['items'])

    def test_invalid_or_stale_fingerprint_never_creates_order(self):
        fingerprint = self._preview()['fingerprint']
        self._expect_code('invalid_fingerprint', self._create, fingerprint='无效')
        PqcInspectionContent.objects.filter(pk=self.numeric.pk).update(standard='新标准')
        self._expect_code('stale_fingerprint', self._create, fingerprint=fingerprint)
        PqcInspectionContent.objects.filter(material__isnull=True).update(is_active=False)
        self._expect_code('stale_fingerprint', self._create, fingerprint=fingerprint)
        self.assertFalse(ProcessExecutionOrder.objects.exists())

    def test_quantity_validation_and_total_point_cap(self):
        for quantity in ('NaN', Decimal('Infinity'), Decimal('0'), '1.0000001', '1000000000000', True, 2.5):
            with self.subTest(submitted=quantity):
                self._expect_code('invalid_submitted_quantity', self._create, submitted_quantity=quantity)
        for count in (False, 1.0, Decimal('1'), 0, 3, MAX_SAMPLE_QUANTITY + 1):
            with self.subTest(sample=count):
                self._expect_code('invalid_sample_quantity', self._create, sample_quantity=count)
        self._expect_code('invalid_unit', self._create, unit=' ')
        with patch('apps.qc_order.execution_services.MAX_RESULT_POINTS', 5):
            self._expect_code('too_many_result_points', self._create)
        self.assertFalse(ProcessExecutionOrder.objects.exists())

    def test_source_cannot_be_taken_twice_even_at_database_level(self):
        fingerprint = self._preview()['fingerprint']
        first = self._create(fingerprint=fingerprint)
        self._expect_code('source_already_taken', self._create, fingerprint=fingerprint)
        with self.assertRaises(IntegrityError), transaction.atomic():
            ProcessExecutionOrder.objects.create(
                source=self.source, submitted_quantity=first.submitted_quantity, unit=first.unit,
                sample_quantity=first.sample_quantity, standard_snapshot=first.standard_snapshot, created_by=self.actor,
            )
        self.assertEqual(ProcessExecutionOrder.objects.count(), 1)

    def test_samples_and_orders_are_created_atomically_if_points_fail(self):
        with patch('apps.qc_order.execution_services.ProcessExecutionResult.objects.bulk_create',
                   side_effect=IntegrityError('测试建点失败')):
            with self.assertRaises(IntegrityError):
                self._create()
        self.assertFalse(ProcessExecutionOrder.objects.exists())
        self.assertFalse(ProcessExecutionResult.objects.exists())
        self.assertEqual(self._create().samples.count(), 2)

    def test_rejects_incomplete_duplicate_unknown_or_invalid_points_atomically(self):
        order = self._create()
        points = self._points()
        for code, values in (
            ('incomplete_sample', points[1:]), ('invalid_item', [*points[1:], points[1]]),
            ('invalid_item', [*points[1:], {'item_id': self.dedicated.pk, 'value': '不适用', 'judgement': 'OK'}]),
            ('invalid_judgement', [points[0] | {'judgement': 'PASS'}, *points[1:]]),
            ('invalid_value', self._points(text=' ')),
            *[('invalid_numeric', self._points(numeric=value)) for value in ('NaN', 'Infinity', '1,5', '1_2', '1e3')],
        ):
            with self.subTest(values=values):
                self._expect_code(code, self._record, order=order, points=values)
        self.assertFalse(ProcessExecutionResult.objects.filter(recorded_at__isnull=False).exists())
        self.assertFalse(ProcessExecutionResultAudit.objects.exists())

    def test_manual_judgements_aggregate_and_completed_order_is_read_only(self):
        order = self._create()
        self._expect_code('incomplete_order', complete_process_execution, inspection_type='PROCESS', order_id=order.pk, actor=self.actor)
        # 数值超过参考上限仍以检验员选择的 OK 为准，且 SELECT 记录自由文本。
        self.assertEqual(self._record(order).judgement, 'OK')
        self._expect_code('incomplete_order', complete_process_execution, inspection_type='PROCESS', order_id=order.pk, actor=self.actor)
        self.assertEqual(self._record(order, number=2, points=self._points(numeric='.5', judgement='NG')).judgement, 'NG')
        completed = complete_process_execution(inspection_type='PROCESS', order_id=order.pk, actor=self.reviewer)
        self.assertEqual((completed.status, completed.judgement), ('COMPLETED', 'NG'))
        self.assertEqual(completed.completed_by_id, self.reviewer.pk)
        self.assertIsNotNone(completed.completed_at)
        self._expect_code('order_completed', self._record, order=order, revision=1, reason='已完结不能改')
        self._expect_code('order_completed', complete_process_execution, inspection_type='PROCESS', order_id=order.pk, actor=self.actor)
        self.assertEqual(ProcessExecutionResultAudit.objects.count(), 6)
        self.source.refresh_from_db()
        self.assertEqual(self.source.process_code, 'MES-DIFFERENT-STEP')

    def test_edits_require_reason_keep_history_and_reject_old_revision(self):
        order = self._create()
        sample = self._record(order)
        self.assertEqual(sample.revision, 1)
        item = sample.results.get(item_id=self.text.pk)
        first = item.audits.get()
        self.assertEqual((first.before_value, first.before_judgement, first.before_recorded_by_id), ('', '', None))
        self.assertEqual((first.after_value, first.after_judgement, first.reason), ('表面清洁', 'OK', '首次录入'))
        self.assertEqual(first.changed_by_id, self.actor.pk)
        self.assertEqual(first.changed_at, item.recorded_at)

        updates = self._points(text='发现划痕', judgement='NG')
        self._expect_code('stale_sample_revision', self._record, order=order, points=updates, reason='复核发现')
        self._expect_code('reason_required', self._record, order=order, revision=1, points=updates, reason='  ')
        sample = self._record(order, revision=1, points=updates, actor=self.reviewer, reason=' 复核发现 ')
        self.assertEqual((sample.revision, sample.judgement), (2, 'NG'))
        item.refresh_from_db()
        correction = item.audits.last()
        self.assertEqual((correction.before_value, correction.before_judgement), ('表面清洁', 'OK'))
        self.assertEqual((correction.after_value, correction.after_judgement), ('发现划痕', 'NG'))
        self.assertEqual((correction.before_recorded_at, correction.before_recorded_by_id), (first.changed_at, self.actor.pk))
        self.assertEqual((correction.changed_at, correction.changed_by_id), (item.recorded_at, self.reviewer.pk))
        self.assertEqual(correction.reason, '复核发现')
        self.assertEqual(ProcessExecutionResultAudit.objects.count(), 4)
        self.assertEqual(self._record(order, revision=2, points=updates).revision, 2)
        self.assertEqual(ProcessExecutionResultAudit.objects.count(), 4)
