import copy
import http.client
import json
import secrets
import tempfile
import threading
import time
import unittest
from pathlib import Path
from src.harness_runner import HarnessService
from src.harness_contracts import Conflict,ContractError
from src.prompt_api import APIError

def draft_for(value,purpose):
    requirements=value['requirements']+value['proposals']
    units=[{'id':'U'+str(i+1),'text':r['text'],'polarity':r['polarity'],'requirement_refs':[r['id']]} for i,r in enumerate(requirements)]
    return {'purpose':purpose,
            'positive':'\n'.join(u['text'] for u in units if u['polarity']=='positive'),
            'negative':'\n'.join(u['text'] for u in units if u['polarity']=='negative')}


class FakeClient:
    def __init__(self):self.calls=[];self.verdicts={};self.failure=None;self.bad_binding=False;self.questions=[]
    def status(self):return {'configured':True,'model':'synthetic-model'}
    def identity(self):return {'model':'synthetic-model','account_binding':'synthetic-session'}
    def execute(self,req):
        self.calls.append(copy.deepcopy(req));stage=req['stage']
        if self.failure:raise self.failure
        value={'binding_sha256':req['binding_sha256']}
        if stage=='enhance':
            def r(i,t,p):return {'id':i,'text':t,'polarity':p,'origin':'explicit','original_refs':['O1'],'reason':'원문','depends_on':[],'conflicts_with':[]}
            value.update(intent_summary='원래 의도 유지',requirements=[r('R1','대상 하나','positive'),r('R2','추가 대상','negative')],proposals=[],unspecified=[],questions=self.questions)
            if req['context'].get('contract_version')==6:value['draft']=draft_for(value,req['context']['purpose'])
        elif stage in ('compose','refine','translate'):
            translating=stage=='translate'
            requirements=req['context']['source_pair']['units'] if translating else req['context']['approved_intent']['requirements']
            units=[]
            for i,r in enumerate(requirements):
                u={'id':('E' if translating else 'U')+str(i+1),'text':('A single subject.' if i==0 else 'No additional subjects.') if translating else r['text'],'polarity':r['polarity']}
                if translating:u['source_unit_id']=r['id']
                else:u['requirement_refs']=[r['id']]
                units.append(u)
            value.update(positive='\n'.join(u['text'] for u in units if u['polarity']=='positive'),negative='\n'.join(u['text'] for u in units if u['polarity']=='negative'),purpose=req['context']['purpose'],units=units,order=[u['id'] for u in units])
            if translating:value.update(language='en',status='translated',uncertainties=[])
            else:value.update(status='rewritten',reason='')
        else:
            verdict=self.verdicts.get(stage,'pass');checks=[]
            for check in req['context']['review_checks']:
                checks.append({'id':check['id'],'verdict':verdict,'evidence':'원문과 실제 문장 확인','citation_ids':list(check['allowed_ids']),'finding':{'pass':'equivalent','fail':'omission','unverified':'ambiguity'}[verdict],'severity':'none' if verdict=='pass' else 'major'})
            value.update(verdict=verdict,summary='검토 근거',issues=['정밀도 부족'] if verdict!='pass' else [],checks=checks,repairability='within_approved' if verdict=='fail' and stage=='review1' else 'not_applicable')
        if self.bad_binding:value['binding_sha256']='0'*64
        return value,{'model':'synthetic-model','usage':{'total_tokens':1}}

def settled(service,run):
    deadline=time.monotonic()+8
    while time.monotonic()<deadline:
        with service.pipeline.mutex:active=bool(service.pipeline.threads)
        if not active:return service.get(run)
        time.sleep(.01)
    raise AssertionError('worker did not settle')

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.client=FakeClient();self.service=HarnessService(self.root/'runs',self.client);self.addCleanup(self.service.close)
    def body(self,purpose='image'):return {'action_id':secrets.token_hex(16),'brief':'사용자 원문','purpose':purpose,'authorized':True}
    def start(self,purpose='image'):
        return settled(self.service,self.service.pipeline.create(self.body(purpose))['id'])
    def approve(self,run):
        b={'action_id':secrets.token_hex(16),'revision':run['revision'],'candidate_sha256':run['candidate']}
        self.service.action(run['id'],b,'intent_approve')
        return settled(self.service,run['id'])
    def test_human_gate_stops_after_first_call_and_exact_approval_required(self):
        run=self.start();self.assertEqual(len(self.client.calls),1);self.assertEqual(run['state'],'awaiting_approval')
        with self.assertRaises(Conflict):self.service.action(run['id'],{'action_id':secrets.token_hex(16),'revision':run['revision'],'candidate_sha256':'0'*64},'intent_approve')
        self.assertEqual(len(self.client.calls),1)
    def test_happy_flow_six_calls_two_precision_checks_and_english_export(self):
        run=self.approve(self.start())
        self.assertEqual(run['state'],'completed')
        self.assertEqual([c['stage'] for c in self.client.calls],['enhance','compose','review1','review2','translate','review3'])
        self.assertEqual(run['budget']['used'],6)
        result=self.service.export(run['id']).decode();self.assertIn('Positive prompt:',result);self.assertIn('No additional subjects.',result)
        self.assertEqual(run['outputs']['compose']['value']['positive'],'대상 하나')
    def test_failed_first_review_refines_once_then_total_seven(self):
        self.client.verdicts['review1']='fail';run=self.approve(self.start('video'))
        self.assertEqual(run['state'],'completed');self.assertEqual(len(self.client.calls),7)
        self.assertEqual([c['stage'] for c in self.client.calls].count('refine'),1)
        self.assertEqual(self.client.calls[-1]['context']['purpose'],'video')
        self.assertEqual(self.client.calls[-1]['context']['source_pair'],run['outputs']['refine']['value'])
    def test_second_review_failure_prevents_translation(self):
        self.client.verdicts['review2']='fail';run=self.approve(self.start())
        self.assertEqual(run['state'],'blocked');self.assertNotIn('translate',[c['stage'] for c in self.client.calls])
        with self.assertRaises(Conflict):self.service.export(run['id'])
    def test_third_review_failure_prevents_final_export(self):
        self.client.verdicts['review3']='fail';run=self.approve(self.start())
        self.assertEqual(run['state'],'blocked')
        with self.assertRaises(Conflict):self.service.export(run['id'])
    def test_unverified_is_not_passed(self):
        self.client.verdicts['review1']='unverified';run=self.approve(self.start())
        self.assertEqual(run['state'],'blocked');self.assertEqual(len(self.client.calls),3)
    def test_bad_binding_is_preserved_and_not_retried(self):
        self.client.bad_binding=True;run=self.start()
        self.assertEqual(run['state'],'blocked');self.assertEqual(run['calls'][0]['phase'],'invalid')
        self.service.pipeline.enqueue(run['id']);run=settled(self.service,run['id']);self.assertEqual(len(self.client.calls),1)
    def test_quota_is_reported_without_retry(self):
        self.client.failure=APIError('insufficient_quota',429);run=self.start()
        self.assertEqual(run['issue'],'insufficient_quota');self.assertEqual(len(self.client.calls),1)
    def test_premature_english_enhancement_is_blocked_without_retry(self):
        original=self.client.execute
        def english(req):
            value,receipt=original(req)
            value['intent_summary']='A single cup on a white background.'
            return value,receipt
        self.client.execute=english
        run=self.start()
        self.assertEqual(run['state'],'blocked');self.assertEqual(run['issue'],'output_contract')
        self.assertEqual(run['calls'][0]['phase'],'invalid');self.assertEqual(len(self.client.calls),1)
    def test_premature_english_pair_is_blocked_before_review(self):
        original=self.client.execute
        def english(req):
            value,receipt=original(req)
            if req['stage']=='compose':value['positive']='A single cup.'
            return value,receipt
        self.client.execute=english
        run=self.approve(self.start())
        self.assertEqual(run['state'],'blocked');self.assertEqual(run['active_stage'],'compose')
        self.assertEqual(len(self.client.calls),2)
    def test_language_neutral_requirement_fragments_remain_valid(self):
        original=self.client.execute
        def neutral(req):
            value,receipt=original(req)
            value['requirements']+=[{**value['requirements'][0],'id':'R3','text':'1:1'},{**value['requirements'][0],'id':'R4','text':'4K'}]
            value['draft']=draft_for(value,req['context']['purpose'])
            return value,receipt
        self.client.execute=neutral
        run=self.start()
        self.assertEqual(run['state'],'awaiting_approval');self.assertEqual(len(self.client.calls),1)
    def test_unknown_is_not_retried(self):
        self.client.failure=TimeoutError('not logged');run=self.start()
        self.assertEqual(run['calls'][0]['phase'],'unknown');self.assertEqual(len(self.client.calls),1)
    def test_unresolved_questions_cannot_be_approved(self):
        self.client.questions=['어떤 대상인가요?'];run=self.start()
        with self.assertRaises(ContractError):self.approve(run)
        self.assertEqual(len(self.client.calls),1)
    def test_start_requires_explicit_authority_and_is_idempotent(self):
        b=self.body();b['authorized']=False
        with self.assertRaises(ContractError):self.service.pipeline.create(b)
        b=self.body();run=self.service.pipeline.create(b);settled(self.service,run['id'])
        again=self.service.pipeline.create(b);self.assertEqual(again['id'],run['id']);self.assertEqual(len(self.client.calls),1)
        with self.assertRaises(Conflict):self.service.pipeline.create({**b,'brief':'changed'})
    def test_manual_result_cannot_bypass_pipeline(self):
        run=self.start()
        with self.assertRaises(ContractError):self.service.action(run['id'],{},'result')
    def test_cancel_while_in_flight_preserves_late_output_without_advancing(self):
        started=threading.Event();finish=threading.Event();original=self.client.execute
        def delayed(req):started.set();finish.wait(5);return original(req)
        self.client.execute=delayed
        run=self.service.pipeline.create(self.body());self.assertTrue(started.wait(2))
        run=self.service.get(run['id']);self.service.action(run['id'],{'action_id':secrets.token_hex(16),'revision':run['revision']},'cancel')
        finish.set();run=settled(self.service,run['id'])
        self.assertEqual(run['state'],'cancelled');self.assertEqual(len(self.client.calls),1);self.assertIn('enhance',run['outputs'])
    def test_interrupted_running_call_is_blocked_without_replay(self):
        run=self.start()
        with self.service.store.locked(run['id']):
            s=self.service.store.load(run['id']);s['state']='running';s['calls'][0]['phase']='sending';self.service.store.commit(s,'synthetic_interruption')
        fresh=HarnessService(self.service.store.root,self.client);self.addCleanup(fresh.close)
        self.assertEqual(fresh.get(run['id'])['state'],'blocked');self.assertEqual(len(self.client.calls),1)
    def test_http_start_intent_approval_and_final_export_with_fake_provider(self):
        from app import LocalServer
        server=LocalServer(0,self.service);thread=threading.Thread(target=server.serve_forever);thread.start()
        self.addCleanup(lambda:(server.shutdown(),thread.join(),server.server_close()))
        def request(path,body=None):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=4)
            try:
                conn.request('POST' if body is not None else 'GET',path,json.dumps(body) if body is not None else None,
                             headers={'Content-Type':'application/json','Origin':server.origin,'X-CSRF-Token':server.csrf})
                reply=conn.getresponse();return reply.status,reply.read()
            finally:conn.close()
        status,raw=request('/api/bootstrap');self.assertTrue(json.loads(raw)['prompt_pipeline']['configured']);self.assertEqual(self.client.calls,[])
        status,raw=request('/api/prompt-runs',self.body('video'));self.assertEqual(status,201)
        run=settled(self.service,json.loads(raw)['id']);self.assertEqual(run['state'],'awaiting_approval')
        status,_=request('/api/runs/'+run['id']+'/intent_approve',{'action_id':secrets.token_hex(16),'revision':run['revision'],'candidate_sha256':run['candidate']})
        self.assertEqual(status,200);run=settled(self.service,run['id'])
        status,raw=request('/api/runs/'+run['id']+'/export');self.assertEqual(status,200);self.assertIn(b'Positive prompt:',raw)
        self.assertEqual(len(self.client.calls),6)

if __name__=='__main__':unittest.main()
