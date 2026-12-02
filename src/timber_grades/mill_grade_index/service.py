from .contracts import PlywoodGradeRecall, PlywoodGradeIndex, checked_panel_matches, index_plywood_grade as index_plywood_grade, permitted_sources
from .matching import panel_field_presence, cap, find_plywood_grades, plywood_grade_sources


def retrieve_plywood_grades(panel_criteria, panel_edition, visible_plywood_grades):
    panel_scope = permitted_sources(visible_plywood_grades, panel_criteria, panel_edition.panel_rules)
    panel_options = plywood_grade_sources(panel_scope, panel_criteria.yard_order_profile, panel_edition.panel_rules)
    panel_index = PlywoodGradeIndex.panel_scope(panel_field_presence(panel_options, panel_criteria.yard_order_profile), panel_edition.postings)
    if panel_criteria.write_verified_grades:
        return PlywoodGradeRecall((), len(panel_index.plywood_grade_records), panel_index.bad)
    panel_options = find_plywood_grades(panel_criteria, panel_index, panel_edition.panel_rules)
    panel_verified = tuple(checked_panel_matches(panel_options))
    return PlywoodGradeRecall(panel_verified[:cap(panel_edition.panel_rules)], len(panel_index.plywood_grade_records), panel_index.bad)
