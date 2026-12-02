from tempfile import TemporaryDirectory
import json
from pathlib import Path
from unittest import TestCase

from timber_grades.contracts import PlywoodGradeReader, YardOrderProfile
from timber_grades.portal import PlywoodGradeDesk
from timber_grades.species_spellings.service import parse_panel_query

SAMPLE = Path(__file__).resolve().parents[1] / 'sample_data' / 'field_catalog.json'


class CatalogCase(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'catalog.state'
        self.portal = PlywoodGradeDesk(self.path)
        self.sample = json.loads(SAMPLE.read_text(encoding='utf-8'))
        self.request = self.sample['request']
        self.panel_as_of = self.request['at']
        self.reader = PlywoodGradeReader('default-reader', ('public',))
        self.portal.seed(SAMPLE)
        self.panel_edition = self.portal.panel_registry.panel_snapshot()
        self.first = self.sample['initial']['upsert'][0]

    def panel_request_body(self, **panel_changes):
        original = dict(self.request)
        for external, internal in (('query', 'panel_query_value'), ('at', 'panel_as_of'), ('revision', 'panel_edition_id')):
            if internal in panel_changes:
                panel_changes[external] = panel_changes.pop(internal)
        if 'options' in panel_changes:
            panel_changes['options'] = original['options'] | panel_changes['options']
        return original | panel_changes

    def parse_panel_query(self, **panel_changes):
        return parse_panel_query(YardOrderProfile.from_body(self.panel_request_body(**panel_changes), self.reader), self.panel_edition.panel_rules)

    def perform(self, **panel_changes):
        return self.portal.search(self.panel_request_body(**panel_changes), self.reader)

    def amend_panel(self, panel_edition_id=1, **panel_changes):
        if 'panel_rules' in panel_changes:
            panel_changes['settings'] = panel_changes.pop('panel_rules')
        return self.portal.panel_registry.publish({'base': panel_edition_id, 'operation_id': f'change-{panel_edition_id}'} | panel_changes)

    def panel_record(self, panel_position=0):
        key = self.sample['initial']['upsert'][panel_position]['id']
        return next(plywood_grade for plywood_grade in self.panel_edition.plywood_grade_records if plywood_grade['id'] == key)
