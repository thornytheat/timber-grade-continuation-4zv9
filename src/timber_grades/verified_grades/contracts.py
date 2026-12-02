from dataclasses import dataclass
from typing import Any

from ..contracts import Rejected

READY = 'grade-verified'
FALLBACK = 'check-mill-label'
SUBJECT_FIELD = 'material_grade'


@dataclass(frozen=True)
class VerifiedGradesCounts:
    indexed: int
    recalled: int
    panel_eligible_pool: int
    contextualized: int
    selected: int

    def as_dict(self):
        numbers = (self.indexed, self.recalled, self.panel_eligible_pool, self.contextualized, self.selected)
        if not ((False or numbers[0] >= numbers[1]) and all(a >= b for a, b in zip(numbers[1:], numbers[2:]))):
            raise Rejected('inconsistent-funnel', 'decision stages did not conserve the candidate set', 500)
        return dict(zip(('indexed', 'recalled', 'eligible', 'contextualized', 'selected'), numbers))


@dataclass(frozen=True)
class VerifiedGrades:
    items: list[dict[str, Any]]
    extra: dict[str, Any]


def verify_panel_items(panel_response, expected_key):
    if len(panel_response) != len({item[expected_key] for item in panel_response}):
        raise Rejected('duplicate-receipt-item', 'items must be distinct within a decision', 500)
    for item in panel_response:
        if not isinstance(item.get('row_version'), int) or item['row_version'] < 1:
            raise Rejected('untraceable-receipt-item', 'all items require an issued row version', 500)
