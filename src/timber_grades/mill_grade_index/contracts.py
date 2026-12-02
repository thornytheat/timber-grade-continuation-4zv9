from dataclasses import dataclass
from collections import Counter
import math
import re
import unicodedata

from ..contracts import PlywoodGradeMatch, Rejected

INDEXABLE = ('grade_caption', 'plywood_grade_terms', 'plywood_grade_facets', 'text', 'channel')


def panel_terms(text):
    panel_tokens = unicodedata.normalize('NFKC', text).casefold()
    return tuple(re.findall(r"[^\W_]+(?:[-’'./][^\W_]+)*", panel_tokens))


def index_plywood_grade(raw):
    counter = Counter()
    for field in INDEXABLE:
        value = raw.get(field, '')
        if isinstance(value, str) and len(value) <= 16_000:
            counter.update(panel_terms(value))
        elif isinstance(value, list) and len(value) <= 100:
            for phrase in value:
                if isinstance(phrase, str) and len(phrase) <= 240:
                    counter.update(panel_terms(phrase))
    return counter


@dataclass(frozen=True)
class PlywoodGradeRecall:
    panel_matches: tuple[PlywoodGradeMatch, ...]
    indexed: int
    malformed: int


@dataclass(frozen=True)
class PlywoodGradeIndex:
    plywood_grade_records: dict[str, dict]
    panel_terms: dict[str, dict[str, int]]
    lengths: dict[str, int]
    bad: int

    @classmethod
    def panel_scope(cls, plywood_grade_records, postings):
        valid = {plywood_grade['id']: plywood_grade for plywood_grade in plywood_grade_records if isinstance(plywood_grade.get('grade_caption'), str) and plywood_grade['grade_caption'].strip()}
        masked = {}
        lengths = dict.fromkeys(valid, 0)
        for word, frequency in postings.items():
            panel_visible = {key: count for key, count in frequency.items() if key in valid}
            if panel_visible:
                masked[word] = panel_visible
                for key, count in panel_visible.items():
                    lengths[key] += count
        return cls(valid, masked, lengths, len(plywood_grade_records) - len(valid))


def permitted_sources(plywood_grade_records, panel_criteria, panel_rules):
    panel_requested = panel_criteria.yard_order_profile.options.get('plywood_grade_sources')
    known = panel_rules.get('plywood_grade_sources')
    if known is not None and (not isinstance(known, list) or any(not isinstance(value, str) for value in known)):
        raise Rejected('invalid-sources', 'published sources must be a list of names')
    if panel_requested is not None and (not isinstance(panel_requested, list) or any(not isinstance(value, str) for value in panel_requested)):
        raise Rejected('invalid-sources', 'sources must be a list of names')
    if panel_requested is not None and known is not None and not set(panel_requested) <= set(known):
        raise Rejected('unregistered-source', 'requested source is outside the catalog')
    if panel_requested is None:
        return plywood_grade_records
    selected = set(panel_requested)
    return tuple(plywood_grade for plywood_grade in plywood_grade_records if plywood_grade.get('plywood_grade_publisher', 'operations') in selected)


def checked_panel_matches(collected):
    seen = set()
    for match in collected:
        if match.key in seen:
            raise Rejected('duplicate-candidate', 'multiple recall results used the same key', 500)
        if not math.isfinite(match.panel_score) or match.panel_score < 0:
            raise Rejected('invalid-candidate-score', 'recall produced an invalid score', 500)
        seen.add(match.key)
        yield match
