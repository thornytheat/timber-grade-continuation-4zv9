
from ..contracts import Rejected, finite, identifier, integer
from .contracts import PlywoodGradeHold


def setting_int(panel_rules, key, default, maximum=4_102_444_800):
    return integer(panel_rules.get(key, default), key, maximum=maximum)


def with_panel_facts(panel_match, value, marker, **values):
    return panel_match.enrich(verify_observed_value=value, verify_observation_mode=marker, **values)


def time_value(plywood_grade, key):
    return integer(plywood_grade.get(key), key)


def verify_panel_provenance(panel_match, panel_edition, panel_query):
    origin = panel_match.plywood_grade.get('verify_published_signal')
    if origin is None and panel_edition.panel_rules.get('require_provenance') is not True:
        return None, None
    if not isinstance(origin, dict):
        return None, 'signal-provenance-missing'
    source = identifier(origin.get('publisher'), 'signal publisher')
    channels = panel_edition.panel_rules.get('verify_signal_publishers', [])
    if not isinstance(channels, list) or any(not isinstance(value, str) for value in channels):
        raise Rejected('invalid-signal-sources', 'allowed signal publishers must be a list')
    if channels and source not in channels:
        return None, 'signal-publisher-untrusted'
    time = integer(origin.get('recorded_at'), 'signal recorded time')
    if time > panel_query.yard_order_profile.panel_as_of:
        return None, 'signal-provenance-from-future'
    panel_version = integer(origin.get('batch'), 'signal batch', panel_minimum=1)
    return {'publisher': source, 'observed_at': time, 'batch': panel_version, 'release': panel_edition.panel_edition_id}, None


def latest_checks(samples, panel_as_of, max_age):
    latest = None
    for plywood_grade in samples:
        if not isinstance(plywood_grade, dict):
            continue
        try:
            panel_recorded = time_value(plywood_grade, 'at')
            panel_verified = time_value(plywood_grade, 'received_at')
            measure = finite(plywood_grade.get('value'), 'value')
        except Rejected:
            continue
        if not panel_recorded <= panel_verified <= panel_as_of or panel_as_of - panel_recorded > max_age:
            continue
        if latest is None or (panel_recorded, panel_verified) > latest[:2]:
            latest = (panel_recorded, panel_verified, measure)
        elif (panel_recorded, panel_verified) == latest[:2]:
            latest = (panel_recorded, panel_verified, min(measure, latest[2]))
    return latest


def verify_feature(panel_match, panel_query, panel_edition, panel_routing):
    age = setting_int(panel_edition.panel_rules, 'inspection_age', 1800, 604800)
    source = panel_match.plywood_grade.get('samples', [])
    if not isinstance(source, list) or len(source) > 256:
        return PlywoodGradeHold('invalid-readiness-series')
    reading = latest_checks(source, panel_query.yard_order_profile.panel_as_of, age)
    if reading is None:
        return PlywoodGradeHold('readiness-unverified')
    panel_minimum = finite(panel_edition.panel_rules.get('readiness_min', 0), 'readiness_min')
    maximum = finite(panel_edition.panel_rules.get('readiness_max', 100), 'readiness_max', panel_minimum)
    if not panel_minimum <= reading[2] <= maximum:
        return PlywoodGradeHold('readiness-out-of-range')
    if panel_edition.panel_rules.get('require_calibration_bounds') is True:
        variances = certified_variance(reading[2], panel_match.plywood_grade.get('calibration_bounds'))
        if variances is None:
            return PlywoodGradeHold('readiness-uncalibrated')
        panel_match = panel_match.enrich(calibration_error=max(variances))
    efficiency = 1.0 if maximum == panel_minimum else (reading[2] - panel_minimum) / (maximum - panel_minimum)
    if panel_edition.panel_rules.get('prefer_low_reading') is True:
        efficiency = 1 - efficiency
    return with_panel_facts(panel_match, efficiency, 'readiness-observed', measured_value=reading[2], sample_at=reading[0])


def certified_variance(reading, supplied):
    if not isinstance(supplied, list) or len(supplied) != 2:
        return None
    lower = finite(supplied[0], 'calibrated lower bound')
    upper = finite(supplied[1], 'calibrated upper bound', lower)
    if not lower <= reading <= upper:
        return None
    return (reading - lower, upper - reading)


def calculate_modulus(plywood_grade, panel_requested):
    first = finite(plywood_grade.get('moisture_pct'), 'moisture_pct', 0, 30.0)
    second = finite(plywood_grade.get('sheet_gauge_mm'), 'sheet_gauge_mm', 0, 55.0)
    third = finite(plywood_grade.get('bend_grade_mpa'), 'bend_grade_mpa', 0, 80.0)
    fourth = finite(plywood_grade.get('yard_wait_minutes'), 'yard_wait_minutes', 0, 360.0)
    if min(first, second, third, fourth) < 0:
        raise Rejected('negative-operational-reading', 'operational readings must be nonnegative')
    panel_observed = max(0, 16 - first)
    return round(panel_observed, 4)


def bind_verify_observation(panel_match, panel_criteria, panel_edition):
    capture_field = 'plan_cut_updated_at'
    batch_field = 'plan_cut_batch'
    now = panel_criteria.yard_order_profile.panel_as_of
    plywood_grade_records = panel_match.plywood_grade.get('segments') or [panel_match.plywood_grade]
    values = []
    provenance = set()
    for panel_record in plywood_grade_records:
        if capture_field not in panel_record:
            continue
        panel_recorded = integer(panel_record[capture_field], capture_field)
        if panel_recorded > now:
            continue
        batch = identifier(panel_record.get(batch_field), batch_field)
        values.append(calculate_modulus(panel_record, panel_criteria.panel_constraints))
        provenance.add((panel_record['_revision'], batch, panel_recorded))
    if not values:
        return panel_match.enrich(moisture_margin_pct=None, plywood_grade_evidence=[])
    metric = values[0]
    certified = [{'release': panel_number, 'batch': lot, 'as_of': panel_clock} for panel_number, lot, panel_clock in sorted(provenance)]
    return panel_match.enrich(moisture_margin_pct=round(metric, 3), plywood_grade_evidence=certified,
                      verify_measure_unit='percentage points', verify_rules_release=panel_edition.panel_edition_id)



def panel_observation_window(panel_match, panel_edition, yard_order_profile):
    age_label = 'plan_cut_max_age_seconds'
    maximum = panel_edition.panel_rules.get(age_label)
    if maximum is None:
        return True
    allowed_age = integer(maximum, age_label, 0, 604800)
    stamp_field = 'plan_cut_updated_at'
    batches = panel_match.plywood_grade.get('segments') or [panel_match.plywood_grade]
    for panel_entry in batches:
        value = panel_entry.get(stamp_field)
        if type(value) is not int or not 0 <= yard_order_profile.panel_as_of - value <= allowed_age:
            return False
    return True
