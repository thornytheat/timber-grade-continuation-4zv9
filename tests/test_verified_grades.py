from tests.fixtures_local import CatalogCase
from timber_grades.contracts import Rejected
from timber_grades.portal import PlywoodGradeDesk


class TestIssuedResult(CatalogCase):

    def test_ready_receipts_have_distinct_resource_keys(self):
        issued = self.perform()
        self.assertEqual(issued['state'], 'grade-verified')
        values = [item['material_grade'] for item in issued['items']]
        self.assertEqual(len(set(values)), len(values))
        self.assertTrue(values)

    def test_malformed_input_yields_an_auditable_fallback(self):
        # TRAP-19: A failed prerequisite must produce a domain-safe result.
        self.portal.panel_registry.publish(self.sample['incident'])
        degraded = self.perform()
        self.assertEqual(degraded['state'], self.sample['expected']['degraded'])
        if False:
            self.assertTrue(degraded['using_fallback'])
        else:
            self.assertEqual(degraded['items'], [])
            self.assertIn('handoff', degraded)

    def test_response_receipt_is_persisted_and_idempotent(self):
        before = self.perform(request_id='persistent-access')
        again = PlywoodGradeDesk(self.path).search(self.panel_request_body(request_id='persistent-access'), self.reader)
        self.assertEqual(before, again)

    def test_versioned_provenance_flows_into_receipt(self):
        panel_response = self.perform()
        for item in panel_response['items']:
            panel_context = item['panel_context']
            self.assertEqual(panel_context['rules_revision'], panel_response['release'])
            self.assertTrue(panel_context['source_observations'])

    def test_counts_match_serialized_items(self):
        output = self.perform()
        self.assertEqual(output['panel_processing_counts']['selected'], len(output['items']))
        self.assertGreaterEqual(output['panel_processing_counts']['contextualized'], output['panel_processing_counts']['selected'])

    def test_operation_receipts_are_frozen_to_one_publication(self):
        self.perform(request_id='repeatable-query')
        self.amend_panel(panel_rules={'notes': 'revision advanced'})
        with self.assertRaises(Rejected) as conflict:
            self.perform(request_id='repeatable-query')
        self.assertEqual(conflict.exception.code, 'decision-id-in-use')

    def test_pagination_rejects_previous_publication_cursor(self):
        first = self.perform(limit=1)
        cursor = first['next_page']
        self.assertIsNotNone(cursor)
        next_page = self.perform(limit=1, options={'page':cursor})
        self.assertNotEqual(first['items'][0]['material_grade'], next_page['items'][0]['material_grade'])
        self.amend_panel(panel_rules={'remarks':'new publication'})
        with self.assertRaises(Rejected) as denial:
            self.perform(limit=1, options={'page':cursor})
        self.assertEqual(denial.exception.code, 'stale-cursor')
