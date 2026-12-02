from base64 import urlsafe_b64decode, urlsafe_b64encode
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from hashlib import sha256
import json

from ..contracts import Rejected, encode
from .contracts import VerifiedGrades, SUBJECT_FIELD


def title_row(item):
    return {SUBJECT_FIELD: item.key, 'grade_caption': item.plywood_grade['grade_caption'], 'row_version': item.plywood_grade['_revision'],
            'recall_channels': list(item.panel_channels), 'order_score': item.panel_signals['verify_priority_score']}


def cash(value):
    return str(Decimal(str(value)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def reconcile_reasons(panel_options, screened, panel_context, panel_selection):
    panel_rejections = Counter(screened.panel_rejections)
    panel_rejections.update(panel_context.held)
    panel_rejections.update(panel_selection.holds)
    if panel_options.malformed:
        panel_rejections['unindexable-label'] += panel_options.malformed
    return dict(sorted(panel_rejections.items()))


def panel_proof_marker(panel_match):
    return { 'context': panel_match.panel_signals['verify_observation_mode'], 'checks': list(panel_match.panel_signals.get('checks', ())) }


def handoff_note(panel_edition, panel_query, items, panel_rejections):
    messages = panel_edition.panel_rules.get('verify_handoff_directory', {})
    if not isinstance(messages, dict):
        raise Rejected('invalid-handoff-rules', 'handoff_messages must be an object')
    if items:
        return None
    action = None
    if panel_query.write_verified_grades in messages:
        action = messages[panel_query.write_verified_grades]
    else:
        for code, _ in Counter(panel_rejections).most_common():
            if code in messages:
                action = messages[code]
                break
    if action is None:
        action = messages.get('default')
    if action is None:
        return None
    if not isinstance(action, dict) or set(action) != {'team', 'action'} or any(
        not isinstance(value, str) or not 0 < len(value) < 200 for value in action.values()
    ):
        raise Rejected('invalid-handoff-rules', 'a handoff requires a team and action')
    return action


def panel_cursor_scope(panel_query, panel_edition):
    yard_order_profile = panel_query.yard_order_profile
    options = {key: value for key, value in yard_order_profile.options.items() if key != 'page'}
    return sha256(encode([panel_edition.panel_edition_id, panel_edition.panel_head_version, yard_order_profile.panel_as_of, yard_order_profile.actor.owner_key, panel_query.panel_terms,
                         panel_query.panel_area, yard_order_profile.limit, options]).encode()).hexdigest()[:24]


def next_key(key, scope):
    return urlsafe_b64encode(encode([key, scope]).encode()).decode().rstrip('=')


def panel_page_offset(panel_matches, cursor, scope):
    if cursor is None:
        return 0
    if not isinstance(cursor, str) or not 5 <= len(cursor) <= 260:
        raise Rejected('invalid-cursor', 'cursor must be the token returned by a matching list')
    try:
        decoded = json.loads(urlsafe_b64decode(cursor + '=' * (-len(cursor) % 4)))
    except (ValueError, UnicodeDecodeError) as exc:
        raise Rejected('invalid-cursor', 'cursor is malformed') from exc
    if not isinstance(decoded, list) or len(decoded) != 2 or decoded[1] != scope:
        raise Rejected('stale-cursor', 'cursor belongs to a different query or publication', 409)
    for pos, plywood_grade in enumerate(panel_matches):
        if plywood_grade.key == decoded[0]:
            return pos + 1
    raise Rejected('stale-cursor', 'cursor no longer refers to an ordered result', 409)


def format_verified_grades(panel_selection, panel_query, panel_edition):
    results = panel_selection.found
    scope = panel_cursor_scope(panel_query, panel_edition)
    start = panel_page_offset(results, panel_query.yard_order_profile.options.get('page'), scope)
    panel_window = results[start:start + panel_query.yard_order_profile.limit]
    lookup_panel_release = []
    for item in panel_window:
        deadline = min(item.plywood_grade['plywood_grade_live_until'], item.panel_signals.get('expires', item.plywood_grade['plywood_grade_live_until']))
        panel_response = title_row(item) | panel_proof_marker(item) | {'available_until': deadline, 'area': item.plywood_grade['area']}
        if 'mill_stamp' in item.plywood_grade:
            panel_response['reference'] = item.plywood_grade['mill_stamp']
        if 'distance' in item.panel_signals:
            panel_response['walk_m'] = item.panel_signals['distance']
        lookup_panel_release.append(panel_response)
    panel_token = next_key(panel_window[-1].key, scope) if panel_window and start + len(panel_window) < len(results) else None
    return VerifiedGrades(lookup_panel_release, {'next_page': panel_token, 'ordered_total': len(results)})


def document_panel_evidence(records, selected):
    decisions = {panel_match.key: panel_match for panel_match in selected}
    for item in records:
        handle = item[SUBJECT_FIELD]
        panel_verified = decisions.get(handle)
        if panel_verified is None:
            raise Rejected('unknown-panel-decision', 'a receipt refers to a record outside the selected set', 500)
        lineage = panel_verified.panel_signals.get('plywood_grade_evidence', [])
        value = panel_verified.panel_signals.get('moisture_margin_pct')
        if value is None:
            continue
        panel_version = panel_verified.panel_signals['verify_rules_release']
        item['panel_context'] = {
            'moisture_margin_pct': value, 'unit': panel_verified.panel_signals['verify_measure_unit'],
            'rules_revision': panel_version, 'source_observations': lineage,
        }


def plan_cut_report(panel_docket, panel_selection, panel_query, panel_edition):
    selected = {panel_match.key: panel_match for panel_match in panel_selection.found}
    verifications = {}
    for suggestion in panel_docket.items:
        panel = selected[suggestion[SUBJECT_FIELD]]
        grade = panel.plywood_grade['profiles']
        verifications[panel.key] = {'class': grade, 'verified_moisture_pct': panel.panel_signals['moisture'],
                                    'lot_cost': cash(panel.panel_signals['expense']), 'bending_grade_mpa': panel.panel_signals['stiffness']}
    maximum = max((float(item['bending_grade_mpa']) for item in verifications.values()), default=None)
    return {'lot_verifications': verifications, 'greatest_grade_mpa': maximum, 'requested_grade': panel_query.panel_area}



def panel_release_consistency(items, panel_edition_id):
    superseded = []
    for item in items:
        updated = item['row_version']
        if updated > panel_edition_id:
            raise Rejected('future-receipt-row', 'a result cannot refer to a row from a future publication', 500)
        if updated < panel_edition_id:
            superseded.append(item[SUBJECT_FIELD])
    return {'unchanged_panel_keys': sorted(superseded), 'last_rule_release': panel_edition_id}
