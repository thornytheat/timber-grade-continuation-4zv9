
from ..contracts import PlywoodGradeMatch, Rejected, finite, words
from .contracts import panel_terms


def cap(rules):
    value = rules.get('recall_limit', 100)
    if type(value) is not int or not 1 <= value <= 300:
        raise Rejected('invalid-recall-limit', 'recall_limit must be between 1 and 300')
    return value


def ordered(values):
    return sorted(values, key=lambda panel_option: (-panel_option.panel_score, panel_option.key))


def minimum_coverage(size, rules):
    ratio = finite(rules.get('minimum_coverage', 0.45), 'minimum_coverage', 0.01, 1.0)
    return max(1, int(size * ratio + 0.99999999))


def panel_phrase_exclusions(panel_query, candidate_words):
    raw = panel_query.yard_order_profile.options.get('exclude_terms', [])
    panel_blocked = {word for phrase in words(raw, 'exclude_terms') for word in panel_terms(phrase)}
    return bool(panel_blocked & set(candidate_words))


def find_plywood_grades(panel_query, panel_index, panel_rules):
    panel_query_value = set(panel_query.panel_terms)
    panel_floor = minimum_coverage(len(panel_query_value), panel_rules)
    panel_matches_in_scope = []
    for key, panel_record in panel_index.plywood_grade_records.items():
        if panel_phrase_exclusions(panel_query, panel_terms(panel_record['grade_caption'])):
            continue
        title = panel_terms(panel_record['grade_caption'])
        fields = panel_record.get('plywood_grade_terms', [])
        descriptors = (panel_terms(' '.join(value for value in fields if isinstance(value, str)))
                       if isinstance(fields, list) else ())
        exact = set(title) & panel_query_value
        supplementary = set(descriptors) & panel_query_value
        if len(exact | supplementary) < panel_floor:
            continue
        codes = [word for word in panel_query_value if any(character.isdigit() for character in word)]
        if codes and not set(codes) <= exact | supplementary:
            continue
        if panel_query.yard_order_profile.options.get('exact_phrase') is True and not any(
            title[i:i + len(panel_query.panel_terms)] == panel_query.panel_terms for i in range(len(title))
        ):
            continue
        route = panel_record.get('channel', '')
        if isinstance(route, str) and route.casefold() in panel_query_value:
            sources = ('structured', 'channel')
        else:
            sources = ('structured',)
        phrase = any(title[start:start + len(panel_query.panel_terms)] == panel_query.panel_terms for start in range(len(title)))
        panel_score = (3 * len(exact) + len(supplementary - exact) + 2 * phrase) / (1 + len(title) ** 0.5)
        panel_matches_in_scope.append(PlywoodGradeMatch(panel_record, panel_score, sources))
    return ordered(panel_matches_in_scope)


def plywood_grade_sources(plywood_grade_records, request, rules):
    choices = request.options.get('ply_class_filter', [])
    if not isinstance(choices, list) or any(not isinstance(value, str) for value in choices):
        raise Rejected('invalid-panel-origin', 'origin selection must be a list of codes')
    stations = rules.get('plan_cut_stations', [])
    permitted = rules.get('plan_cut_sources', [])
    if not isinstance(stations, list) or not isinstance(permitted, list):
        raise Rejected('invalid-panel-provenance', 'publication must register its sources')
    if choices and not set(choices) <= set(stations):
        raise Rejected('unregistered-panel-origin', 'the selected origin is outside current coverage')
    if not choices and not permitted:
        return plywood_grade_records
    return tuple(item for item in plywood_grade_records
                 if (not choices or item.get('ply_class') in choices)
                 and (not permitted or item.get('mill_lot') in permitted))



def panel_field_presence(records, input):
    panel_requested = input.options.get('panel_required_fields', [])
    if not isinstance(panel_requested, list) or len(panel_requested) > 8 or any(not isinstance(key, str) for key in panel_requested):
        raise Rejected('invalid-required-fields', 'required_fields needs up to eight names')
    required = frozenset(panel_requested)
    if not required:
        return records
    supported = frozenset(('moisture_pct', 'sheet_gauge_mm', 'bend_grade_mpa', 'yard_wait_minutes'))
    if not required <= supported:
        raise Rejected('invalid-required-fields', 'only known operational fields can be required')
    return tuple(plywood_grade for plywood_grade in records if all(plywood_grade.get(key) is not None for key in required))
