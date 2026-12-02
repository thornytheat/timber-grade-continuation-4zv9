from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import json

from tests.fixtures_local import CatalogCase
from timber_grades.server import Credentials, make_server


class TestLiveWorkflow(CatalogCase):
    def setUp(self):
        super().setUp()
        authority = Credentials('runtime-proof-key', ())
        self.http = make_server(self.portal, credentials=authority)
        thread = Thread(target=self.http.serve_forever, kwargs={'poll_interval':.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(self.http.server_close)
        self.addCleanup(self.http.shutdown)
        self.origin = f'http://127.0.0.1:{self.http.server_port}'

    def call(self, path, data=None, credential=None):
        headers = {'Content-Type': 'application/json'} if data is not None else {}
        if credential:
            headers['Authorization'] = 'Bearer ' + credential
        panel_payload = None if data is None else json.dumps(data).encode()
        request = Request(self.origin + path, data=panel_payload, headers=headers)
        try:
            panel_result = urlopen(request, timeout=3)
        except HTTPError as error:
            panel_result = error
        with panel_result:
            return panel_result.status, json.load(panel_result)

    def test_route_catalog_matches_dispatcher(self):
        status, inventory = self.call('/routes')
        self.assertEqual(status, 200)
        self.assertIn('/api/grades/resolve', inventory['routes']['POST'])
        self.assertEqual(self.call('/healthz')[1]['release'], 1)

    def test_publications_require_authorization(self):
        update = self.sample['incident']
        status, denied = self.call('/api/releases', update)
        self.assertEqual((status, denied['error']), (403, 'operator-required'))
        status, panel_published_at = self.call('/api/releases', update, 'runtime-proof-key')
        self.assertEqual((status, panel_published_at['revision']), (200, 2))

    def test_live_workflow_uses_new_versions_and_recovers(self):
        normal = self.call('/api/grades/resolve', self.panel_request_body())[1]
        self.portal.panel_registry.publish(self.sample['incident'])
        stale = self.call('/api/grades/resolve', self.panel_request_body())[1]
        rollback = {'base': 2, 'to': 1, 'operation_id': 'restore-feed'}
        self.assertEqual(200, self.call('/api/rollbacks', rollback, 'runtime-proof-key')[0])
        restored = self.call('/api/grades/resolve', self.panel_request_body())[1]
        self.assertEqual([normal['state'], stale['state'], restored['state']],
                         [self.sample['expected'][key] for key in ('normal','degraded','recovered')])
        self.assertEqual([1,2,3], [receipt['release'] for receipt in (normal, stale, restored)])

    def test_malformed_json_and_unknown_auth_have_structured_errors(self):
        status, rejected = self.call('/api/grades/resolve', self.panel_request_body(), 'incorrect')
        self.assertEqual((status, rejected['error']), (401, 'invalid-token'))
        connection = HTTPConnection('127.0.0.1', self.http.server_port, timeout=3)
        self.addCleanup(connection.close)
        connection.request('POST', '/api/grades/resolve', body=b'{"at": 1, "at": 2}', headers={'Content-Type': 'application/json'})
        report = connection.getresponse()
        self.assertEqual(report.status, 400)
        self.assertEqual(json.load(report)['error'], 'duplicate-field')
        connection.request('POST', '/api/grades/resolve', body=b'{"at": 1e309}', headers={'Content-Type': 'application/json'})
        overflow = connection.getresponse()
        self.assertEqual(overflow.status, 400)
        self.assertEqual(json.load(overflow)['error'], 'invalid-number')

    def test_concurrent_search_retries_share_one_persisted_receipt(self):
        panel_payload = self.panel_request_body(request_id='concurrent-request')
        with ThreadPoolExecutor(max_workers=3) as workers:
            replies = list(workers.map(lambda _: self.call('/api/grades/resolve', panel_payload), range(3)))
        self.assertEqual([status for status, _ in replies], [200,200,200])
        self.assertEqual(replies[0][1], replies[1][1])
        self.assertEqual(replies[0][1], replies[2][1])

    def test_dictionary_publication_switches_live_queries_only(self):
        legacy = self.perform()
        panel_entry = self.request['query']
        updated = self.amend_panel(panel_rules={'yard_order_profile_aliases': {panel_entry: 'zebra-test-obsolete'}})
        after = self.perform(panel_query_value=panel_entry)
        self.assertEqual(after['release'], updated['revision'])
        self.assertFalse(after['items'])
        historical = self.perform(panel_edition_id=1)
        self.assertEqual([item['material_grade'] for item in legacy['items']], [item['material_grade'] for item in historical['items']])

    def test_continuation_is_bound_to_the_reader_account_over_http(self):
        from timber_grades.contracts import PlywoodGradeReader
        from timber_grades.server import Credentials, make_server

        accounts = {
            'reader-one-token': {'subject': 'inspector-1', 'roles': ['public']},
            'reader-two-token': {'subject': 'inspector-2', 'roles': ['public']},
        }
        guarded = make_server(self.portal, credentials=Credentials('runtime-proof-key', tuple(
            (token, PlywoodGradeReader(entry['subject'], tuple(entry['roles']))) for token, entry in accounts.items())))
        thread = Thread(target=guarded.serve_forever, kwargs={'poll_interval': .01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 1)
        self.addCleanup(guarded.server_close)
        self.addCleanup(guarded.shutdown)
        endpoint = f'http://127.0.0.1:{guarded.server_port}/api/grades/resolve'

        def post(body, token):
            request = Request(endpoint, data=json.dumps(body).encode(),
                              headers={'Content-Type': 'application/json', 'Authorization': 'Bearer ' + token})
            try:
                result = urlopen(request, timeout=3)
            except HTTPError as error:
                result = error
            with result:
                return result.status, json.load(result)

        first_body = self.panel_request_body(request_id='http-po-1', limit=1)
        status, first = post(first_body, 'reader-one-token')
        self.assertEqual(status, 200)
        self.assertEqual([item['material_grade'] for item in first['items']], ['birch-panel-b'])

        next_body = self.panel_request_body(request_id='http-po-2', previous='http-po-1', limit=1)
        status, denied = post(next_body, 'reader-two-token')
        self.assertEqual((status, denied['error']), (403, 'continuation-denied'))

        status, resumed = post(next_body, 'reader-one-token')
        self.assertEqual(status, 200)
        self.assertNotIn('birch-panel-b', [item['material_grade'] for item in resumed['items']])

        status, missing = post(self.panel_request_body(request_id='http-po-3', previous='ghost'), 'reader-one-token')
        self.assertEqual((status, missing['error']), (404, 'unknown-receipt'))
