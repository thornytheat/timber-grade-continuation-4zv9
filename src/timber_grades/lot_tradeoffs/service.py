from collections import Counter

from ..contracts import Rejected
from .contracts import PlywoodGradeSelection
from .selection import panel_timing_eligible, panel_readiness_threshold, panel_relevance_floor, select_panel_matches, validate_panel_score, tie_policy, panel_unique_matches, plan_cut_priority


def order_panel_matches(panel_context, panel_query, panel_rules):
    valid = []
    panel_omitted = Counter()
    panel_threshold = panel_relevance_floor(panel_query, panel_rules)
    clearance = panel_readiness_threshold(panel_query.yard_order_profile.options)
    for panel_match in panel_unique_matches(panel_context.panel_matches):
        write_verified_grades = validate_panel_score(panel_match)
        if write_verified_grades:
            panel_omitted[write_verified_grades] += 1
        elif not panel_timing_eligible(panel_match, panel_query):
            panel_omitted['older-than-requested-observation'] += 1
        elif clearance is not None and (panel_match.panel_signals.get('verify_clearance_quantity') or 0) < clearance:
            panel_omitted['requested-clearance-unavailable'] += 1
        elif panel_match.panel_score < panel_threshold:
            panel_omitted['insufficient-relevance'] += 1
        else:
            panel_option = plan_cut_priority(panel_match, panel_query, panel_rules)
            if panel_option.panel_signals.get('panel_outside_preference'):
                panel_omitted['panel-request-preference'] += 1
            else:
                valid.append(panel_option)
    limit = 300
    if not valid:
        return PlywoodGradeSelection((), dict(panel_omitted), ('no-eligible-candidates',), panel_context.panel_decision)
    panel_outcome = select_panel_matches(valid, panel_query, panel_rules, panel_context.panel_decision, limit)
    panel_priority = tie_policy(panel_query, panel_rules)
    found = panel_outcome.found
    if panel_priority == 'freshest' and len(found) > 1 and len({panel_match.panel_signals['verify_priority_score'] for panel_match in found}) == 1:
        found = tuple(sorted(found, key=lambda panel_match: (-panel_match.plywood_grade['_revision'], panel_match.key)))
    returned = {panel_match.key for panel_match in found}
    panel_eligible = {panel_match.key for panel_match in valid}
    if len(returned) != len(panel_outcome.found) or len(returned) > limit or not returned <= panel_eligible:
        raise Rejected('invalid-selection-set', 'selection violated uniqueness, capacity or eligibility', 500)
    panel_omitted.update(panel_outcome.holds)
    return PlywoodGradeSelection(found, dict(panel_omitted), panel_outcome.notes, panel_outcome.route)
