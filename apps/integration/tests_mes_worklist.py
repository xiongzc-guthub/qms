from dataclasses import asdict
from unittest import TestCase

from .mes_worklist import map_pending_worklist_item


class MesWorklistTests(TestCase):
    def setUp(self):
        self.row = dict(id=901, cardTaskId=100, woId=610, processId=62, qualityType=2, isQuality=0,
                        cardNumber='TASK-01', shopTaskNo='SHOP-01', productCode='P-01',
                        productName='  验收产品  ', productSpec='10 mm', processCode='OP-01',
                        processName='工序一', createdDate='2026-12-01 09:00:00')

    def map(self, **changes):
        return map_pending_worklist_item(self.row | changes, expected_type='PROCESS')

    def test_source_key_uses_row_id_not_card_or_configuration(self):
        first = self.map(qualityInspectionId=17)
        second = self.map(id=902, qualityInspectionId=17)
        self.assertEqual(first.source_key, self.map(cardTaskId=200, woId=711, processId=63,
                                                     processCode='OP-02', qualityInspectionId=18).source_key)
        self.assertEqual(first.task_card_id, second.task_card_id)
        self.assertEqual(first.source_key, ('PROCESS', '901'))
        self.assertNotEqual(first.source_key, second.source_key)

    def test_same_source_id_in_different_inspection_types_is_distinct(self):
        last = map_pending_worklist_item(self.row | {'qualityType': 9}, expected_type='LAST_PIECE')
        self.assertEqual(last.source_key, ('LAST_PIECE', '901'))
        self.assertNotEqual(self.map().source_key, last.source_key)

    def test_rejects_mismatch_and_non_pending_rows(self):
        for changes in ({'qualityType': 9}, {'qualityType': True}, {'qualityType': 2.0}, {'isQuality': 1},
                        {'isQuality': False}, {'isQuality': 0.0}, {'isQuality': None}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.map(**changes)

    def test_requires_real_external_identifiers(self):
        for key in ('id', 'cardTaskId', 'woId', 'processId'):
            for value in (None, True, 0, -1, '12', 12.0):
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    self.map(**{key: value})

    def test_output_is_whitelisted_and_has_no_assumed_quantity_or_batch(self):
        item = self.map(amount=2, productAmount=10, transmitAmount=7, cardSerialNumber='NOT-CONFIRMED',
                        operator='unnecessary', tenantId=2, secret='should-not-appear')
        self.assertEqual(item.product_name, '验收产品')
        self.assertEqual(item.process_code, 'OP-01')
        self.assertEqual(asdict(item), dict(
            inspection_type='PROCESS', source_row_id='901', task_card_id='100', work_order_id='610',
            process_id='62', task_card_no='TASK-01', shop_task_no='SHOP-01', product_code='P-01',
            product_name='验收产品', product_spec='10 mm', process_code='OP-01', process_name='工序一',
            source_created_at='2026-12-01 09:00:00',
        ))

    def test_rejects_unusable_text(self):
        for value in ('a\x00b', '\ud800', 7):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.map(productName=value)
