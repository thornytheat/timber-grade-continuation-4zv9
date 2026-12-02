from hashlib import sha256

from ..contracts import encode
from .contracts import VerifiedGradesCounts, FALLBACK, READY, SUBJECT_FIELD, verify_panel_items
from .receipt import panel_release_consistency, format_verified_grades, plan_cut_report, document_panel_evidence, handoff_note, reconcile_reasons


def write_verified_grades(panel_edition, panel_query, panel_options, screened, panel_context, panel_selection, resume=False):
    panel_docket = format_verified_grades(panel_selection, panel_query, panel_edition)
    verify_panel_items(panel_docket.items, SUBJECT_FIELD)
    document_panel_evidence(panel_docket.items, panel_selection.found)
    panel_counts = VerifiedGradesCounts(panel_options.indexed, len(panel_options.panel_matches), len(screened.panel_eligible),
                      len(panel_context.panel_matches), len(panel_docket.items))
    panel_extra = dict(panel_docket.extra)
    if resume:
        # 续查只沿 previous 键集链翻页，不再发放会随目录失效的位置游标。
        panel_extra['next_page'] = None
    panel_response = {'state': READY if panel_docket.items else FALLBACK, 'items': panel_docket.items,
                'release': panel_edition.panel_edition_id, 'live_release': panel_edition.panel_head_version, 'at': panel_query.yard_order_profile.panel_as_of,
                'request_id': panel_query.yard_order_profile.panel_token, 'matched_terms': list(panel_query.panel_terms), 'rewrites': list(panel_query.panel_changes),
                'panel_processing_counts': panel_counts.as_dict(), 'reasons': reconcile_reasons(panel_options, screened, panel_context, panel_selection),
                'notes': list(panel_selection.notes)} | panel_extra | plan_cut_report(panel_docket, panel_selection, panel_query, panel_edition)
    if panel_query.write_verified_grades:
        panel_response['notes'].append(panel_query.write_verified_grades)
    if not panel_docket.items and not panel_response['reasons'] and not panel_query.write_verified_grades:
        panel_response['reasons']['no-match'] = 1
    action = handoff_note(panel_edition, panel_query, panel_docket.items, panel_response['reasons'])
    if action:
        panel_response['handoff'] = action
    panel_response.update(panel_release_consistency(panel_docket.items, panel_edition.panel_edition_id))
    panel_receipt_body = {field: value for field, value in panel_response.items() if field != 'request_id'}
    panel_response['receipt'] = sha256(encode(panel_receipt_body).encode()).hexdigest()[:24]
    return panel_response
