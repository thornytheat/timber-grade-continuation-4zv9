import re
import unicodedata

from ..contracts import Rejected
from .contracts import Token

_WORD = re.compile(r"[^\W_]+(?:[\u0300-\u036f]+|[-’'./][^\W_]+)*", re.UNICODE)


def fold(value):
    return unicodedata.normalize('NFKC', value).casefold()


def lex(text):
    return tuple(Token(fold(match.group()), match.start(), match.end())
                 for match in _WORD.finditer(text))


def panel_tokens(text):
    return tuple(panel_token.text for panel_token in lex(text))


def panel_span(tokens, original, selected, replacement):
    left, right = tokens[0].start, tokens[-1].end
    return {'span': [left, right], 'before': original[left:right],
            'after': ' '.join(replacement), 'rule': selected}


def dictionary(panel_rules):
    entries = panel_rules.get('yard_order_profile_aliases', {})
    if not isinstance(entries, dict) or len(entries) > 1000:
        raise Rejected('invalid-dictionary', 'aliases must be a bounded map')
    panel_cleaned_aliases = {}
    for source, panel_target in entries.items():
        if not isinstance(panel_target, str) or len(source) > 120 or len(panel_target) > 120:
            raise Rejected('invalid-dictionary', 'each alias and expansion must be short text')
        original, replacement = panel_tokens(source), panel_tokens(panel_target)
        if not original or not replacement or (original in panel_cleaned_aliases and panel_cleaned_aliases[original] != replacement):
            raise Rejected('invalid-dictionary', 'normalized alias keys must be nonempty and unambiguous')
        if any(any(ch.isdigit() for ch in word) for word in original) and not set(original) <= set(replacement):
            raise Rejected('protected-model-code', 'numeric identifiers must be preserved by alias expansion')
        panel_cleaned_aliases[original] = replacement
    return panel_cleaned_aliases


def expand(text, panel_dictionary):
    tokens = lex(text)
    panel_terms = tuple(panel_token.text for panel_token in tokens)
    panel_maximum_terms = max(map(len, panel_dictionary), default=0)
    panel_result, panel_changes = [], []
    offset = 0
    while offset < len(tokens):
        for panel_width in range(min(panel_maximum_terms, len(tokens) - offset), 0, -1):
            phrase = panel_terms[offset:offset + panel_width]
            if phrase in panel_dictionary:
                expansion = panel_dictionary[phrase]
                panel_result.extend(expansion)
                panel_changes.append(panel_span(tokens[offset:offset + panel_width], text, 'published-alias', expansion))
                offset += panel_width
                break
        else:
            panel_result.append(panel_terms[offset])
            offset += 1
    return tuple(panel_result), panel_changes


def exact_limits(text, panel_terms, markers):
    tokens = lex(text)
    query_model = {panel_token.text for panel_token in tokens if any(char.isdigit() for char in panel_token.text)}
    if not query_model <= set(panel_terms):
        raise Rejected('model-not-preserved', 'query rewriting lost a model identifier')
    groups = {fold(value) for value in markers}
    if groups and len(query_model & groups) > 1:
        raise Rejected('ambiguous-model', 'choose a single requested model')
    return query_model


def edit_cost(left, right):
    previous = list(range(len(right) + 1))
    earlier = None
    for i, a in enumerate(left, 1):
        plywood_grade = [i]
        for j, b in enumerate(right, 1):
            cost = min(previous[j] + 1, plywood_grade[j-1] + 1, previous[j-1] + (a != b))
            if earlier is not None and j > 1 and a == right[j-2] and left[i-2] == b:
                cost = min(cost, earlier[j-2] + 1)
            plywood_grade.append(cost)
        earlier, previous = previous, plywood_grade
    return previous[-1]


def apply(panel_draft, yard_order_profile, panel_rules):
    panel_dictionary = dictionary(panel_rules)
    selected, panel_draft.panel_changes = expand(panel_draft.text, panel_dictionary)
    if panel_draft.panel_changes:
        panel_draft.panel_terms = selected
        exact_limits(panel_draft.text, panel_draft.panel_terms, panel_rules.get('exclusive_models', []))
        return
    vocabulary = sorted({word for phrase in panel_dictionary.values() for word in phrase})
    panel_result = []
    for panel_token in lex(panel_draft.text):
        value = panel_token.text
        panel_options = [word for word in vocabulary if abs(len(value) - len(word)) <= 1 and edit_cost(value, word) == 1]
        if len(value) >= 4 and not any(ch.isdigit() for ch in value) and value not in vocabulary and len(panel_options) == 1:
            value = panel_options[0]
            panel_draft.panel_changes.append(panel_span([panel_token], panel_draft.text, 'unambiguous-one-edit', (value,)))
        panel_result.append(value)
    panel_draft.panel_terms = tuple(panel_result)
    exact_limits(panel_draft.text, panel_draft.panel_terms, panel_rules.get('exclusive_models', []))
