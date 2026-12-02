from tests.fixtures_local import CatalogCase
from timber_grades.strength_standards.conditions import check_panel_eligibility


class TestEligibility(CatalogCase):

    def evaluate_panel(self, panel_record=None, **panel_changes):
        return check_panel_eligibility(self.panel_record() if panel_record is None else panel_record, self.parse_panel_query(**panel_changes), self.panel_edition.panel_rules)

    def test_effective_window_uses_exclusive_end(self):
        end = self.panel_record()['plywood_grade_live_until']
        self.assertEqual(self.evaluate_panel(panel_as_of=end).code, 'outside-effective-window')

    def test_missing_operational_state_never_defaults_open(self):
        broken = dict(self.panel_record())
        del broken['grade_status']
        self.assertEqual(self.evaluate_panel(broken).code, 'malformed-state')

    def test_malformed_dates_are_masked_independently(self):
        # TRAP-44: The broken record cannot poison or pass the eligible set.
        panel_match = self.panel_record() | {'plywood_grade_live_from': 'late'}
        self.assertEqual(self.evaluate_panel(panel_match).code, 'malformed-integer')
        self.assertTrue(self.evaluate_panel().usable)

    def test_unexpected_area_does_not_pass(self):
        notice = self.panel_record() | {'area': 'unserved'}
        self.assertEqual(self.evaluate_panel(notice).code, 'out-of-area')

    def test_operator_hold_expires_at_upper_boundary(self):
        panel_active = {'code': 'close-for-review', 'from': self.panel_as_of-1, 'until': self.panel_as_of+50}
        item = self.panel_record() | {'plywood_grade_holds': [panel_active]}
        self.assertEqual(self.evaluate_panel(item).code, 'operator-hold')
        self.assertTrue(self.evaluate_panel(item, panel_as_of=self.panel_as_of+50).usable)

    def test_missing_required_clearance_is_visible_as_a_hold(self):
        panel_query_value = self.parse_panel_query()
        rule = self.panel_edition.panel_rules | {'clearance_version': 8}
        self.assertEqual(check_panel_eligibility(self.panel_record(), panel_query_value, rule).code, 'clearance-version-unavailable')

    def test_domain_operational_rule(self):
        self.assertEqual(self.evaluate_panel(self.panel_record() | {'measurement_unit': 'unknown'}).code, 'rating-units-conflict')
