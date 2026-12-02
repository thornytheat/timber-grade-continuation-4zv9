from dataclasses import replace
from pathlib import Path

from .contracts import Rejected, YardOrderProfile, decode
from .grade_revisions.service import PlywoodGradeRegister
from .species_spellings.service import parse_panel_query, review_verify_dictionary
from .mill_grade_index.service import index_plywood_grade, retrieve_plywood_grades
from .strength_standards.service import screen_plywood_grades, visible_plywood_grades
from .moisture_readings.service import context_for_plywood_grades
from .lot_tradeoffs.service import order_panel_matches
from .verified_grades.service import write_verified_grades
from .verified_grades.continuation import continuation_state, resume_seen_keys, resume_skip_pagination

TITLE = '木材采购等级词典检索'
PACKAGE = 'timber_grades'
PANEL_LOOKUP = '/api/grades/resolve'
PANEL_EXPOSURE_ENABLED = False


class PlywoodGradeDesk:
    def __init__(self, path):
        self.panel_registry = PlywoodGradeRegister(path, index_plywood_grade, retire_plywood_grade_withdrawals=False, validate=check_panel_publication)

    def health(self):
        panel_edition_id = self.panel_registry.current_panel()
        return {'service': PACKAGE, 'status': 'ready' if panel_edition_id else 'waiting-for-catalog', 'release': panel_edition_id}

    def seed(self, path):
        bundle = decode(Path(path).read_text(encoding='utf-8'))
        return self.panel_registry.publish(bundle['initial'])

    def search(self, panel_request_body, actor):
        yard_order_profile = YardOrderProfile.from_body(panel_request_body, actor)

        def evaluate_panel(panel_edition, traffic, prior_panel_receipt):
            panel_query = parse_panel_query(yard_order_profile, panel_edition.panel_rules)
            seen_keys, resume = resume_seen_keys(prior_panel_receipt), prior_panel_receipt is not None
            if resume:
                resume_skip_pagination(panel_query)

            panel_visible, panel_exclusions = visible_plywood_grades(panel_edition, panel_query)
            pool = retrieve_plywood_grades(panel_query, panel_edition, panel_visible)
            panel_eligible_pool = screen_plywood_grades(pool.panel_matches, panel_query, panel_edition.panel_rules)
            if panel_exclusions:
                panel_eligible_pool = replace(panel_eligible_pool, panel_rejections=panel_eligible_pool.panel_rejections | panel_exclusions)
            contextual = context_for_plywood_grades(panel_eligible_pool.panel_eligible, panel_query, panel_edition, traffic)
            selected = order_panel_matches(contextual, panel_query, panel_edition.panel_rules)
            if seen_keys:
                surviving = tuple(panel_match for panel_match in selected.found if panel_match.key not in seen_keys)
                remaining_after_window = max(0, len(surviving) - yard_order_profile.limit)
                selected = replace(selected, found=surviving)
            else:
                remaining_after_window = max(0, len(selected.found) - yard_order_profile.limit)
            statement = write_verified_grades(panel_edition, panel_query, pool, panel_eligible_pool, contextual, selected, resume=resume)
            statement['continuation'] = continuation_state(
                yard_order_profile, prior_panel_receipt, statement, seen_keys, remaining_after_window)
            return statement

        return self.panel_registry.decide(yard_order_profile, panel_request_body, evaluate_panel)


def check_panel_publication(panel_rules):
    review_verify_dictionary(panel_rules)
