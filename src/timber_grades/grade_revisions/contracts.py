from dataclasses import dataclass
from hashlib import sha256

from ..contracts import Rejected, encode, identifier, integer, object_value, words


@dataclass(frozen=True)
class PlywoodGradeAmendment:
    panel_version: int
    operation_id: str
    upserts: tuple[dict, ...]
    withdrawals: tuple[str, ...]
    revocations: tuple[str, ...]
    panel_rules: dict

    @classmethod
    def from_body(cls, panel_request_body):
        panel_request_body = object_value(panel_request_body, 'publication')
        unknown = panel_request_body.keys() - {'base', 'operation_id', 'upsert', 'remove', 'ban', 'settings'}
        if unknown:
            raise Rejected('unknown-fields', 'unsupported publication fields: ' + ', '.join(sorted(unknown)))
        plywood_grade_records = panel_request_body.get('upsert', [])
        if not isinstance(plywood_grade_records, list) or len(plywood_grade_records) > 3000:
            raise Rejected('invalid-rows', 'upsert must be a list of at most 3000 records')
        if any(not isinstance(plywood_grade, dict) for plywood_grade in plywood_grade_records):
            raise Rejected('invalid-rows', 'each row must be an object')
        panel_options = tuple(identifier(plywood_grade.get('id'), 'id') for plywood_grade in plywood_grade_records)
        withdrawn = tuple(identifier(key, 'remove') for key in words(panel_request_body.get('remove', []), 'remove'))
        banned = tuple(identifier(key, 'ban') for key in words(panel_request_body.get('ban', []), 'ban'))
        all_ids = (*panel_options, *withdrawn, *banned)
        if len(all_ids) != len(set(all_ids)):
            raise Rejected('overlapping-publication', 'an identifier may appear only once in an amendment')
        panel_rules = object_value(panel_request_body.get('settings', {}), 'settings')
        if not all_ids and not panel_rules:
            raise Rejected('empty-publication', 'an amendment requires at least one change')
        if any(key.startswith('_') for key in panel_rules):
            raise Rejected('invalid-settings', 'internal settings are reserved')
        for plywood_grade in plywood_grade_records:
            if any(key.startswith('_') for key in plywood_grade):
                raise Rejected('invalid-rows', 'internal row fields are reserved')
        return cls(integer(panel_request_body.get('base'), 'base'), identifier(panel_request_body.get('operation_id'), 'operation_id'),
                   tuple(plywood_grade_records), withdrawn, banned, panel_rules)


def panel_fingerprint(value):
    return sha256(encode(value).encode()).hexdigest()
