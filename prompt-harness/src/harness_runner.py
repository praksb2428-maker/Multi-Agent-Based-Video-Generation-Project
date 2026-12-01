"""Local tasks, exact handoff, approval and history. No execution adapters."""
import copy
from pathlib import Path
import secrets
from src.harness_contracts import ContractError,Conflict,canonical,digest,exact,identifier,text,now
from src.harness_store import HarnessStore,exclusive,read_json


class HarnessService:
    def __init__(self,root=None,client=None):
        self.store=HarnessStore(root or Path(__file__).resolve().parents[1]/'workspace/runs')
        (self.store.root/'requests').mkdir(exist_ok=True)
        from src.prompt_pipeline import PromptPipeline
        self.pipeline=PromptPipeline(self,client)
        self.pipeline.recover()

    def close(self):self.pipeline.close()

    def _task(self,s,feedback=''):
        req={'schema_version':1,'id':secrets.token_hex(16),'run_id':s['id'],'stage':'prompt',
             'input_revision':digest(s['brief']),'instruction':s['brief'],'feedback':feedback,
             'output_contract':{'text':'nonempty text, at most 8000 characters'}}
        req['sha256']=digest(req)
        exclusive(self.store.folder(s['id'])/'attempts'/('task-'+req['id']+'.json'),canonical(req))
        s['task']={'request':req,'phase':'pending','worker_id':None};s['state']='awaiting_host'
        s['candidate']=None;s['expires']=now()+3600

    def create(self,body):
        exact(body,{'action_id','brief','repair_limit'});identifier(body['action_id']);text(body['brief'],2000)
        if type(body['repair_limit']) is not int or not 0<=body['repair_limit']<=2:raise ContractError('보정 한도는0~2회입니다.')
        fp=digest(body)
        with self.store.locked():
            receipt=self.store.root/'requests'/(body['action_id']+'.json')
            if receipt.exists():
                prior=read_json(receipt)
                if prior['sha256']!=fp:raise Conflict('같은 시작 ID의 입력을 바꿀 수 없습니다.')
                return self.get(prior['run_id'])
            run=secrets.token_hex(16);folder=self.store.folder(run);folder.mkdir()
            for name in ('events','artifacts','attempts'):(folder/name).mkdir()
            s={'schema_id':'HarnessRun','schema_version':1,'id':run,'revision':0,'active_stage':'prompt',
               'state':'awaiting_host','brief':body['brief'],'repair_count':0,'repair_limit':body['repair_limit'],
               'actions':{},'artifacts':[],'candidate':None,'issue':None}
            self._task(s);self.store.commit(s,'created')
            exclusive(receipt,canonical({'run_id':run,'sha256':fp}))
        return self.get(run)

    def _validate(self,s):
        if s.get('workflow')=='api-prompt-v1':return self.pipeline.validate(s)
        req=s['task']['request'];saved=read_json(self.store.folder(s['id'])/'attempts'/('task-'+req['id']+'.json'))
        if saved!=req or req['sha256']!=digest({k:v for k,v in req.items() if k!='sha256'}) or req['input_revision']!=digest(s['brief']):raise ContractError('원 작업 결속이 변경됐습니다.')
        for ref in s['artifacts']:self.store.artifact_value(s['id'],ref)

    def _public(self,s):
        if s.get('workflow')=='api-prompt-v1':return self.pipeline.public(s)
        result={k:copy.deepcopy(s[k]) for k in ('id','revision','state','brief','task','repair_count','repair_limit','candidate','issue','expires')}
        result['artifacts']=[{'ref':ref,'text':self.store.artifact_value(s['id'],ref)['payload']['text']} for ref in s['artifacts']]
        return result

    def get(self,run):
        with self.store.locked(run):
            s=self.store.load(run);self._validate(s);return self._public(s)

    def action(self,run,body,operation):
        with self.store.locked(run):
            api_run=self.store.load(run).get('workflow')=='api-prompt-v1'
        if api_run:return self.pipeline.action(run,body,operation)
        extra={'claim':{'worker_id','task_id','request_sha256'},'result':{'worker_id','task_id','request_sha256','text'},
               'fail':{'worker_id','task_id','request_sha256','reason'},'approve':{'candidate_sha256'},
               'rework':{'candidate_sha256','notes'},'cancel':set()}
        if operation not in extra:raise ContractError('지원하지 않는 작업입니다.')
        exact(body,{'action_id','revision'}|extra[operation]);identifier(body['action_id'])
        fp=digest({'operation':operation,'body':body})
        with self.store.locked(run):
            s=self.store.load(run);self._validate(s)
            if body['action_id'] in s['actions']:
                if s['actions'][body['action_id']]!=fp:raise Conflict('같은 동작 ID의 내용을 바꿀 수 없습니다.')
                return self._public(s)
            if type(body['revision']) is not int or body['revision']!=s['revision']:raise Conflict('현재 revision이 아닙니다.')
            if s['state'] in ('completed','cancelled'):raise Conflict('종료된 작업입니다.')
            task=s['task'];req=task['request']
            if operation in ('claim','result','fail'):
                identifier(body['worker_id']);identifier(body['task_id'])
                if s['state']!='awaiting_host' or body['task_id']!=req['id'] or body['request_sha256']!=req['sha256'] or s['expires']<=now():raise Conflict('현재 유효한 작업이 아닙니다.')
                if operation=='claim':
                    if task['phase'] not in ('pending','claimed') or task['worker_id'] not in (None,body['worker_id']):raise Conflict('다른 작업자가 선점했습니다.')
                    task.update(phase='claimed',worker_id=body['worker_id'])
                else:
                    if task['phase']!='claimed' or task['worker_id']!=body['worker_id']:raise Conflict('선점한 작업자만 전달할 수 있습니다.')
                    if operation=='fail':
                        text(body['reason'],1200);task['phase']='unknown';s.update(state='blocked',issue=body['reason'])
                    else:
                        text(body['text']);ref=self.store.artifact(s,'prompt',{'text':body['text']},s['artifacts'])
                        s['artifacts'].append(ref);s.update(candidate=ref['sha256'],state='awaiting_approval',issue=None);task['phase']='completed'
            elif operation in ('approve','rework'):
                if s['state']!='awaiting_approval' or body['candidate_sha256']!=s['candidate']:raise Conflict('현재 검토 후보가 아닙니다.')
                if operation=='approve':s['state']='completed'
                else:
                    text(body['notes'],1200)
                    if s['repair_count']>=s['repair_limit']:raise ContractError('보정 한도를 소진했습니다.')
                    s['repair_count']+=1;self._task(s,body['notes'])
            else:s['state']='cancelled'
            s['actions'][body['action_id']]=fp;self.store.commit(s,operation)
            return self._public(s)

    def export(self,run):
        with self.store.locked(run):
            api_run=self.store.load(run).get('workflow')=='api-prompt-v1'
            if api_run:return self.pipeline.export(run)
        s=self.get(run)
        if s['state']!='completed':raise Conflict('사용자가 확정한 결과만 내보냅니다.')
        return s['artifacts'][-1]['text'].encode('utf-8')
