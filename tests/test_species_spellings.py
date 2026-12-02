from tests.fixtures_local import CatalogCase
from timber_grades.contracts import Rejected
from timber_grades.species_spellings.service import review_verify_dictionary
from timber_grades.species_spellings.formulation import lex, edit_cost


class TestQueryIntake(CatalogCase):

    def test_query_normalizes_to_search_terms(self):
        packet = self.parse_panel_query()
        self.assertIn('birch', packet.panel_terms)
        self.assertEqual(packet.panel_area, 'interior')

    def test_request_limits_reject_boolean_values(self):
        with self.assertRaises(Rejected) as fault:
            self.parse_panel_query(limit=True)
        self.assertEqual(fault.exception.code, 'invalid-integer')

    def test_area_scope_is_validated(self):
        with self.assertRaises(Rejected) as fault:
            self.parse_panel_query(options={'grade': 'outside-registry'})
        self.assertIn(fault.exception.code, ('unknown-area', 'conflicting-area'))

    def test_measurement_request_contract(self):
        packet = self.parse_panel_query(options={'yard_order_profile': {'moisture_pct': 10}})
        self.assertEqual(packet.panel_constraints, {'moisture_pct': 10.0})
        with self.assertRaises(Rejected):
            self.parse_panel_query(options={'yard_order_profile': {'unpublished_dimension': 10}})

    def test_offsets_point_back_to_original_input(self):
        # TRAP-45: Unicode normalization may change glyphs without moving the original span.
        raw = '🔥 Ｂirch cáfe ﬁttings'
        parsed = lex(raw)
        self.assertEqual(parsed[0].text, 'birch')
        self.assertEqual(raw[parsed[0].start:parsed[0].end], 'Ｂirch')
        self.assertEqual(parsed[-1].text, 'fittings')

    def test_numeric_identifier_cannot_be_normalized_away(self):
        with self.assertRaises(Rejected) as fault:
            review_verify_dictionary(self.panel_edition.panel_rules | {'yard_order_profile_aliases': {'case 110': 'case'}})
        self.assertEqual(fault.exception.code, 'protected-model-code')

    def test_edit_distance_can_correct_a_single_transposition(self):
        self.assertEqual(edit_cost('birhc', 'birch'), 1)
        self.assertEqual(edit_cost('birch', 'birch'), 0)
        self.assertEqual(edit_cost('', 'ab'), 2)
