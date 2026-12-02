from tests.fixtures_local import CatalogCase
from timber_grades.contracts import Rejected
from timber_grades.portal import PlywoodGradeDesk


class TestReleaseLedger(CatalogCase):

    def test_publications_advance_and_retry_is_idempotent(self):
        options = {'settings': {'review_note': 'verified by steward'}}
        once = self.amend_panel(**options)
        repeated = self.amend_panel(**options)
        self.assertEqual(once, repeated)
        self.assertEqual(self.portal.panel_registry.current_panel(), 2)

    def test_operation_key_cannot_describe_two_amendments(self):
        self.amend_panel(panel_rules={'review_note': 'first'})
        with self.assertRaisesRegex(Rejected, r'[Oo]peration|identifier|token'):
            self.amend_panel(panel_rules={'review_note': 'changed'})

    def test_release_restores_previous_postings(self):
        # TRAP-54: A historical edition must pair records with its own index.
        key = self.first['id']
        cue = 'backdated-phrase'
        self.amend_panel(upsert=[self.first | {'plywood_grade_terms': [cue]}])
        self.assertIn(key, self.portal.panel_registry.panel_snapshot().postings[cue])
        self.assertNotIn(cue, self.portal.panel_registry.panel_snapshot(1).postings)
        restore = self.portal.panel_registry.rollback({'base': 2, 'to': 1, 'operation_id': 'restore-postings'})
        self.assertEqual(restore['revision'], 3)
        self.assertNotIn(cue, self.portal.panel_registry.panel_snapshot().postings)

    def test_permanent_withdrawal_survives_rollback(self):
        key = self.first['id']
        self.amend_panel(ban=[key])
        self.portal.panel_registry.rollback({'base': 2, 'to': 1, 'operation_id': 'restore-others'})
        self.assertNotIn(key, {plywood_grade['id'] for plywood_grade in self.portal.panel_registry.panel_snapshot().plywood_grade_records})
        self.assertNotIn(key, {plywood_grade['id'] for plywood_grade in self.portal.panel_registry.panel_snapshot(1).plywood_grade_records})

    def test_two_writers_cannot_both_advance_same_base(self):
        from concurrent.futures import ThreadPoolExecutor

        def write(name):
            try:
                return self.amend_panel(operation_id=name, panel_rules={'revision_writer': name})['revision']
            except Rejected as error:
                return error.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            panel_observed = set(pool.map(write, ('publisher-a', 'publisher-b')))
        self.assertEqual(panel_observed, {2, 'stale-base'})

    def test_new_process_recovers_same_release_data(self):
        self.amend_panel(panel_rules={'verified': True})
        panel_window = PlywoodGradeDesk(self.path).panel_registry.panel_snapshot()
        self.assertEqual(panel_window.panel_edition_id, 2)
        self.assertIs(panel_window.panel_rules['verified'], True)

    def test_bad_amendment_rolls_back_atomically(self):
        item = self.first | {'plywood_grade_terms': ['removed marker']}
        with self.assertRaises(Rejected):
            self.amend_panel(upsert=[item], panel_rules={'yard_order_profile_aliases': {'part 420': 'no-model'}})
        self.assertEqual(self.portal.panel_registry.current_panel(), 1)
        self.assertNotIn('removed', self.portal.panel_registry.panel_snapshot().postings)
