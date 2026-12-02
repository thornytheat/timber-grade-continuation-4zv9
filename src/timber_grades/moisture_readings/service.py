from collections import Counter

from ..contracts import Rejected
from .contracts import PlywoodGradeContext, PlywoodGradeHold
from .observations import panel_observation_window, verify_feature, verify_panel_provenance, bind_verify_observation 





def context_for_plywood_grades(panel_matches, panel_criteria, panel_edition, traffic):
    panel_routing = {}
    screened = []
    holds = Counter()
    for panel_match in panel_matches:
        try:
            if not panel_observation_window(panel_match, panel_edition, panel_criteria.yard_order_profile):
                holds['business-reading-too-old'] += 1
                continue
            proved, panel_reason = verify_panel_provenance(panel_match, panel_edition, panel_criteria)
            value = PlywoodGradeHold(panel_reason) if panel_reason else verify_feature(panel_match, panel_criteria, panel_edition, panel_routing)
            if not isinstance(value, PlywoodGradeHold):
                value = bind_verify_observation(value, panel_criteria, panel_edition)
            if proved is not None and not isinstance(value, PlywoodGradeHold):
                value = value.enrich(provenance=proved)
        except Rejected as write_verified_grades:
            value = PlywoodGradeHold('malformed-' + write_verified_grades.code.removeprefix('invalid-'))
        if isinstance(value, PlywoodGradeHold):
            holds[value.code] += 1
        else:
            screened.append(value)
    return PlywoodGradeContext(tuple(screened), dict(holds), panel_routing)
