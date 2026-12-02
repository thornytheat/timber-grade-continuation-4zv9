from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys

from .contracts import PlywoodGradeReader, decode, Rejected
from .portal import PANEL_EXPOSURE_ENABLED, PlywoodGradeDesk, TITLE
from .server import make_server, routes

SAMPLE = 'sample_data/field_catalog.json'
DEFAULT_DIR = 'var/catalog.sqlite'


def demo(name):
    path = Path(name)
    panel_payload = decode(path.read_text(encoding='utf-8'))
    actor = PlywoodGradeReader(subject='walkthrough', roles=tuple(panel_payload['demo_roles']))
    with TemporaryDirectory() as folder:
        desk = PlywoodGradeDesk(Path(folder) / DEFAULT_DIR.rsplit('/', 1)[-1])
        origin = desk.seed(path)
        prior_panel_receipt = desk.search(panel_payload['request'] | {'request_id': 'try-before'}, actor)
        updated = desk.panel_registry.publish(panel_payload['incident'])
        during = desk.search(panel_payload['request'] | {'request_id': 'try-during'}, actor)
        restore = desk.panel_registry.rollback(dict(base=updated['revision'], to=origin['revision'], operation_id='demo-restore'))
        after = desk.search(panel_payload['request'] | {'request_id': 'try-after'}, actor)
    return dict(panel_initial=origin, normal=prior_panel_receipt, incident=updated, degraded=during, rollback=restore, recovered=after)


def application(parser):
    parser.add_argument('--db', default=DEFAULT_DIR)
    parser.add_argument('--subject', default='local-reader')
    parser.add_argument('--role', action='append', default=[])
    commands = parser.add_subparsers(required=True, dest='command')
    for name, callback in {'demo': lambda args: demo(args.sample), 'seed': lambda args: PlywoodGradeDesk(args.db).seed(args.sample)}.items():
        command = commands.add_parser(name)
        command.add_argument('--sample', default=SAMPLE)
        command.set_defaults(handle=callback)
    endpoints = {'health': lambda args: PlywoodGradeDesk(args.db).health(), 'routes': lambda args: routes()}
    for name, callback in endpoints.items():
        commands.add_parser(name).set_defaults(handle=callback)
    for name in ('request', 'publish', 'rollback', 'exposure'):
        if name == 'exposure' and not PANEL_EXPOSURE_ENABLED:
            continue
        command = commands.add_parser(name)
        command.add_argument('input')
        command.set_defaults(handle=document)
    listen = commands.add_parser('serve')
    listen.add_argument('--host', default='127.0.0.1')
    listen.add_argument('--port', type=int, default=8080)
    listen.add_argument('--seed')
    listen.set_defaults(handle=service)


def document(args):
    text = sys.stdin.read() if args.input == '-' else Path(args.input).read_text(encoding='utf-8')
    instructions = decode(text)
    app = PlywoodGradeDesk(args.db)
    if args.command == 'request':
        local = PlywoodGradeReader(args.subject, tuple(args.role) or ('public',))
        return app.search(instructions, local)
    actions = {'publish': app.panel_registry.publish, 'rollback': app.panel_registry.rollback}
    if args.command == 'exposure':
        return app.panel_registry.exposure(instructions)
    return actions[args.command](instructions)


def service(args):
    portal = PlywoodGradeDesk(args.db)
    if args.seed is not None and not portal.health()['release']:
        portal.seed(args.seed)
    with make_server(portal, host=args.host, port=args.port) as http:
        print(f'listening at {args.host}:{http.server_port}', flush=True)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            return


def main():
    parser = ArgumentParser(description=TITLE)
    application(parser)
    args = parser.parse_args()
    try:
        report = args.handle(args)
        if report is not None:
            json.dump(report, sys.stdout, ensure_ascii=False, indent=2, allow_nan=False)
            print()
    except (Rejected, OSError, ValueError) as failure:
        json.dump(dict(error=getattr(failure, 'code', 'local-input-error'), message=str(failure)), sys.stderr, ensure_ascii=False)
        print(file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
