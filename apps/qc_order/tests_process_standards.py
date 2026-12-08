from decimal import Decimal

from django.test import TestCase

from apps.masterdata.models import Material
from apps.qc_config.models import CheckMethod, InspectionCategory, ProcessStep
from apps.qc_pqc.models import PqcInspectionContent

from .process_standards import ProcessStandardScope, get_process_standard_preview


class ProcessStandardPreviewTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.product = Material.objects.create(code='P-PQC-PREVIEW', name='预览产品', material_type='RAW', status='ENABLED')
        cls.step = ProcessStep.objects.create(code='OP-PREVIEW', name='验收工序')
        cls.category = InspectionCategory.objects.create(code='ICT-QCO-PREVIEW', name='验收类别')
        cls.method = CheckMethod.objects.create(code='CM-QCO-PREVIEW', name='验收测量')
        cls.common = cls.create_content(material=None, item_name='通用项目')
        cls.product_item = cls.create_content(material=cls.product, item_name='产品项目')

    @classmethod
    def create_content(cls, **values):
        return PqcInspectionContent.objects.create(**(dict(
            code=f'PQC-QCO-PREVIEW-{PqcInspectionContent.objects.count() + 1}',
            process_step=cls.step, inspection_category=cls.category, check_method=cls.method,
            value_type='NUMERIC', standard='按图纸', lower_limit=Decimal('1.25'), unit='mm',
        ) | values))

    def preview(self, material_id):
        return get_process_standard_preview(
            ProcessStandardScope(material_id, self.step.pk, self.category.pk), inspection_type='PROCESS',
        )

    def test_product_and_common_are_separate(self):
        self.assertEqual([self.common.pk], [r['id'] for r in self.preview(None)['items']])
        self.assertEqual([self.product_item.pk], [r['id'] for r in self.preview(self.product.pk)['items']])
        with self.assertRaisesRegex(ValueError, '没有已启用'):
            self.preview(self.product.pk + 1000)

    def test_returns_precise_values_and_deterministic_order(self):
        first = self.preview(None)
        self.assertEqual(first, self.preview(None))
        item = first['items'][0]
        self.assertEqual(item['lower_limit'], '1.250000')
        self.assertIsNone(item['upper_limit'])
        self.assertEqual(item['check_method_name'], '验收测量')
        second = self.create_content(item_name='末项', sort_order=9)
        self.assertEqual([self.common.pk, second.pk], [r['id'] for r in self.preview(None)['items']])

    def test_fingerprint_changes_with_standard_and_active_set(self):
        before = self.preview(None)['fingerprint']
        PqcInspectionContent.objects.filter(pk=self.common.pk).update(standard='更换标准')
        self.assertNotEqual(before, self.preview(None)['fingerprint'])
        CheckMethod.objects.filter(pk=self.method.pk).update(is_active=False)
        with self.assertRaisesRegex(ValueError, '没有已启用'):
            self.preview(None)

    def test_disabled_product_not_offered_even_with_common_content(self):
        Material.objects.filter(pk=self.product.pk).update(status='DISABLED')
        with self.assertRaisesRegex(ValueError, '没有已启用'):
            self.preview(self.product.pk)
        self.assertEqual(len(self.preview(None)['items']), 1)

    def test_rejects_non_local_identifier_shape(self):
        for step in (False, '1', 0):
            with self.subTest(step=step), self.assertRaisesRegex(ValueError, '有效的 QMS'):
                get_process_standard_preview(
                    ProcessStandardScope(None, step, self.category.pk), inspection_type='PROCESS',
                )
