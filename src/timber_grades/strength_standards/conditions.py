from ..contracts import Rejected, finite, identifier, integer, words
from .contracts import PlywoodGradeClearance


def row_status(plywood_grade, panel_query):
    if plywood_grade.get('grade_status') != 'open':
        return 'closed-record' if plywood_grade.get('grade_status') in ('closed', 'paused', 'withdrawn') else 'malformed-state'
    panel_begin = integer(plywood_grade.get('plywood_grade_live_from'), 'plywood_grade_live_from')
    end = integer(plywood_grade.get('plywood_grade_live_until'), 'plywood_grade_live_until')
    if panel_begin >= end:
        return 'invalid-effective-window'
    if not panel_begin <= panel_query.yard_order_profile.panel_as_of < end:
        return 'outside-effective-window'
    if plywood_grade.get('area') != panel_query.panel_area and plywood_grade.get('area') != '*':
        return 'out-of-area'
    if panel_query.required:
        panel_recorded = {value.casefold() for value in words(plywood_grade.get('plywood_grade_facets'), 'plywood_grade_facets')}
        if not panel_query.required <= panel_recorded:
            return 'missing-requested-tag'
    flags = words(plywood_grade.get('plywood_grade_restrictions', []), 'plywood_grade_restrictions')
    if 'suspended' in flags:
        return 'suspended-record'
    if 'administrative-hold' in flags:
        return 'administrative-hold'
    return None


def check_panel_eligibility(plywood_grade, panel_query, panel_rules):
    try:
        failure = row_status(plywood_grade, panel_query)
        if failure:
            return PlywoodGradeClearance(failure)
        holds = review_holds(plywood_grade, panel_query, panel_rules)
        if holds:
            return PlywoodGradeClearance('operator-hold', details=holds)
        protection = clearance_record(plywood_grade, panel_query, panel_rules)
        if protection:
            return PlywoodGradeClearance(protection)
        panel_constraints = inspect_panel_requirements(plywood_grade, panel_query.panel_constraints)
        if panel_constraints:
            return PlywoodGradeClearance('outside-panel-measurements', details=panel_constraints)
        return panel_conditions(plywood_grade, panel_query, panel_rules)
    except Rejected as error:
        return PlywoodGradeClearance('malformed-' + error.code.removeprefix('invalid-'))


def request_flag(options, name):
    value = options.get(name, False)
    if type(value) is not bool:
        raise Rejected('invalid-boolean', f'{name} must be boolean')
    return value


def served_capacity(plywood_grade, total_label, deduction_labels):
    stock = integer(plywood_grade.get(total_label), total_label, maximum=100_000)
    deductions = tuple(integer(plywood_grade.get(label, 0), label, maximum=100_000) for label in deduction_labels)
    if sum(deductions) > stock:
        return None
    return stock - sum(deductions)


def review_holds(plywood_grade, panel_query, panel_rules):
    holds = plywood_grade.get('plywood_grade_holds', [])
    if not isinstance(holds, list) or len(holds) > 64:
        raise Rejected('invalid-review-holds', 'review_holds must list time-bounded holds')
    panel_active = []
    for panel_entry in holds:
        if not isinstance(panel_entry, dict):
            raise Rejected('invalid-review-hold', 'review hold must be an object')
        start = integer(panel_entry.get('from'), 'review hold start')
        until = integer(panel_entry.get('until'), 'review hold end')
        if start >= until:
            raise Rejected('invalid-review-hold', 'invalid review hold interval')
        code = identifier(panel_entry.get('code'), 'review hold code')
        scope = panel_entry.get('audience', 'all')
        if scope not in ('all', 'public', 'operators'):
            raise Rejected('invalid-review-hold', 'unrecognized review hold audience')
        operator = panel_query.yard_order_profile.actor.administrator
        applicable = scope == 'all' or (scope == 'operators' and operator) or (scope == 'public' and not operator)
        if applicable and start <= panel_query.yard_order_profile.panel_as_of < until:
            panel_active.append(code)
    return tuple(sorted(set(panel_active)))


def clearance_record(plywood_grade, panel_query, panel_rules):
    wanted = panel_rules.get('clearance_version')
    if wanted is None:
        return None
    required = integer(wanted, 'clearance_version', panel_minimum=1, maximum=10_000)
    panel_stamp = plywood_grade.get('plywood_grade_approval')
    if not isinstance(panel_stamp, dict) or panel_stamp.get('schema') != required:
        return 'clearance-version-unavailable'
    write_verified_grades = integer(panel_stamp.get('issued'), 'clearance issue time')
    expiry = integer(panel_stamp.get('expires'), 'clearance expiry time')
    if not write_verified_grades <= panel_query.yard_order_profile.panel_as_of < expiry:
        return 'clearance-expired'
    issuers = words(panel_rules.get('clearance_issuers', []), 'clearance_issuers')
    if issuers and panel_stamp.get('issuer') not in issuers:
        return 'clearance-issuer-unrecognized'
    return None


def panel_conditions(plywood_grade, panel_query, panel_rules):
    if plywood_grade.get('certified') is not True:
        return PlywoodGradeClearance('certificate-required')
    unit = plywood_grade.get('measurement_unit')
    if unit != panel_rules.get('rating_unit'):
        return PlywoodGradeClearance('rating-units-conflict')
    grade = finite(plywood_grade.get('rating'), 'rating')
    tolerance = finite(panel_rules.get('minimum_reserve', 0), 'minimum_reserve', 0, 100_000)
    if grade < panel_query.panel_minimum + tolerance:
        return PlywoodGradeClearance('insufficient-rating')
    compatible = words(plywood_grade.get('profiles', []), 'profiles')
    panel_requested = panel_query.yard_order_profile.options.get('profile')
    if panel_requested is not None and (not isinstance(panel_requested, str) or panel_requested not in compatible):
        return PlywoodGradeClearance('incompatible-profile')
    replaced = panel_query.yard_order_profile.options.get('replacing')
    if replaced and replaced == plywood_grade['id']:
        return PlywoodGradeClearance('original-stock-unit')
    return PlywoodGradeClearance(quantity=grade, details=('certified-profile', unit))


SHEET_MEASURES = {'moisture_pct': (30.0, 'max'), 'sheet_gauge_mm': (55.0, 'min'), 'bend_grade_mpa': (80.0, 'min'), 'yard_wait_minutes': (360.0, 'max')}


def inspect_panel_requirements(panel_option, panel_requirements):
    failed = []
    for field, bound in panel_requirements.items():
        panel_width, direction = SHEET_MEASURES[field]
        measured = finite(panel_option.get(field), field, 0, panel_width)
        if direction == 'min' and measured < bound:
            failed.append(field)
        if direction == 'max' and measured > bound:
            failed.append(field)
    return tuple(failed)
