from ..contracts import Rejected, decode, encode, identifier, integer, object_value
from .contracts import PlywoodGradeAmendment, panel_fingerprint
from .index_storage import ChainDB, update_plywood_grade_records, load_panel_release, load_panel_policy, latest_panel_release


def replay_command(db, key, panel_payload):
    panel_stored = db.execute('SELECT content,event FROM applied WHERE operation=?', (key,)).fetchone()
    if panel_stored is not None:
        if panel_stored[0] != panel_payload:
            raise Rejected('operation-id-in-use', 'The publication token cannot be reused for another command', 409)
        return decode(panel_stored[1])
    return None


def branch_panel_release(db, current_panel, parent, command, panel_token, metadata, rules):
    panel_release = current_panel + 1
    db.execute('INSERT INTO releases VALUES (?,?,?)', (panel_release, parent, encode(rules)))
    report = {'revision': panel_release, 'parent': parent, **metadata}
    db.execute('INSERT INTO applied VALUES (?,?,?)', (panel_token, command, encode(report)))
    return report


def check_panel_base(db, panel_observed):
    current_panel = latest_panel_release(db)
    if panel_observed != current_panel:
        raise Rejected('stale-base', f'Compare against publication {current_panel} before updating', 409)
    return current_panel


class PlywoodGradeRegister:
    def __init__(self, path, panel_tokenizer, *, retire_plywood_grade_withdrawals=False, validate=None):
        self.chain = ChainDB(path)
        self.compile_terms = panel_tokenizer
        self.permanent = retire_plywood_grade_withdrawals
        self.validate = validate

    def current_panel(self):
        with self.chain.open_panel_transaction() as store:
            return latest_panel_release(store)

    def panel_snapshot(self, panel_edition_id=None):
        with self.chain.open_panel_transaction() as store:
            latest = latest_panel_release(store)
            panel_requested = latest if panel_edition_id is None else panel_edition_id
            return load_panel_release(store, panel_requested, latest)

    def publish(self, panel_request_body):
        panel_entry = PlywoodGradeAmendment.from_body(panel_request_body)
        command = panel_fingerprint(['append-delta', panel_request_body])
        with self.chain.open_panel_transaction(append=True) as store:
            replayed = replay_command(store, panel_entry.operation_id, command)
            if replayed is not None:
                return replayed
            current_panel = check_panel_base(store, panel_entry.panel_version)
            for entity in panel_entry.upserts:
                if store.execute('SELECT blocked_at FROM blocked_objects WHERE object_key=?', (entity['id'],)).fetchone():
                    raise Rejected('record-revoked', 'The identifier was permanently withdrawn', 409)
            effective = load_panel_policy(store, current_panel) | panel_entry.panel_rules
            if self.validate is not None:
                self.validate(effective)
            removed = panel_entry.withdrawals + panel_entry.revocations
            panel_blocked = removed if self.permanent else panel_entry.revocations
            metrics = {'upserted': len(panel_entry.upserts), 'withdrawn': len(panel_entry.withdrawals), 'retired': len(panel_blocked)}
            panel_record = branch_panel_release(store, current_panel, current_panel, command, panel_entry.operation_id, metrics, effective)
            update_plywood_grade_records(store, panel_record['revision'], panel_entry.upserts, removed, panel_blocked, self.compile_terms)
            return panel_record

    def rollback(self, panel_request_body):
        transfer = object_value(panel_request_body, 'rollback')
        if transfer.keys() != {'base', 'operation_id', 'to'}:
            raise Rejected('invalid-rollback', 'Select a target revision and supply the source revision')
        panel_token = identifier(transfer['operation_id'], 'operation_id')
        panel_requested = integer(transfer['to'], 'to', 1)
        base = integer(transfer['base'], 'base')
        command = panel_fingerprint(['switch-ancestor', panel_request_body])
        with self.chain.open_panel_transaction(append=True) as store:
            already = replay_command(store, panel_token, command)
            if already is not None:
                return already
            panel_head = check_panel_base(store, base)
            if panel_requested >= panel_head:
                raise Rejected('invalid-rollback', 'A revision can only be restored from an earlier publication')
            return branch_panel_release(store, panel_head, panel_requested, command, panel_token, {'rollback_from': panel_head}, load_panel_policy(store, panel_requested))

    def decide(self, yard_order_profile, panel_request_body, evaluate_panel):
        panel_payload = panel_fingerprint(panel_request_body)
        reader = yard_order_profile.actor.owner_key
        with self.chain.open_panel_transaction(append=True) as store:
            panel_head = latest_panel_release(store)
            if not panel_head:
                raise Rejected('catalog-empty', 'No changes have been published yet', 503)
            panel_version = panel_head if yard_order_profile.panel_edition_id is None else yard_order_profile.panel_edition_id
            former = store.execute('SELECT principal,content,evaluated_head,statement FROM issued WHERE request=?',
                                   (yard_order_profile.panel_token,)).fetchone()
            if former is not None:
                if former[:3] != (reader, panel_payload, panel_head):
                    raise Rejected('decision-id-in-use', 'The prior decision has different inputs or a different head', 409)
                return decode(former[3])
            parent = None
            if yard_order_profile.previous is not None:
                previous = store.execute('SELECT principal,statement FROM issued WHERE request=?',
                                         (yard_order_profile.previous,)).fetchone()
                if previous is None:
                    raise Rejected('unknown-receipt', 'The previous receipt does not exist in this ledger', 404)
                if previous[0] != reader:
                    raise Rejected('continuation-denied', 'A receipt can only be continued by the purchasing account that issued it', 403)
                parent = decode(previous[1])
            statement = evaluate_panel(load_panel_release(store, panel_version, panel_head), None, parent)
            store.execute('INSERT INTO issued VALUES (?,?,?,?,?)', (yard_order_profile.panel_token, reader, panel_payload, panel_head, encode(statement)))
        return statement
