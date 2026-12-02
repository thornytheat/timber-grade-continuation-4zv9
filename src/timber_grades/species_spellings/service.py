from ..contracts import Rejected
from .contracts import YardOrderProfileQuery, allow_required_terms, read_yard_order_profile, review_areas, start
from .formulation import apply, dictionary


def review_verify_dictionary(panel_rules):
    dictionary(panel_rules)
    review_areas(panel_rules)
    allow_required_terms(frozenset(), panel_rules)


def parse_panel_query(yard_order_profile, panel_rules):
    panel_draft, required = start(yard_order_profile, panel_rules)
    apply(panel_draft, yard_order_profile, panel_rules)
    allowed = review_areas(panel_rules)
    allow_required_terms(required, panel_rules)
    if panel_draft.panel_area and allowed and panel_draft.panel_area not in allowed:
        raise Rejected('unknown-area', f'{panel_draft.panel_area} is outside published coverage')
    if not panel_draft.panel_terms and not panel_draft.write_verified_grades:
        raise Rejected('empty-terms', 'query contains no searchable terms')
    unique_terms = tuple(dict.fromkeys(panel_draft.panel_terms))
    if len(unique_terms) > 48:
        raise Rejected('too-many-terms', 'at most 48 distinct search terms are allowed')
    return YardOrderProfileQuery(yard_order_profile, unique_terms, panel_draft.panel_area, panel_draft.panel_minimum, required,
                       tuple(panel_draft.panel_changes), panel_draft.endpoints, panel_draft.followup, panel_draft.write_verified_grades, read_yard_order_profile(yard_order_profile.options))
