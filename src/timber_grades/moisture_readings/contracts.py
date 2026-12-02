from dataclasses import dataclass, field

from ..contracts import PlywoodGradeMatch


@dataclass(frozen=True)
class PlywoodGradeContext:
    panel_matches: tuple[PlywoodGradeMatch, ...]
    held: dict[str, int]
    panel_decision: dict = field(default_factory=dict)


@dataclass(frozen=True)
class PlywoodGradeReading:
    value: float
    observed_at: int
    panel_version: int
    marker: str


@dataclass(frozen=True)
class PlywoodGradeHold:
    code: str
