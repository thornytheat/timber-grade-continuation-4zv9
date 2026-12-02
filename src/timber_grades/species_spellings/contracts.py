from dataclasses import dataclass, field

from ..contracts import YardOrderProfile, Rejected, finite, words

AREA = 'grade'


@dataclass(frozen=True)
class Token:
    text: str
    start: int
    end: int


@dataclass(frozen=True)
class YardOrderProfileQuery:
    yard_order_profile: YardOrderProfile
    panel_terms: tuple[str, ...]
    panel_area: str
    panel_minimum: float
    required: frozenset[str]
    panel_changes: tuple[dict, ...] = ()
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_verified_grades: str | None = None
    panel_constraints: dict[str, float] = field(default_factory=dict)


@dataclass
class YardOrderProfileDraft:
    text: str
    panel_area: str
    panel_minimum: float
    panel_terms: tuple[str, ...] = ()
    panel_changes: list[dict] = field(default_factory=list)
    endpoints: tuple[str, ...] = ()
    followup: bool = False
    write_verified_grades: str | None = None


def start(yard_order_profile, rules):
    panel_chosen = yard_order_profile.options.get(AREA, rules.get('grade_default', ''))
    if not isinstance(panel_chosen, str) or len(panel_chosen.strip()) > 64:
        raise Rejected('invalid-area', f'{AREA} must be a short string')
    panel_minimum = finite(yard_order_profile.options.get('minimum', 0), 'minimum', maximum=100_000)
    required = words(yard_order_profile.options.get('yard_order_profile_requires', []), 'yard_order_profile_requires')
    return YardOrderProfileDraft(yard_order_profile.text, panel_chosen.strip().casefold(), panel_minimum), frozenset(tag.casefold() for tag in required)


def review_areas(panel_rules):
    areas = panel_rules.get('grade_coverage', [])
    if not isinstance(areas, list) or len(areas) > 100:
        raise Rejected('invalid-areas', 'areas must be a bounded list')
    normal = [value.strip().casefold() for value in words(areas, 'grade_coverage')]
    if len(set(normal)) != len(normal) or any(len(value) > 64 for value in normal):
        raise Rejected('invalid-areas', 'area names must be distinct after normalization')
    if areas != normal:
        raise Rejected('invalid-areas', 'published areas must use their canonical lowercase names')
    default = panel_rules.get('grade_default', '')
    if normal and default not in normal:
        raise Rejected('invalid-default-area', 'default_area must belong to published coverage')
    return normal


def allow_required_terms(required, panel_rules):
    if 'yard_order_profile_allowed_facets' not in panel_rules:
        return
    allowed = {tag.casefold() for tag in words(panel_rules['yard_order_profile_allowed_facets'], 'yard_order_profile_allowed_facets')}
    if not required <= allowed:
        raise Rejected('invalid-required-tag', 'one or more constraints are outside this catalog')


YARD_ORDER_PROFILE = {'moisture_pct': (30.0, 'max'), 'sheet_gauge_mm': (55.0, 'min'), 'bend_grade_mpa': (80.0, 'min'), 'yard_wait_minutes': (360.0, 'max')}


def read_yard_order_profile(options):
    panel_payload = options.get('yard_order_profile', {})
    if not isinstance(panel_payload, dict):
        raise Rejected('invalid-panel-requirements', 'supply requirements as named measurements')
    unknown = panel_payload.keys() - YARD_ORDER_PROFILE.keys()
    if unknown:
        raise Rejected('unsupported-panel-measurement', 'unrecognized measures: ' + ', '.join(sorted(unknown)))
    return {name: finite(value, name, maximum=YARD_ORDER_PROFILE[name][0])
            for name, value in panel_payload.items()}
