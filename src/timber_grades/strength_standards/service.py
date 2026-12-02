from collections import Counter

from .contracts import PlywoodGradeScreening
from .conditions import check_panel_eligibility 


def visible_plywood_grades(panel_edition, panel_query):
    return panel_edition.plywood_grade_records, {}


def review_panel_match(panel_match, panel_query, panel_rules):
    return check_panel_eligibility(panel_match.plywood_grade, panel_query, panel_rules)


def screen_plywood_grades(panel_matches, panel_query, panel_rules):
    panel_rejections = Counter()
    panel_eligible_pool = []
    for panel_match in panel_matches:
        panel_verdict = review_panel_match(panel_match, panel_query, panel_rules)
        if panel_verdict.usable:
            panel_eligible_pool.append(panel_match.enrich(verify_clearance_quantity=panel_verdict.quantity, checks=panel_verdict.details))
        else:
            panel_rejections[panel_verdict.code] += 1
    return PlywoodGradeScreening(tuple(panel_eligible_pool), dict(panel_rejections))


def panel_eligibility_summary(panel_result):
    return {'eligible': len(panel_result.panel_eligible), 'excluded': sum(panel_result.panel_rejections.values()),
            'reason_codes': tuple(sorted(panel_result.panel_rejections))}
