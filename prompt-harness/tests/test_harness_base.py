import copy
import http.client
import json
from pathlib import Path
import secrets
import tempfile
import threading
import unittest
from src.harness_runner import HarnessService
from src.harness_contracts import ContractError,Conflict
from app import LocalServer

class BaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.service=HarnessService(self.root/'runs');self.worker=secrets.token_hex(16)
    def create(self,limit=1):return self.service.create({'action_id':secrets.token_hex(16),'brief':'영상 프롬프트 요구 정리','repair_limit':limit})
    def body(self,run,**extra):return {'action_id':secrets.token_hex(16),'revision':run['revision'],**extra}
    def task(self,run,**extra):return self.body(run,worker_id=self.worker,task_id=run['task']['request']['id'],request_sha256=run['task']['request']['sha256'],**extra)
    def deliver(self,run):
        run=self.service.action(run['id'],self.task(run),'claim')
        return self.service.action(run['id'],self.task(run,text='공통 영상 프롬프트 초안'),'result')
    def test_exact_result_user_approval_and_export(self):
        run=self.create();run=self.deliver(run)
        self.assertEqual(run['state'],'awaiting_approval')
        with self.assertRaises(Conflict):self.service.export(run['id'])
        run=self.service.action(run['id'],self.body(run,candidate_sha256=run['candidate']),'approve')
        self.assertEqual(self.service.export(run['id']).decode(),'공통 영상 프롬프트 초안')
        with self.assertRaises(Conflict):self.service.action(run['id'],self.body(run),'cancel')
    def test_create_and_actions_are_idempotent_but_not_rebindable(self):
        body={'action_id':secrets.token_hex(16),'brief':'same','repair_limit':0}
        run=self.service.create(body);self.assertEqual(self.service.create(body),run)
        with self.assertRaises(Conflict):self.service.create({**body,'brief':'changed'})
        claim=self.task(run);claimed=self.service.action(run['id'],claim,'claim')
        self.assertEqual(self.service.action(run['id'],claim,'claim'),claimed)
        with self.assertRaises(Conflict):self.service.action(run['id'],{**claim,'worker_id':'f'*32},'claim')
    def test_wrong_worker_task_revision_and_result_fields_do_not_mutate(self):
        run=self.create();run=self.service.action(run['id'],self.task(run),'claim');before=self.service.get(run['id'])
        for change in ({'worker_id':'f'*32},{'request_sha256':'0'*64},{'revision':0}):
            with self.assertRaises(Conflict):self.service.action(run['id'],{**self.task(run,text='result'),**change},'result')
        with self.assertRaises(ContractError):self.service.action(run['id'],{**self.task(run,text='result'),'agent':'anything'},'result')
        self.assertEqual(self.service.get(run['id']),before)
    def test_unknown_is_blocked_without_retry(self):
        run=self.create();run=self.service.action(run['id'],self.task(run),'claim')
        run=self.service.action(run['id'],self.task(run,reason='outcome unknown'),'fail')
        self.assertEqual(run['state'],'blocked')
        with self.assertRaises(Conflict):self.service.action(run['id'],self.task(run),'claim')
        with self.assertRaises(Conflict):self.service.action(run['id'],self.body(run,candidate_sha256=None,notes='retry'),'rework')
    def test_bounded_rework_preserves_artifacts_and_requires_current_candidate(self):
        run=self.deliver(self.create());old=copy.deepcopy(run)
        with self.assertRaises(Conflict):self.service.action(run['id'],self.body(run,candidate_sha256='0'*64),'approve')
        run=self.service.action(run['id'],self.body(run,candidate_sha256=run['candidate'],notes='한 부분만 보정'),'rework')
        self.assertEqual(run['artifacts'],old['artifacts']);self.assertNotEqual(run['task']['request']['id'],old['task']['request']['id'])
        run=self.deliver(run)
        with self.assertRaises(ContractError):self.service.action(run['id'],self.body(run,candidate_sha256=run['candidate'],notes='more'),'rework')
    def test_restart_and_saved_request_tamper(self):
        run=self.create();fresh=HarnessService(self.service.store.root)
        self.assertEqual(fresh.get(run['id']),run)
        req=run['task']['request'];p=self.service.store.folder(run['id'])/'attempts'/('task-'+req['id']+'.json')
        p.write_text('{}')
        with self.assertRaises(ContractError):fresh.get(run['id'])
    def test_expiry_blocks_claim_but_cancel_remains_available(self):
        run=self.create()
        with self.service.store.locked(run['id']):
            state=self.service.store.load(run['id']);state['expires']=0;self.service.store.commit(state,'synthetic_expiry')
        run=self.service.get(run['id'])
        with self.assertRaises(Conflict):self.service.action(run['id'],self.task(run),'claim')
        run=self.service.action(run['id'],self.body(run),'cancel');self.assertEqual(run['state'],'cancelled')
    def test_http_has_no_execution_connections_and_rejects_untrusted_requests(self):
        server=LocalServer(0,service=self.service);thread=threading.Thread(target=server.serve_forever);thread.start()
        self.addCleanup(lambda:(server.shutdown(),thread.join(),server.server_close()))
        def request(path,body=None,origin=None,csrf=None):
            conn=http.client.HTTPConnection('127.0.0.1',server.server_port,timeout=5)
            try:
                headers={'Content-Type':'application/json'}
                if origin:headers['Origin']=origin
                if csrf:headers['X-CSRF-Token']=csrf
                conn.request('POST' if body is not None else 'GET',path,body=json.dumps(body) if body is not None else None,headers=headers)
                r=conn.getresponse();return r.status,r.read()
            finally:conn.close()
        status,raw=request('/api/bootstrap');boot=json.loads(raw)
        self.assertEqual(status,200);self.assertEqual(boot['connected_agents'],[]);self.assertFalse(boot['execution_enabled'])
        body={'action_id':secrets.token_hex(16),'brief':'local','repair_limit':0}
        self.assertEqual(request('/api/runs',body,origin='https://example.invalid',csrf=boot['csrf'])[0],403)
        self.assertEqual(request('/api/runs',body,origin=server.origin,csrf='wrong')[0],403)
        self.assertEqual(request('/api/runs',body,origin=server.origin,csrf=boot['csrf'])[0],201)
        self.assertEqual(request('/api/unavailable')[0],404)

if __name__=='__main__':unittest.main()
