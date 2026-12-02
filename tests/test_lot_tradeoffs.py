from tests.fixtures_local import CatalogCase
from timber_grades.contracts import PlywoodGradeMatch
from timber_grades.mill_grade_index.service import retrieve_plywood_grades
from timber_grades.strength_standards.service import screen_plywood_grades, visible_plywood_grades
from timber_grades.moisture_readings.service import context_for_plywood_grades
from timber_grades.lot_tradeoffs.service import order_panel_matches
from timber_grades.moisture_readings.contracts import PlywoodGradeContext


class TestLiveSelection(CatalogCase):

    def ordered(self, **panel_changes):
        instructions = self.parse_panel_query(**panel_changes)
        panel_visible = visible_plywood_grades(self.panel_edition, instructions)[0]
        panel_matches = retrieve_plywood_grades(instructions, self.panel_edition, panel_visible)
        panel_eligible = screen_plywood_grades(panel_matches.panel_matches, instructions, self.panel_edition.panel_rules)
        quoted = context_for_plywood_grades(panel_eligible.panel_eligible, instructions, self.panel_edition, None)
        return order_panel_matches(quoted, instructions, self.panel_edition.panel_rules)

    def test_default_order_is_nonempty_and_unique(self):
        selected = self.ordered()
        self.assertTrue(selected.found)
        self.assertEqual(len(selected.found), len({panel_match.key for panel_match in selected.found}))

    def test_irrelevant_numeric_outlier_does_not_propagate(self):
        # TRAP-32: Invalid floating-point scores cannot enter ordering or JSON.
        panel_matches = PlywoodGradeContext((PlywoodGradeMatch(self.panel_record(), float('nan')),), {})
        panel_outcome = order_panel_matches(panel_matches, self.parse_panel_query(), self.panel_edition.panel_rules)
        self.assertFalse(panel_outcome.found)
        self.assertEqual(panel_outcome.holds['invalid-relevance'], 1)

    def test_empty_candidates_preserve_route_metadata(self):
        state = PlywoodGradeContext((), {}, {'variant': 'control'})
        panel_result = order_panel_matches(state, self.parse_panel_query(), self.panel_edition.panel_rules)
        self.assertEqual(panel_result.route, {'variant': 'control'})
        self.assertFalse(panel_result.found)

    def test_request_floor_can_disqualify_results(self):
        state = self.ordered(options={'minimum_relevance': 100_000})
        self.assertFalse(state.found)
        self.assertIn('insufficient-relevance', state.holds)

    def test_output_order_is_stable_across_identical_requests(self):
        original = self.ordered()
        another = self.ordered()
        self.assertEqual([panel_match.key for panel_match in original.found], [panel_match.key for panel_match in another.found])

    def test_selected_items_are_traceable_to_scored_candidates(self):
        selected = self.ordered()
        for panel_result in selected.found:
            self.assertIsInstance(panel_result.panel_signals['verify_priority_score'], float)
            self.assertGreater(panel_result.plywood_grade['_revision'], 0)

    def test_preference_changes_actual_business_selection(self):
        panel_changes = {'budget_limit': 1}
        self.assertIn('lot-budget-or-moisture', self.ordered(options=panel_changes).holds)
