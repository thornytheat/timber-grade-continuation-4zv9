"""续查链：按已发批次键集合恢复质检员没查完的采购单。

续查绝不依赖目录里的排序位置：每张已发回执都保存累计的批次键，
续查在当前发布版的完整有序候选上剔除这些键后再按本次 ``limit`` 取窗口。
目录新增的同规格板材会出现在最新排序里并自然补入；被撤下的板材不在
当前版本快照中，续页不可能放行。
"""

from ..contracts import Rejected

CONTINUATION_FIELD = 'continuation'
SEEN_FIELD = 'seen_material_grades'
PREVIOUS_FIELD = 'previous_request'


def resume_seen_keys(prior_panel_receipt):
    """返回续查链上累计已发的批次键；无上游回执时为空集合。"""
    if prior_panel_receipt is None:
        return frozenset()
    block = prior_panel_receipt.get(CONTINUATION_FIELD)
    if not isinstance(block, dict):
        return frozenset()
    seen = block.get(SEEN_FIELD, ())
    if not isinstance(seen, list) or any(not isinstance(key, str) for key in seen):
        raise Rejected('corrupt-receipt', 'The previous receipt does not carry a valid continuation ledger', 500)
    return frozenset(seen)


def resume_skip_pagination(panel_query):
    """位置分页游标与续查链互斥，避免两套翻页语义混用。"""
    if panel_query.yard_order_profile.options.get('page') is not None:
        raise Rejected('continuation-page-conflict',
                       'A continuation request resumes through "previous" and cannot also carry a page cursor', 422)


def continuation_state(yard_order_profile, prior_panel_receipt, statement, seen_keys, remaining_after_window):
    """把本次窗口的批次键并入续查链，生成下一页可携带的续查凭据块。

    ``remaining_after_window`` 是剔除已发键、再去掉本页窗口后仍可订的批次数，
    以当前发布版的有序候选为准，而不是目录里的固定位置。
    """
    issued_now = [item['material_grade'] for item in statement['items']]
    chain = list(resume_seen_keys(prior_panel_receipt))
    for key in issued_now:
        if key not in chain:
            chain.append(key)
    state = {
        PREVIOUS_FIELD: yard_order_profile.panel_token,
        SEEN_FIELD: chain,
        'issued_this_receipt': len(issued_now),
        'remaining_ordered': remaining_after_window,
        'exhausted': remaining_after_window == 0,
    }
    if prior_panel_receipt is not None:
        state['resumed_from'] = prior_panel_receipt.get('request_id')
        state['skipped_seen'] = len(seen_keys)
    return state
