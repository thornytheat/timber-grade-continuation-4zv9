from tests.fixtures_local import CatalogCase
from dataclasses import replace
from timber_grades.contracts import PlywoodGradeMatch, Rejected
from timber_grades.moisture_readings.observations import verify_feature, verify_panel_provenance, bind_verify_observation


class TestOperationalSignals(CatalogCase):

    def run_feature(self, plywood_grade=None, panel_signals=None, **options):
        original = self.panel_record() if plywood_grade is None else plywood_grade
        return verify_feature(PlywoodGradeMatch(original, 1.0, ('text',), panel_signals or {}), self.parse_panel_query(**options), self.panel_edition,
                       {'variant': original.get('variant', 'control'), 'reason': 'assigned'})

    def test_invalid_source_clock_is_excluded(self):
        # TRAP-42: An arrival or observation after the request cannot affect serving.
        panel_stamp = {'publisher': 'local-steward', 'recorded_at': self.panel_as_of+1, 'batch': 2}
        item = PlywoodGradeMatch(self.panel_record() | {'verify_published_signal': panel_stamp}, 1.0)
        panel_record, panel_blocked = verify_panel_provenance(item, self.panel_edition, self.parse_panel_query())
        self.assertIsNone(panel_record)
        self.assertEqual(panel_blocked, 'signal-provenance-from-future')

    def test_future_business_reading_cannot_inflate_current_measurement(self):
        raw = self.panel_record() | {'plan_cut_updated_at': self.panel_as_of + 50}
        panel_selection = bind_verify_observation(PlywoodGradeMatch(raw, 1.0), self.parse_panel_query(), self.panel_edition)
        self.assertIsNone(panel_selection.panel_signals['moisture_margin_pct'])

    def test_operational_observation_binds_row_and_rule_versions(self):
        measured = bind_verify_observation(PlywoodGradeMatch(self.panel_record(), 1.0), self.parse_panel_query(), self.panel_edition)
        self.assertEqual(measured.panel_signals['plywood_grade_evidence'][0]['release'], 1)
        self.assertEqual(measured.panel_signals['plywood_grade_evidence'][0]['batch'], 'readings-1')
        self.assertIsNotNone(measured.panel_signals['moisture_margin_pct'])

    def test_optional_publisher_policy_fails_closed(self):
        policy = replace(self.panel_edition, panel_rules=self.panel_edition.panel_rules | {'require_provenance': True})
        _, panel_reason = verify_panel_provenance(PlywoodGradeMatch(self.panel_record(), 1.0), policy, self.parse_panel_query())
        self.assertEqual(panel_reason, 'signal-provenance-missing')

    def test_invalid_numeric_observation_is_rejected(self):
        malformed = self.panel_record() | {'moisture_pct': 'broken units'}
        with self.assertRaises(Rejected):
            bind_verify_observation(PlywoodGradeMatch(malformed, 1.0), self.parse_panel_query(), self.panel_edition)

    def test_only_ready_samples_at_the_request_time_are_read(self):
        reading = self.run_feature()
        self.assertEqual(reading.panel_signals['sample_at'], self.panel_as_of-240)
        self.assertGreater(reading.panel_signals['measured_value'], 3)
