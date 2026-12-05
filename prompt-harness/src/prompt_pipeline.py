"""Bounded API prompt workflow with an explicit human intent gate."""
import copy
from pathlib import Path
import re
import secrets
import threading
from src.harness_contracts import ContractError,Conflict,canonical,digest,exact,identifier,text,now
from src.harness_store import exclusive,read_json
from src.prompt_contract6 import COMMON,ROLES,STAGE_ROLES,schema,validate_output,validate_source_language,segments,selected,review_context,review_budget,approved_intent,draft_pair
from src.prompt_contract5 import approved_intent as legacy_draft_intent
from src.prompt_api import ResponsesClient,APIError
from src.prompt_contract6 import CONTRACT_VERSION,GroundingError,cited_evidence,validate_grounding
from src.prompt_references import build_profile,request_profile,public_profile,GUIDANCE,ReferenceLibraryError
from src import prompt_examples

WORKFLOW='api-prompt-v1'

class PromptPipeline:
    def __init__(self,owner,client=None):
        self.owner=owner;self.store=owner.store
        self.client=client or ResponsesClient(Path(__file__).resolve().parents[1])
        self.threads=set();self.mutex=threading.Lock()
    def status(self):return {**self.client.status(),'roles':list(ROLES),'normal_calls':7,'max_calls':8,'prompt_contract_version':7}
    def limit(self,s):return 8 if s.get('prompt_contract_version')==7 else 7
    def recover(self):
        for folder in self.store.root.iterdir():
            if not folder.is_dir() or not re.fullmatch('[0-9a-f]{32}',folder.name):continue
            try:
                with self.store.locked(folder.name,lock_name='.execution.lock'):
                    with self.store.locked(folder.name):
                        s=self.store.load(folder.name)
                        if s.get('workflow')!=WORKFLOW or s['state']!='running':continue
                        for call in s['calls']:
                            if call['phase']=='sending':call['phase']='unknown'
                        s.update(state='blocked',issue='interrupted_no_retry');self.store.commit(s,'pipeline_interrupted')
            except (ValueError,OSError,KeyError):continue
    def create(self,b):
        examples_first='examples_first' in b
        exact(b,{'action_id','brief','purpose','authorized'}|({'examples_first'} if examples_first else set()));identifier(b['action_id']);text(b['brief'],2000)
        if examples_first and b['examples_first'] is not True:raise ContractError('예시 선행 작업을 명시적으로 허가하세요.')
        if b['purpose'] not in ('image','video') or b['authorized'] is not True:raise ContractError('이미지/영상 용도와 최대'+('8' if examples_first else '7')+'회 API 호출을 직접 허가하세요.')
        identity=self.client.identity();fp=digest(b)
        with self.store.locked():
            path=self.store.root/'requests'/('api-'+b['action_id']+'.json')
            if path.exists():
                old=read_json(path)
                if old['sha256']!=fp:raise Conflict('같은 시작 ID의 입력을 바꿀 수 없습니다.')
                return self.owner.get(old['run_id'])
            reference_profile=build_profile(b['brief'],b['purpose'])
            run=secrets.token_hex(16);folder=self.store.folder(run);folder.mkdir()
            for name in ('events','artifacts','attempts'):(folder/name).mkdir()
            s={'schema_id':'HarnessRun','schema_version':1,'id':run,'revision':0,'workflow':WORKFLOW,
               'state':'running','active_stage':'enhance','brief':b['brief'],'purpose':b['purpose'],'prompt_contract_version':CONTRACT_VERSION,
               'identity':identity,'expires':now()+3600,'authorized':True,'max_calls':7,'calls':[],
               'repair_count':0,'repair_limit':1,'actions':{},'outputs':{},'artifacts':[],
               'candidate':None,'approved_intent':None,'selected_proposals':[],'approved_selection':None,'issue':None,
               'reference_profile':reference_profile,'reference_sha256':digest(reference_profile)}
            if examples_first:s.update(prompt_contract_version=7,active_stage='examples',max_calls=8,selected_example=None)
            self.store.commit(s,'api_start_authorized')
            exclusive(path,canonical({'run_id':run,'sha256':fp}))
        self.enqueue(run);return self.owner.get(run)
    def validate(self,s):
        for call in s['calls']:
            req=call['request'];saved=read_json(self.store.folder(s['id'])/'attempts'/('api-'+req['id']+'.json'))
            if saved!=req or req['sha256']!=digest({k:v for k,v in req.items() if k!='sha256'}):raise ContractError('API 원 요청이 변경됐습니다.')
        for ref in s['outputs'].values():self.store.artifact_value(s['id'],ref)
        if s.get('prompt_contract_version')==7:
            if s['max_calls']!=8 or len(s['calls'])>8:raise ContractError('예시 작업의 호출 한도가 다릅니다.')
            chosen=s.get('selected_example')
            if chosen is not None:
                if chosen!=prompt_examples.selection(s,self.payload(s,'examples'),chosen.get('index')):raise ContractError('선택한 예시가 변경됐습니다.')
                if s.get('reference_brief')!=prompt_examples.original(s):raise ContractError('선택 예시와 참고 문맥이 다릅니다.')
            elif any(stage!='examples' for stage in s['outputs']) or any(c['request']['stage']!='examples' for c in s['calls']):raise ContractError('예시를 선택하기 전에는 보강할 수 없습니다.')
        if s['approved_intent'] and s['approved_intent']!=s['outputs'].get('enhance'):raise ContractError('승인된 의도 결속 오류')
        if s.get('prompt_contract_version') in (4,5,6,7) and s['approved_intent']:
            snapshot=self.selection_snapshot(s)
            if s.get('approved_selection')!=snapshot:raise ContractError('승인 선택 결속 오류')
    def selection_snapshot(self,s):
        if s.get('prompt_contract_version') in (6,7):
            candidate=self.payload(s,'enhance')
            return {'candidate_sha256':s['outputs']['enhance']['sha256'],'original_sha256':digest(s['brief']),
                    'purpose':s['purpose'],'identity':s['identity'],'contract':s['prompt_contract_version'],
                    **({'selected_example':copy.deepcopy(s['selected_example'])} if s['prompt_contract_version']==7 else {}),
                    'intent':approved_intent(candidate),'draft':draft_pair(candidate)}
        if s.get('prompt_contract_version')==5:
            candidate=self.payload(s,'enhance')
            return {'candidate_sha256':s['outputs']['enhance']['sha256'],'original_sha256':digest(s['brief']),
                    'purpose':s['purpose'],'identity':s['identity'],'contract':5,
                    'intent':legacy_draft_intent(candidate),'draft':copy.deepcopy(candidate['draft'])}
        return {'candidate_sha256':s['outputs']['enhance']['sha256'],'original_sha256':digest(s['brief']),
                'purpose':s['purpose'],'identity':s['identity'],'contract':4,
                'intent':selected(self.payload(s,'enhance'),s['selected_proposals'],allow_conflicts=bool(self.payload(s,'enhance')['questions']))}
    def payload(self,s,stage):return self.store.artifact_value(s['id'],s['outputs'][stage])['payload']['result']
    def public_output(self,s,stage):
        ref=s['outputs'][stage];payload=self.store.artifact_value(s['id'],ref)['payload']
        value=copy.deepcopy(payload['result'])
        if stage=='enhance' and s.get('prompt_contract_version')==4:
            value['enhanced_prompt']='\n'.join(r['text'] for r in value['requirements'])
        return {'ref':ref,'value':value,'citations':payload.get('citations',{})}
    def public(self,s):
        return {**{k:copy.deepcopy(s[k]) for k in ('id','revision','workflow','state','active_stage','brief','purpose','candidate','issue','repair_count','repair_limit','expires')},
                'budget':{'used':len(s['calls']),'limit':self.limit(s)},'model':s['identity']['model'],
                'selected_example':copy.deepcopy(s.get('selected_example')),
                'prompt_contract_version':s.get('prompt_contract_version',1),
                'selected_proposals':s.get('selected_proposals',[]),
                'enhancement_references':public_profile(s),
                'calls':[{'stage':c['request']['stage'],'role':c['request']['role'],'phase':c['phase'],'issue':c.get('issue')} for c in s['calls']],
                'outputs':{k:self.public_output(s,k) for k in s['outputs']},
                'task':None,'artifacts':[]}
    def action(self,run,b,op):
        if op not in ('example_select','intent_select','intent_approve','cancel'):raise ContractError('API 작업은 수동 결과·승인 우회를 받지 않습니다.')
        exact(b,{'action_id','revision'}|({'candidate_sha256','example_index'} if op=='example_select' else {'candidate_sha256'} if op=='intent_approve' else {'selected_proposals'} if op=='intent_select' else set()));identifier(b['action_id'])
        fp=digest({'operation':op,'body':b});enqueue=False
        with self.store.locked(run):
            s=self.store.load(run);self.validate(s)
            if b['action_id'] in s['actions']:
                if s['actions'][b['action_id']]!=fp:raise Conflict('같은 동작의 내용을 바꿀 수 없습니다.')
                return self.public(s)
            if type(b['revision']) is not int or b['revision']!=s['revision'] or s['state'] in ('completed','cancelled'):raise Conflict('현재 작업 상태가 아닙니다.')
            if op=='cancel':s['state']='cancelled'
            elif op=='example_select':
                if s.get('prompt_contract_version')!=7 or s['state']!='awaiting_approval' or s['active_stage']!='examples' or s['expires']<=now():raise Conflict('현재 유효한 예시 선택 단계가 아닙니다.')
                if b['candidate_sha256']!=s['candidate'] or s['candidate']!=prompt_examples.candidate(s):raise Conflict('현재 예시 후보가 아닙니다.')
                chosen=prompt_examples.selection(s,self.payload(s,'examples'),b['example_index'])
                effective={**s,'selected_example':chosen}
                reference_brief=prompt_examples.original(effective)
                profile=build_profile(reference_brief,s['purpose'])
                s.update(selected_example=chosen,reference_brief=reference_brief,reference_profile=profile,reference_sha256=digest(profile),state='running',active_stage='enhance',candidate=None);enqueue=True
            else:
                if s.get('prompt_contract_version') not in (6,7):raise Conflict('이전 계약의 작업입니다. 조건 목록을 확인할 새 작업을 시작하세요.')
                if op=='intent_select':raise ContractError('완성된 포지티브·네거티브 전체를 한 번에 확인하고 승인하세요.')
                if s['state']!='awaiting_approval' or s['active_stage']!='enhance' or s['expires']<=now():raise Conflict('현재 유효한 의도 후보가 아닙니다.')
                if b['candidate_sha256']!=s['candidate'] or s['candidate']!=digest(self.selection_snapshot(s)):raise Conflict('현재 유효한 의도 후보가 아닙니다.')
                if self.payload(s,'enhance')['questions']:raise ContractError('미해결 질문이 있습니다. 요구를 보완해 새 작업을 시작하세요.')
                s['approved_intent']=copy.deepcopy(s['outputs']['enhance'])
                s['approved_selection']=self.selection_snapshot(s)
                s.update(state='running',active_stage='compose',candidate=None);enqueue=True
            s['actions'][b['action_id']]=fp;self.store.commit(s,'api_'+op);result=self.public(s)
        if enqueue:self.enqueue(run)
        return result
    def enqueue(self,run):
        thread=threading.Thread(target=self._worker,args=(run,),name='prompt-'+run[:8],daemon=False)
        with self.mutex:self.threads.add(thread)
        thread.start()
    def close(self):
        for thread in list(self.threads):thread.join(100)
        if any(t.is_alive() for t in self.threads):raise RuntimeError('API worker 정리 미확인')
    def context(self,s,stage):
        original=prompt_examples.original(s) if s.get('prompt_contract_version')==7 else s['brief']
        result={'purpose':s['purpose'],'original':original,'original_segments':segments(original),'contract_version':s.get('prompt_contract_version',6)}
        if stage=='examples':return result,[]
        if s.get('prompt_contract_version')==7:
            if s.get('selected_example') is None:raise ContractError('먼저 예시 하나를 선택하세요.')
            result['selected_example']=copy.deepcopy(s['selected_example'])
        if stage=='enhance':
            profile=request_profile(s)
            if profile is not None:result['reference_library']=profile
            return result,[]
        if not s['approved_intent']:raise ContractError('사용자의 의도 승인이 필요합니다.')
        result.update(approved_intent=copy.deepcopy(s['approved_selection']['intent']),approved_intent_sha256=digest(s['approved_selection']))
        result['approved_draft']=copy.deepcopy(s['approved_selection']['draft'])
        ids=[v['id'] for v in result['approved_intent']['requirements']]
        if stage!='compose':
            source='refine' if 'refine' in s['outputs'] else 'compose'
            result.update(source_pair=self.payload(s,source),source_sha256=s['outputs'][source]['sha256'])
        if stage=='refine':result['review_report']=self.payload(s,'review1')
        if stage=='translate':ids=[u['id'] for u in result['source_pair']['units']]
        if stage=='review3':
            result.update(english_pair=self.payload(s,'translate'),translation_sha256=s['outputs']['translate']['sha256'])
        if stage.startswith('review'):
            result['review_stage']=stage
            result['review_items'],result['review_checks']=review_context(result,stage)
            ids=[p['id'] for p in result['review_checks']]
        return result,ids
    def _worker(self,run):
        try:
            with self.store.locked(run,lock_name='.execution.lock'):
                while self._step(run):pass
        except Conflict:pass
        finally:
            with self.mutex:self.threads.discard(threading.current_thread())
    def _step(self,run):
        with self.store.locked(run):
            s=self.store.load(run)
            if s['state']!='running':return False
            if s.get('prompt_contract_version') not in (6,7):
                s.update(state='blocked',issue='legacy_prompt_contract');self.store.commit(s,'api_hold');return False
            self.validate(s);stage=s['active_stage']
            if s['expires']<=now() or len(s['calls'])>=self.limit(s):
                s.update(state='blocked',issue='grant_expired_or_call_limit');self.store.commit(s,'api_hold');return False
            if any(c['request']['stage']==stage for c in s['calls']):
                s.update(state='blocked',issue='reserved_call_no_retry');self.store.commit(s,'api_hold');return False
            try:context,ids=self.context(s,stage)
            except ReferenceLibraryError:
                s.update(state='blocked',issue='reference_profile_invalid');self.store.commit(s,'api_reference_hold');return False
            if stage.startswith('review'):
                try:review_budget(context['review_checks'])
                except GroundingError as error:
                    s.update(state='blocked',issue=error.code);self.store.commit(s,'api_preflight_hold');return False
            binding=digest({'stage':stage,'context':context})
            korean=bool(re.search('[가-힣]',s['brief']))
            language_note='\n이번 단계의 보강 요약·조건·제안·질문과 번역 전 프롬프트는 한국어로 작성하세요. 영어 번역은 translate 단계에서만 수행합니다.' if korean and stage in ('enhance','compose','refine') else ''
            reference_note='\n'+GUIDANCE if stage=='enhance' and 'reference_library' in context else ''
            role='intent_enhancer' if stage=='examples' else STAGE_ROLES[stage]
            instructions=prompt_examples.ROLE if stage=='examples' else ROLES[role]
            if stage=='enhance' and s.get('prompt_contract_version')==7:instructions+='\n'+prompt_examples.ENHANCEMENT_NOTE
            req={'id':secrets.token_hex(16),'run_id':run,'stage':stage,'role':role,
                 'identity':s['identity'],'context':context,'binding_sha256':binding,
                 'instructions':COMMON+'\n'+instructions+reference_note+language_note,'schema':prompt_examples.schema(binding) if stage=='examples' else schema(stage,binding,s['purpose'],ids,context.get('review_checks'),source_korean=korean)}
            req['sha256']=digest(req)
            exclusive(self.store.folder(run)/'attempts'/('api-'+req['id']+'.json'),canonical(req))
            s['calls'].append({'request':req,'phase':'sending'})
            self.store.commit(s,'api_send_intent')
        output=None
        try:
            output,receipt=self.client.execute(req)
            if stage=='examples':prompt_examples.validate_examples(output,req['schema'],req['context']['original'])
            else:
                validate_output(stage,output,req['schema'],ids)
                validate_source_language(stage,output,req['context']['original'])
                validate_grounding(stage,output,req['context'])
        except Exception as error:
            with self.store.locked(run):
                live=self.store.load(run);call=live['calls'][-1]
                call.update(phase='invalid' if output is not None else 'unknown' if not isinstance(error,APIError) or error.unknown else 'failed',
                            issue=error.code if isinstance(error,(APIError,GroundingError)) else 'output_contract' if output is not None else 'outcome_unknown')
                if output is not None:
                    raw=canonical(output)
                    if len(raw)<=1_000_000:exclusive(self.store.folder(run)/'attempts'/('invalid-'+req['id']+'.json'),raw)
                if live['state']!='cancelled':live.update(state='blocked',issue=call['issue'])
                self.store.commit(live,'api_failed_no_retry')
            return False
        with self.store.locked(run):
            live=self.store.load(run);call=live['calls'][-1]
            payload={'stage':stage,'request_sha256':req['sha256'],'result':output,'receipt':receipt}
            if stage.startswith('review'):payload['citations']=cited_evidence(output,req['context'])
            ref=self.store.artifact(live,'prompt',payload,list(live['outputs'].values()))
            live['outputs'][stage]=ref;live['artifacts'].append(ref);call['phase']='completed'
            if live['state']=='cancelled':self.store.commit(live,'api_late_result_preserved');return False
            next_stage={'compose':'review1','refine':'review2','translate':'review3'}.get(stage)
            if stage=='examples':
                live.update(state='awaiting_approval',candidate=prompt_examples.candidate(live))
            elif stage=='enhance':
                live.update(state='awaiting_approval');live['candidate']=digest(self.selection_snapshot(live))
            elif stage in ('compose','refine') and output['status']=='needs_new_intent':
                live.update(state='blocked',issue='needs_new_intent');next_stage=None
            elif stage=='translate' and output['status']=='unverified':
                live.update(state='blocked',issue='translation_unverified');next_stage=None
            elif stage=='review1':
                if output['verdict']=='fail' and output['repairability']=='within_approved' and all(c['verdict']!='unverified' for c in output['checks']):next_stage='refine';live['repair_count']=1
                elif output['verdict']=='pass':next_stage='review2'
                else:live.update(state='blocked',issue='review1_'+output['verdict'])
            elif stage in ('review2','review3'):
                if output['verdict']!='pass':live.update(state='blocked',issue=stage+'_'+output['verdict'])
                elif stage=='review2':next_stage='translate'
                else:live.update(state='completed',candidate=live['outputs']['translate']['sha256'])
            if next_stage and live['state']=='running':live['active_stage']=next_stage
            self.store.commit(live,'api_'+stage+'_completed')
            return live['state']=='running'
    def export(self,run):
        s=self.store.load(run);self.validate(s)
        if s['state']!='completed' or self.payload(s,'review3')['verdict']!='pass':raise Conflict('번역 의미 검토가 통과한 결과만 내보냅니다.')
        value=self.payload(s,'translate')
        return ('Positive prompt:\n'+value['positive']+'\n\nNegative prompt:\n'+value['negative']+'\n').encode('utf-8')
