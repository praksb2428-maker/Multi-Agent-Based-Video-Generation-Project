"""Public mug regression and adversarial source/citation tests; no external API."""
import copy
import secrets
import tempfile
import unittest
from pathlib import Path
from src.harness_contracts import Conflict
from src.harness_runner import HarnessService
from tests.test_prompt_pipeline import FakeClient,settled,draft_for

class MutatingClient(FakeClient):
    def __init__(self,mutation):
        super().__init__();self.mutation=mutation
    def execute(self,req):
        value,receipt=super().execute(req)
        self.mutation(req,value)
        if req['stage']=='enhance':value['draft']=draft_for(value,req['context']['purpose'])
        return value,receipt

class GroundingTests(unittest.TestCase):
    def run_case(self,mutation=lambda req,value:None,verdicts=None):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        client=MutatingClient(mutation);client.verdicts=verdicts or {}
        service=HarnessService(Path(temp.name)/'runs',client);self.addCleanup(service.close)
        body={'action_id':secrets.token_hex(16),'brief':'대상 하나, 추가 대상 제외','purpose':'image','authorized':True}
        run=settled(service,service.pipeline.create(body)['id'])
        if run['state']=='awaiting_approval':
            service.action(run['id'],{'action_id':secrets.token_hex(16),'revision':run['revision'],'candidate_sha256':run['candidate']},'intent_approve')
            run=settled(service,run['id'])
        return service,client,run

    def blocked(self,mutation,stage,issue):
        service,client,run=self.run_case(mutation)
        self.assertEqual(run['state'],'blocked');self.assertEqual(run['active_stage'],stage)
        self.assertEqual(run['issue'],issue);self.assertEqual(client.calls[-1]['stage'],stage)
        self.assertEqual(run['calls'][-1]['phase'],'invalid')
        with self.assertRaises(Conflict):service.export(run['id'])
        return client,run

    def test_unmapped_shadow_text_is_blocked_before_precision_review(self):
        def add(req,value):
            if req['stage']=='compose':value['negative']+='\n인공조명이나 그림자는 없어야 합니다.'
        client,_=self.blocked(add,'compose','unit_assembly')
        self.assertEqual(len(client.calls),2)

    def test_source_text_must_match_actual_unit_assembly(self):
        def omit(req,value):
            if req['stage']=='enhance':
                value['requirements'][0]['text']='사실적인 제품 사진. 파란색 유광 머그컵 하나.'
            elif req['stage']=='compose':value['positive']='파란색 유광 머그컵 하나.'
        self.blocked(omit,'compose','unit_assembly')

    def test_polarity_change_is_blocked(self):
        def invert(req,value):
            if req['stage']=='compose':value['positive']+='\n'+value['negative'];value['negative']=''
        self.blocked(invert,'compose','output_contract')

    def test_duplicate_requirement_order_is_blocked(self):
        def duplicate(req,value):
            if req['stage']=='compose':value['order']=['U1','U1']
        self.blocked(duplicate,'compose','unit_coverage')

    def test_refinement_cannot_add_reviewers_suggested_condition(self):
        def add(req,value):
            if req['stage']=='refine':value['negative']+='\n그림자'
        service,client,run=self.run_case(add,{'review1':'fail'})
        self.assertEqual(run['issue'],'unit_assembly');self.assertEqual(client.calls[-1]['stage'],'refine')
        with self.assertRaises(Conflict):service.export(run['id'])

    def test_enhanced_prose_cannot_hide_unlisted_conditions(self):
        def hide(req,value):
            if req['stage']=='enhance':value['enhanced_prompt']='사실적인 제품 사진'
        self.blocked(hide,'enhance','output_contract')

    def test_missing_negative_complete_draft_is_blocked_before_approval(self):
        def positive_only(req,value):
            if req['stage']=='enhance':
                value['requirements'][1]['polarity']='positive'
        service,_,run=self.run_case(positive_only)
        self.assertEqual(run['state'],'blocked');self.assertEqual(run['issue'],'output_contract')
        with self.assertRaises(Conflict):service.export(run['id'])

    def test_translator_cannot_drop_or_duplicate_a_clause_id(self):
        def duplicate(req,value):
            if req['stage']=='translate':value['units'][1]['source_unit_id']='U1'
        self.blocked(duplicate,'translate','translation_coverage')

    def test_unmapped_english_sentence_cannot_enter_final_pair(self):
        def add(req,value):
            if req['stage']=='translate':value['positive']+='\nUse dramatic shadows.'
        self.blocked(add,'translate','unit_assembly')

    def test_precision_scope_is_server_owned_when_model_omits_anchor(self):
        def wrong(req,value):
            if req['stage']=='review2':value['checks'][0]['citation_ids']=['R2']
        _,_,run=self.run_case(wrong)
        self.assertEqual(run['state'],'completed')
        self.assertEqual({c['id'] for c in run['outputs']['review2']['citations']['F:R1']},{'R1','R2'})

    def test_generic_review_cannot_cite_invented_text(self):
        def invented(req,value):
            if req['stage']=='review1':value['checks'][-1]['citation_ids']=['인공조명 금지']
        self.blocked(invented,'review1','output_contract')

    def test_unsupported_missing_finding_is_rejected(self):
        def missing(req,value):
            if req['stage']=='review3':
                value.update(verdict='fail',issues=['English does not include the lighting prohibition.'])
                value['checks'][0].update(verdict='fail',finding='missing')
        self.blocked(missing,'review3','output_contract')

    def test_omission_claim_with_blank_or_unrelated_english_quote_is_rejected(self):
        def blank(req,value):
            if req['stage']=='review3':
                value.update(verdict='fail',issues=['English clause is missing.'])
                value['checks'][0].update(verdict='fail',finding='different',target_quote='')
        self.blocked(blank,'review3','output_contract')

    def test_genuine_meaning_difference_remains_failed_not_forced_to_pass(self):
        def change_count(req,value):
            if req['stage']=='translate':
                value['units'][0]['text']='Two subjects.';value['positive']='Two subjects.'
            elif req['stage']=='review3':
                items={i['id']:i for i in req['context']['review_items']}
                self.assertEqual(items['U1']['text'],'대상 하나')
                self.assertEqual(items['E1']['text'],'Two subjects.')
        service,_,run=self.run_case(change_count,{'review3':'fail'})
        self.assertEqual(run['issue'],'review3_fail');self.assertEqual(run['calls'][-1]['phase'],'completed')
        with self.assertRaises(Conflict):service.export(run['id'])

    def test_public_mug_lighting_translation_is_present_and_paired(self):
        source='인공조명이나 그림자는 없어야 합니다.'
        english='There should be no artificial lighting or shadows besides natural light.'
        # This is a citation regression only: the unauthorized condition itself
        # is tested separately and is not accepted as part of the original brief.
        def pair(req,value):
            if req['stage']=='enhance':
                value['requirements'][1]['text']=source
            elif req['stage']=='translate':
                value['units'][1]['text']=english;value['negative']=english
            elif req['stage']=='review3':
                items={i['id']:i for i in req['context']['review_items']}
                self.assertEqual(items['U2']['text'],source);self.assertEqual(items['E2']['text'],english)
        _,_,run=self.run_case(pair)
        self.assertEqual(run['state'],'completed')
        quotes=run['outputs']['review3']['citations']['TF:U2']
        self.assertIn(english,[q['text'] for q in quotes])

    def test_old_pending_run_cannot_bypass_new_clause_approval(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        client=FakeClient();service=HarnessService(Path(temp.name)/'runs',client);self.addCleanup(service.close)
        run=settled(service,service.pipeline.create({'action_id':secrets.token_hex(16),'brief':'검사','purpose':'image','authorized':True})['id'])
        with service.store.locked(run['id']):
            old=service.store.load(run['id']);old.pop('prompt_contract_version');service.store.commit(old,'legacy_fixture')
        old=service.get(run['id']);self.assertEqual(old['prompt_contract_version'],1)
        with self.assertRaises(Conflict):service.action(old['id'],{'action_id':secrets.token_hex(16),'revision':old['revision'],'candidate_sha256':old['candidate']},'intent_approve')
        self.assertEqual(len(client.calls),1)
        cancelled=service.action(old['id'],{'action_id':secrets.token_hex(16),'revision':old['revision']},'cancel')
        self.assertEqual(cancelled['state'],'cancelled')

if __name__=='__main__':unittest.main()
