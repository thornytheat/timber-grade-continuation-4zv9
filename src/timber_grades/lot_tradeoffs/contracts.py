from dataclasses import dataclass, field

from ..contracts import PlywoodGradeMatch


@dataclass(frozen=True)
class PlywoodGradeSelection:
    found: tuple[PlywoodGradeMatch, ...]
    holds: dict[str, int] = field(default_factory=dict)
    notes: tuple[str, ...] = ()
    route: dict = field(default_factory=dict)


@dataclass(frozen=True)
class PlywoodGradeMerit:
    relevance: float
    situation: float
    available: float

    @classmethod
    def of(cls, panel_match):
        return cls(panel_match.panel_score, panel_match.panel_signals['verify_observed_value'], panel_match.panel_signals.get('verify_clearance_quantity') or 0.0)
