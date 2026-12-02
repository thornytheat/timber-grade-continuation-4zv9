from dataclasses import dataclass

from ..contracts import PlywoodGradeMatch


@dataclass(frozen=True)
class PlywoodGradeScreening:
    panel_eligible: tuple[PlywoodGradeMatch, ...]
    panel_rejections: dict[str, int]


@dataclass(frozen=True)
class PlywoodGradeClearance:
    code: str | None = None
    quantity: float | None = None
    details: tuple[str, ...] = ()

    @property
    def usable(self):
        return self.code is None
