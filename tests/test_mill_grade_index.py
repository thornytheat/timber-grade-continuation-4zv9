from tests.fixtures_local import CatalogCase
from dataclasses import replace
from timber_grades.contracts import Rejected
from timber_grades.mill_grade_index.service import index_plywood_grade, retrieve_plywood_grades
from timber_grades.strength_standards.service import visible_plywood_grades


class TestRetrieval(CatalogCase):

    def gathered(self, **panel_changes):
        plan = self.parse_panel_query(**panel_changes)
        return retrieve_plywood_grades(plan, self.panel_edition, visible_plywood_grades(self.panel_edition, plan)[0]).panel_matches

    def test_query_returns_candidates_with_recall_channels(self):
        panel_matches = self.gathered()
        self.assertTrue(panel_matches)
        self.assertTrue(all(panel_option.panel_channels for panel_option in panel_matches))

    def test_permuting_visible_records_keeps_same_order(self):
        # TRAP-53: Result order must be invariant to source batch order.
        plan = self.parse_panel_query()
        panel_visible = visible_plywood_grades(self.panel_edition, plan)[0]
        normal = retrieve_plywood_grades(plan, self.panel_edition, panel_visible)
        permuted = retrieve_plywood_grades(plan, self.panel_edition, panel_visible[::-1])
        self.assertEqual([(panel_match.key, panel_match.panel_score) for panel_match in normal.panel_matches], [(panel_match.key, panel_match.panel_score) for panel_match in permuted.panel_matches])

    def test_index_drops_invalid_index_fields_but_keeps_other_terms(self):
        source = self.first | {'plywood_grade_terms': ['Abert', None, 13], 'text': 'Abert'}
        self.assertEqual(index_plywood_grade(source)['abert'], 2)

    def test_out_of_catalog_supply_source_is_rejected(self):
        with self.assertRaises(Rejected) as fault:
            self.gathered(options={'ply_class_filter': ['not-on-register']})
        self.assertEqual(fault.exception.code, 'unregistered-panel-origin')

    def test_invalid_recall_capacity_cannot_silently_hide_candidates(self):
        instructions = self.parse_panel_query()
        invalid = replace(self.panel_edition, panel_rules=self.panel_edition.panel_rules | {'recall_limit': 0})
        with self.assertRaises(Rejected):
            retrieve_plywood_grades(instructions, invalid, visible_plywood_grades(self.panel_edition, instructions)[0])

    def test_query_with_no_hits_has_no_arbitrary_fallback_candidate(self):
        self.assertFalse(self.gathered(panel_query_value='cobaltbramble'))

    def test_model_codes_cannot_be_replaced_by_overlapping_keywords(self):
        self.assertFalse(self.gathered(panel_query_value='birch plywood' + ' 9000abc'))
