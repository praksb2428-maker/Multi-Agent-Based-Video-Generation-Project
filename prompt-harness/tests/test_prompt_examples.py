import copy
import http.client
import json
import secrets
import threading
import unittest

from tests import test_prompt_pipeline as fixtures
from src.harness_contracts import ContractError, Conflict, now
from src.prompt_api import APIError


class ExamplesClient(fixtures.FakeClient):
    example_count = 4
    duplicate = False

    def execute(self, request):
        if request['stage'] == 'examples':
            self.calls.append(copy.deepcopy(request))
            if self.failure:
                raise self.failure
            examples = [{'title': '장면 방향 ' + str(i + 1),
                         'description': '원문 대상을 유지한 연출 예시 ' + str(i + 1)}
                        for i in range(self.example_count)]
            if self.duplicate:
                examples[-1] = copy.deepcopy(examples[0])
            return {'binding_sha256': request['binding_sha256'], 'examples': examples}, {'model': 'synthetic-model'}
        value, receipt = super().execute(request)
        if request['stage'] == 'enhance' and 'draft' not in value:
            value['draft'] = fixtures.draft_for(value, request['context']['purpose'])
        return value, receipt


class ExamplesTests(unittest.TestCase):
    def setUp(self):
        fixtures.PipelineTests.setUp(self)
        self.client = ExamplesClient()
        self.service.pipeline.client = self.client

    def body(self, purpose='video'):
        return {**fixtures.PipelineTests.body(self, purpose), 'examples_first': True}

    def start(self, purpose='video'):
        return fixtures.settled(self.service, self.service.pipeline.create(self.body(purpose))['id'])

    def choice_body(self, run, index=1):
        return {'action_id': secrets.token_hex(16), 'revision': run['revision'],
                'candidate_sha256': run['candidate'], 'example_index': index}

    def choose(self, run, index=1):
        self.service.action(run['id'], self.choice_body(run, index), 'example_select')
        return fixtures.settled(self.service, run['id'])

    def test_four_api_examples_wait_for_exactly_one_choice_then_full_pair_approval(self):
        run = self.start()
        self.assertEqual(run['active_stage'], 'examples')
        self.assertEqual(run['state'], 'awaiting_approval')
        self.assertEqual(run['budget'], {'used': 1, 'limit': 8})
        self.assertEqual(len(run['outputs']['examples']['value']['examples']), 4)
        self.assertNotIn('enhance', run['outputs'])
        with self.assertRaises(Conflict):
            fixtures.PipelineTests.approve(self, run)
        enhanced = self.choose(run)
        self.assertEqual(enhanced['state'], 'awaiting_approval')
        self.assertEqual(enhanced['active_stage'], 'enhance')
        self.assertEqual(len(self.client.calls), 2)
        context = self.client.calls[-1]['context']
        self.assertIn('사용자 원문', context['original'])
        self.assertIn('연출 예시 2', context['original'])
        for unchosen in (1, 3, 4):
            self.assertNotIn('연출 예시 ' + str(unchosen), json.dumps(context, ensure_ascii=False))
        result = fixtures.PipelineTests.approve(self, enhanced)
        self.assertEqual(result['state'], 'completed')
        self.assertEqual([c['stage'] for c in self.client.calls],
                         ['examples', 'enhance', 'compose', 'review1', 'review2', 'translate', 'review3'])
        self.assertIn('Negative prompt:', self.service.export(run['id']).decode())
        self.assertTrue(all('연출 예시 2' in c['context']['original'] for c in self.client.calls[1:]))

    def test_image_refine_uses_eighth_call_once(self):
        self.client.verdicts['review1'] = 'fail'
        result = fixtures.PipelineTests.approve(self, self.choose(self.start('image'), 3))
        self.assertEqual(result['state'], 'completed')
        self.assertEqual(result['budget'], {'used': 8, 'limit': 8})
        self.assertEqual([c['stage'] for c in self.client.calls].count('refine'), 1)

    def test_invalid_choice_indices_and_stale_binding_never_start_enhancement(self):
        run = self.start()
        for index in (None, True, -1, 4, [0, 1], '1'):
            with self.assertRaises(ContractError):
                self.service.action(run['id'], self.choice_body(run, index), 'example_select')
        wrong = self.choice_body(run)
        wrong['candidate_sha256'] = '0' * 64
        with self.assertRaises(Conflict):
            self.service.action(run['id'], wrong, 'example_select')
        stale = self.choice_body(run)
        stale['revision'] -= 1
        with self.assertRaises(Conflict):
            self.service.action(run['id'], stale, 'example_select')
        self.assertEqual(len(self.client.calls), 1)

    def test_duplicate_selection_is_idempotent_and_choice_cannot_change(self):
        run = self.start()
        body = self.choice_body(run, 2)
        self.service.action(run['id'], body, 'example_select')
        enhanced = fixtures.settled(self.service, run['id'])
        self.service.action(run['id'], body, 'example_select')
        self.assertEqual(len(self.client.calls), 2)
        with self.assertRaises(Conflict):
            self.service.action(run['id'], self.choice_body(enhanced, 0), 'example_select')

    def test_incorrect_count_and_duplicate_examples_are_blocked_without_retry(self):
        for count, duplicate in ((3, False), (5, False), (4, True)):
            self.client.example_count = count
            self.client.duplicate = duplicate
            run = self.start()
            self.assertEqual(run['state'], 'blocked')
            self.assertEqual(run['calls'][0]['phase'], 'invalid')
            count_before = len(self.client.calls)
            self.service.pipeline.enqueue(run['id'])
            fixtures.settled(self.service, run['id'])
            self.assertEqual(len(self.client.calls), count_before)

    def test_unknown_and_cancel_preserve_call_without_enhancing(self):
        self.client.failure = APIError('outcome_unknown', unknown=True)
        run = self.start()
        self.assertEqual(run['state'], 'blocked')
        self.assertEqual(run['calls'][0]['phase'], 'unknown')
        self.client.failure = None
        run = self.start()
        self.service.action(run['id'], {'action_id': secrets.token_hex(16), 'revision': run['revision']}, 'cancel')
        with self.assertRaises(Conflict):
            self.service.action(run['id'], self.choice_body(run), 'example_select')
        self.assertTrue(all(c['stage'] == 'examples' for c in self.client.calls))

    def test_tampered_choice_and_expired_selection_are_rejected(self):
        enhanced = self.choose(self.start())
        with self.service.store.locked(enhanced['id']):
            state = self.service.store.load(enhanced['id'])
            state['selected_example']['description'] += ' 위조'
            self.service.store.commit(state, 'synthetic_tamper')
        with self.assertRaises(ContractError):
            self.service.get(enhanced['id'])
        run = self.start()
        with self.service.store.locked(run['id']):
            state = self.service.store.load(run['id'])
            state['expires'] = now() - 1
            self.service.store.commit(state, 'synthetic_expiry')
        run = self.service.get(run['id'])
        with self.assertRaises(Conflict):
            self.service.action(run['id'], self.choice_body(run), 'example_select')

    def test_http_selection_route_preserves_csrf_and_human_gates(self):
        from app import LocalServer
        server = LocalServer(0, self.service)
        thread = threading.Thread(target=server.serve_forever)
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), thread.join(), server.server_close()))
        def request(path, body, csrf=True):
            connection = http.client.HTTPConnection('127.0.0.1', server.server_port, timeout=4)
            try:
                connection.request('POST', path, json.dumps(body),
                                   headers={'Content-Type': 'application/json', 'Origin': server.origin,
                                            'X-CSRF-Token': server.csrf if csrf else 'wrong'})
                reply = connection.getresponse()
                return reply.status, json.loads(reply.read())
            finally:
                connection.close()
        status, raw = request('/api/prompt-runs', self.body())
        self.assertEqual(status, 201)
        run = fixtures.settled(self.service, raw['id'])
        status, _ = request('/api/runs/' + run['id'] + '/example_select', self.choice_body(run), False)
        self.assertEqual(status, 403)
        self.assertEqual(len(self.client.calls), 1)
        status, _ = request('/api/runs/' + run['id'] + '/example_select', self.choice_body(run))
        self.assertEqual(status, 200)
        enhanced = fixtures.settled(self.service, run['id'])
        self.assertEqual(enhanced['active_stage'], 'enhance')
        self.assertEqual(enhanced['state'], 'awaiting_approval')


if __name__ == '__main__':
    unittest.main()
