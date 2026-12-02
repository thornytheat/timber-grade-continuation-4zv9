from collections import Counter
from decimal import Decimal
import math

from ..contracts import Rejected, finite, integer
from .contracts import PlywoodGradeSelection, PlywoodGradeMerit


def top(panel_scored):
    return sorted(panel_scored, key=lambda panel_entry: (-panel_entry[0], panel_entry[1].key))


def panel_unique_matches(panel_matches):
    lookup = {}
    for panel_match in panel_matches:
        previous = lookup.get(panel_match.key)
        if previous is None or panel_match.panel_score > previous.panel_score:
            lookup[panel_match.key] = panel_match
    return list(lookup.values())


def quality(panel_match):
    relevant = PlywoodGradeMerit.of(panel_match)
    return (relevant.relevance / (1 + relevant.relevance), relevant.situation,
            math.log1p(relevant.available) / 7)


def scaled(panel_score, panel_match):
    return panel_match.enrich(verify_priority_score=round(panel_score, 8))


def label(plywood_grade, key, default):
    raw = plywood_grade.get(key, default)
    return raw if isinstance(raw, str) and raw.strip() else default


def validate_panel_score(panel_match):
    if isinstance(panel_match.panel_score, bool) or not isinstance(panel_match.panel_score, (int, float)) or not math.isfinite(panel_match.panel_score) or panel_match.panel_score < 0:
        return 'invalid-relevance'
    strength = panel_match.panel_signals.get('verify_observed_value')
    if isinstance(strength, bool) or not isinstance(strength, (int, float)) or not math.isfinite(strength):
        return 'unusable-context-value'
    return None


def tie_policy(panel_query, panel_rules):
    preference = panel_query.yard_order_profile.options.get('tie_priority', 'stable-id')
    if preference not in ('stable-id', 'freshest'):
        raise Rejected('invalid-tie-priority', 'tie_priority must specify stable-id or freshest')
    return preference


def panel_relevance_floor(panel_query, panel_rules):
    if 'minimum_relevance' not in panel_query.yard_order_profile.options:
        return 0.0
    return finite(panel_query.yard_order_profile.options['minimum_relevance'], 'minimum_relevance', 0, 1_000_000)


def expense(plywood_grade, units, panel_rules):
    fixed = finite(plywood_grade.get('fixed_fee'), 'fixed_fee', 0, 100_000)
    variable = finite(plywood_grade.get('usage_fee', 0), 'usage_fee', 0, 1000)
    return float(Decimal(str(fixed)) + Decimal(str(variable)) * Decimal(str(units)))


def dominates(left, right):
    x, y = left.panel_signals, right.panel_signals
    prefer = x['expense'] <= y['expense'] and x['commitment'] <= y['commitment']
    return prefer and (x['expense'] < y['expense'] or x['commitment'] < y['commitment'])


def select_panel_matches(panel_matches, panel_query, panel_rules, panel_routing, limit):
    maximum = finite(panel_query.yard_order_profile.options.get('budget_limit', 100_000), 'budget_limit', 0, 1_000_000_000)
    sheets = integer(panel_query.yard_order_profile.options.get('sheets', 1), 'sheets', 1, 2000)
    costs, omissions = [], Counter()
    for panel in panel_matches:
        try:
            price = expense(panel.plywood_grade, sheets, panel_rules)
            moisture = finite(panel.plywood_grade.get('moisture_pct'), 'moisture_pct', 0, 30)
            stiffness = finite(panel.plywood_grade.get('bend_grade_mpa'), 'bend_grade_mpa', 0, 80)
        except Rejected:
            omissions['lot-cost-or-strength-invalid'] += 1
            continue
        if price > maximum or moisture > 16:
            omissions['lot-budget-or-moisture'] += 1
            continue
        costs.append(panel.enrich(expense=price, moisture=moisture, stiffness=stiffness))
    panel_preferred = []
    for panel in costs:
        field = panel.panel_signals
        alternatives = [x.panel_signals for x in costs if x.key != panel.key]
        lower = sum(item['expense'] < field['expense'] and item['moisture'] <= field['moisture']
                    and item['stiffness'] >= field['stiffness'] for item in alternatives)
        certainty = panel.panel_signals['verify_observed_value']
        panel_score = certainty * 4 + field['stiffness'] / 12 - field['expense'] / max(1, sheets) - lower
        panel_preferred.append((panel_score, panel))
    return PlywoodGradeSelection(tuple(scaled(panel_score, panel) for panel_score, panel in top(panel_preferred)[:limit]), dict(omissions), ('cost-moisture-certified-grade',), panel_routing)


def plan_cut_priority(panel_match, panel_query, panel_rules):
    panel_recorded = panel_match.panel_signals.get('moisture_margin_pct')
    if panel_recorded is None:
        return panel_match
    preference = panel_query.yard_order_profile.options.get('plan_cut_preference')
    if preference is None:
        return panel_match
    wanted = finite(preference, 'plan_cut_preference', 0, 1_000_000)
    direction = -1
    deviation = direction * (panel_recorded - wanted)
    if deviation > 0:
        return panel_match.enrich(panel_outside_preference=True)
    relative = min(1.0, -deviation / max(1, wanted))
    return panel_match.enrich(panel_outside_preference=False,
                      panel_relative_preference=round(relative, 4))



def panel_timing_eligible(panel_record, panel_criteria):
    latest = panel_criteria.yard_order_profile.options.get('panel_computed_after')
    if latest is None:
        return True
    panel_threshold = integer(latest, 'panel_computed_after', panel_minimum=1)
    if panel_threshold > panel_criteria.yard_order_profile.panel_as_of:
        raise Rejected('future-ranking-cutoff', 'ranking freshness cutoff cannot be after the request')
    panel_stamp = panel_record.plywood_grade.get('plan_cut_updated_at')
    if not isinstance(panel_stamp, int):
        return False
    panel_observed = integer(panel_stamp, 'plan_cut_updated_at')
    return panel_threshold <= panel_observed <= panel_criteria.yard_order_profile.panel_as_of


def panel_readiness_threshold(options):
    value = options.get('panel_minimum_clearance')
    if value is None:
        return None
    return finite(value, 'panel_minimum_clearance', 0, 100_000)
