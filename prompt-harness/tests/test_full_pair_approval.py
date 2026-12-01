import copy
import secrets
import unittest
from src.harness_contracts import ContractError,Conflict
from src.prompt_contract5 import approved_intent
from tests import test_prompt_pipeline as fixtures

class FullPairTests(unittest.TestCase):
    setUp=fixtures.PipelineTests.setUp
    body=fixtures.PipelineTests.body
    start=fixtures.PipelineTests.start
    approve=fixtures.PipelineTests.approve

    def test_both_complete_bodies_exist_after_one_call_before_single_approval(self):
        run=self.start();self.assertEqual(run['prompt_contract_version'],6)
        draft=run['outputs']['enhance']['value']['draft']
        self.assertTrue(draft['positive']);self.assertTrue(draft['negative'])
        self.assertEqual(run['state'],'awaiting_approval');self.assertEqual(len(self.client.calls),1)
        done=self.approve(run);self.assertEqual(done['state'],'completed');self.assertEqual(len(self.client.calls),6)
        self.assertEqual(self.client.calls[1]['context']['approved_draft']['positive'],draft['positive']);self.assertEqual(self.client.calls[1]['context']['approved_draft']['negative'],draft['negative'])
        self.assertTrue(done['outputs']['translate']['value']['negative'])

    def test_full_approved_prose_not_short_topic_is_review_baseline(self):
        original=self.client.execute
        def execute(req):
            value,receipt=original(req)
            if req['stage']=='enhance':
                value['draft']['positive']='대상 하나가 화면 중앙에 선명하게 표현된다.'
            return value,receipt
        self.client.execute=execute;run=self.approve(self.start())
        self.assertEqual(run['state'],'completed')
        self.assertEqual(self.client.calls[1]['context']['approved_intent']['requirements'][0]['text'],'대상 하나가 화면 중앙에 선명하게 표현된다.')
        items={r['id']:r for r in self.client.calls[2]['context']['review_items']}
        self.assertEqual(items['R1']['text'],'대상 하나가 화면 중앙에 선명하게 표현된다.')

    def test_model_structure_fields_are_rejected_in_complete_body_contract(self):
        original=self.client.execute
        def execute(req):
            value,receipt=original(req)
            if req['stage']=='enhance':value['draft']['order']=['U1']
            return value,receipt
        self.client.execute=execute;run=self.start()
        self.assertEqual(run['state'],'blocked');self.assertEqual(run['issue'],'output_contract')

    def test_missing_either_complete_body_is_rejected(self):
        for field in ('positive','negative'):
            original=self.client.execute
            def execute(req,field=field,original=original):
                value,receipt=original(req)
                if req['stage']=='enhance':value['draft'][field]=''
                return value,receipt
            self.client.execute=execute;run=self.start()
            self.assertEqual(run['state'],'blocked')
            self.client.execute=original

    def test_approval_hash_binds_negative_draft_and_cannot_use_old_candidate(self):
        a=self.start()
        original=self.client.execute
        def execute(req):
            value,receipt=original(req)
            if req['stage']=='enhance':
                value['requirements'][1]['text']='글자';value['draft']=fixtures.draft_for(value,req['context']['purpose'])
            return value,receipt
        self.client.execute=execute;b=self.start()
        self.assertNotEqual(a['candidate'],b['candidate'])
        with self.assertRaises(Conflict):self.service.action(b['id'],{'action_id':secrets.token_hex(16),'revision':b['revision'],'candidate_sha256':a['candidate']},'intent_approve')
        self.assertEqual(len(self.client.calls),2)

    def test_legacy_contract4_pending_cannot_be_approved_under_full_pair_contract(self):
        run=self.start()
        with self.service.store.locked(run['id']):
            s=self.service.store.load(run['id']);s['prompt_contract_version']=4;self.service.store.commit(s,'legacy_fixture')
        legacy=self.service.get(run['id'])
        with self.assertRaises(Conflict):self.approve(legacy)
        self.assertEqual(len(self.client.calls),1)

    def test_existing_completed_contract4_result_remains_readable_and_exportable(self):
        run=self.approve(self.start())
        with self.service.store.locked(run['id']):
            s=self.service.store.load(run['id']);s['prompt_contract_version']=4
            s['approved_selection']=self.service.pipeline.selection_snapshot(s)
            self.service.store.commit(s,'legacy_completed_fixture')
        self.assertEqual(self.service.get(run['id'])['state'],'completed')
        self.assertIn(b'Negative prompt:',self.service.export(run['id']))
