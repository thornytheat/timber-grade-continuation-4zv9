import copy

from tests.fixtures_local import CatalogCase
from timber_grades.contracts import PlywoodGradeReader, Rejected


class TestInspectionContinuation(CatalogCase):
    """续查链：把质检员没查完的采购单接着查完。

    续查以已发批次的键集合（而非目录位置）为游标，因此目录补新货、
    旧货降价导致排序变化时，已发批次绝不重复计入，新货仍可在后续页到达。
    """

    def new_lot(self, lot_id, **changes):
        record = copy.deepcopy(self.sample['initial']['upsert'][0])
        record.update({'id': lot_id, 'grade_caption': f'Birch Plywood · {lot_id}'})
        record.update(changes)
        return record

    def restock(self, base, operation_id, upsert=(), remove=()):
        return self.portal.panel_registry.publish(
            {'base': base, 'operation_id': operation_id, 'upsert': list(upsert), 'remove': list(remove)})

    def test_continuation_skips_already_issued_lots(self):
        first = self.perform(request_id='po-1', limit=1)
        self.assertEqual([item['material_grade'] for item in first['items']], ['birch-panel-b'])
        second = self.perform(request_id='po-2', previous='po-1', limit=1)
        self.assertEqual([item['material_grade'] for item in second['items']], ['birch-laminate'])
        self.assertEqual(second['continuation']['seen_material_grades'], ['birch-panel-b', 'birch-laminate'])
        self.assertEqual(second['continuation']['skipped_seen'], 1)

    def test_full_chain_issues_each_lot_exactly_once(self):
        self.perform(request_id='chain-1', limit=1)
        chain = []
        previous = 'chain-1'
        for index in range(2, 6):
            receipt = self.perform(request_id=f'chain-{index}', previous=previous, limit=1)
            chain.extend(item['material_grade'] for item in receipt['items'])
            previous = f'chain-{index}'
        self.assertEqual(chain, ['birch-laminate', 'birch-panel-bb'])
        # 头部单据自己的批次也要并入去重判断。
        head = self.perform(request_id='chain-1', limit=1)
        issued = head['continuation']['seen_material_grades'] + chain
        self.assertEqual(len(issued), len(set(issued)))
        self.assertTrue(receipt['continuation']['exhausted'])

    def test_restock_and_repricing_reorder_catalog_but_continuation_stays_correct(self):
        self.perform(request_id='first-batch', limit=1)  # 首批核完 birch-panel-b
        self.restock(1, 'restock-1', upsert=(
            self.new_lot('birch-panel-new', fixed_fee=4, usage_fee=0.1),
            self.new_lot('birch-laminate', fixed_fee=2),
        ))
        # 新目录里新货入册、旧货降价，整体排序已经改变（b 不再排在第一位）。
        current = self.perform(request_id='full-after-restock', limit=30)
        reordered = [item['material_grade'] for item in current['items']]
        self.assertIn('birch-panel-new', reordered)
        self.assertNotEqual(reordered[0], 'birch-panel-b')
        # 续查仍从新排序里剔除首批，且刚入册的补货能够在续页到达。
        resumed = self.perform(request_id='resumed-1', previous='first-batch', limit=30)
        resumed_ids = [item['material_grade'] for item in resumed['items']]
        self.assertNotIn('birch-panel-b', resumed_ids)
        self.assertIn('birch-panel-new', resumed_ids)
        self.assertEqual(len(resumed_ids), len(set(resumed_ids)))

    def test_retry_of_a_continuation_is_idempotent_and_does_not_double_count(self):
        self.perform(request_id='idem-1', limit=1)
        body = self.panel_request_body(request_id='idem-2', previous='idem-1', limit=1)
        once = self.portal.search(body, self.reader)
        again = self.portal.search(dict(body), self.reader)
        self.assertEqual(once, again)
        self.assertEqual(once['continuation']['seen_material_grades'], again['continuation']['seen_material_grades'])

    def test_withdrawn_lots_cannot_be_released_on_a_continuation_page(self):
        self.perform(request_id='w-1', limit=1)
        self.restock(1, 'withdraw-1', remove=['birch-panel-bb'])
        resumed = self.perform(request_id='w-2', previous='w-1', limit=30)
        self.assertNotIn('birch-panel-bb', [item['material_grade'] for item in resumed['items']])

    def test_a_different_purchasing_account_cannot_continue_another_accounts_receipt(self):
        self.perform(request_id='owned-1', limit=1)
        intruder = PlywoodGradeReader('buyer-2', ('public',))
        with self.assertRaises(Rejected) as denial:
            self.portal.search(self.panel_request_body(request_id='intrusion', previous='owned-1'), intruder)
        self.assertEqual((denial.exception.status, denial.exception.code), (403, 'continuation-denied'))

    def test_continuation_requires_an_existing_receipt(self):
        with self.assertRaises(Rejected) as denial:
            self.perform(request_id='orphan', previous='never-issued')
        self.assertEqual((denial.exception.status, denial.exception.code), (404, 'unknown-receipt'))

    def test_continuation_and_position_cursor_cannot_be_mixed(self):
        self.perform(request_id='cursor-1', limit=1)
        with self.assertRaises(Rejected) as denial:
            self.perform(request_id='cursor-2', previous='cursor-1', limit=1, options={'page': 'abcde'})
        self.assertEqual(denial.exception.code, 'continuation-page-conflict')

    def test_continuation_receipts_carry_next_page_pointer_and_suppress_position_cursor(self):
        first = self.perform(request_id='meta-1', limit=1)
        self.assertEqual(first['continuation']['previous_request'], 'meta-1')
        self.assertEqual(first['continuation']['remaining_ordered'], 2)
        second = self.perform(request_id='meta-2', previous='meta-1', limit=1)
        self.assertEqual(second['continuation']['resumed_from'], 'meta-1')
        self.assertIsNone(second['next_page'])
        self.assertFalse(second['continuation']['exhausted'])
