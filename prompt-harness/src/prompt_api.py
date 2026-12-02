"""Fixed Responses API, server-only key, bounded output and no retries."""
import json
import os
from pathlib import Path
import re
import urllib.error
import urllib.request
from src.harness_contracts import ContractError,canonical

class APIError(ValueError):
    def __init__(self,code,status=None,unknown=False):
        self.code=code;self.status=status;self.unknown=unknown
        super().__init__(f'API 실행 중단: {code}'+(f' (HTTP {status})' if status else ''))

def settings(root):
    local={};path=Path(root)/'.env'
    if path.exists():
        if path.is_symlink() or path.stat().st_size>16000:raise ContractError('서버 환경 파일을 확인하세요.')
        for raw in path.read_text(encoding='utf-8-sig').splitlines():
            line=raw.strip()
            if not line or line.startswith('#'):continue
            key,sep,value=line.partition('=')
            if sep and key.strip() in ('OPENAI_API_KEY','OPENAI_TEXT_MODEL'):
                key=key.strip()
                if key in local:raise ContractError('서버 환경 항목이 중복되었습니다.')
                local[key]=value.strip().strip('"\'')
    key=os.environ.get('OPENAI_API_KEY',local.get('OPENAI_API_KEY','')).strip()
    model=os.environ.get('OPENAI_TEXT_MODEL',local.get('OPENAI_TEXT_MODEL','')).strip()
    if model and not re.fullmatch('[A-Za-z0-9][A-Za-z0-9._:-]{0,149}',model):raise ContractError('서버 텍스트 모델 설정을 확인하세요.')
    if key and (len(key)>512 or any(c.isspace() for c in key)):raise ContractError('서버 API 키 설정을 확인하세요.')
    return key,model

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):return None

class ResponsesClient:
    def __init__(self,root,opener=None):
        self.root=Path(root)
        self.opener=opener or urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def status(self):
        try:
            key,model=settings(self.root)
            return {'configured':bool(key and model),'model':model or None,'provider':'OpenAI','max_calls':7}
        except ValueError:return {'configured':False,'model':None,'provider':'OpenAI','max_calls':7}
    def identity(self):
        key,model=settings(self.root)
        return self._identity(key,model)
    def _identity(self,key,model):
        if not key or not model:raise ContractError('서버에 OPENAI_API_KEY와 OPENAI_TEXT_MODEL을 설정하세요.')
        # Stable keyed fingerprint; neither the API key nor an unkeyed key hash
        # is saved. The random salt stays in the server's ignored workspace.
        import hmac,hashlib
        if not hasattr(self,'_binding_salt'):
            directory=self.root/'workspace'
            if directory.is_symlink():raise ContractError('서버 설정 경로를 확인하세요.')
            directory.mkdir(exist_ok=True)
            path=directory/'.api-binding-salt'
            if not path.exists():
                try:
                    with path.open('xb') as stream:stream.write(os.urandom(32))
                except FileExistsError:pass
            if path.is_symlink() or path.stat().st_size!=32:raise ContractError('서버 설정 결속 파일을 확인하세요.')
            self._binding_salt=path.read_bytes()
        return {'model':model,'account_binding':hmac.new(self._binding_salt,key.encode(),hashlib.sha256).hexdigest()}
    def execute(self,request):
        key,model=settings(self.root)
        if self._identity(key,model)!=request['identity']:raise APIError('configuration_changed')
        body={'model':model,'store':False,'instructions':request['instructions'],
              'input':[{'role':'user','content':canonical(request['context']).decode()}],
              'tools':[],'tool_choice':'none','max_output_tokens':6000,
              'text':{'format':{'type':'json_schema','name':'prompt_'+request['stage'],'strict':True,'schema':request['schema']}}}
        req=urllib.request.Request('https://api.openai.com/v1/responses',data=canonical(body),
                                   headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},method='POST')
        try:
            with self.opener.open(req,timeout=90) as response:
                raw=response.read(1_000_001)
            if len(raw)>1_000_000:raise APIError('response_too_large',unknown=True)
            data=json.loads(raw)
            if data.get('status')!='completed':raise APIError('response_incomplete',unknown=True)
            texts=[]
            for item in data.get('output',[]):
                if item.get('type')=='message':
                    for part in item.get('content',[]):
                        if part.get('type')=='refusal':raise APIError('refusal')
                        if part.get('type')=='output_text':texts.append(part.get('text',''))
            if len(texts)!=1:raise APIError('output_contract')
            value=json.loads(texts[0])
            usage={k:v for k,v in (data.get('usage') or {}).items() if k in ('input_tokens','output_tokens','total_tokens') and type(v) is int and v>=0}
            return value,{'response_id':data.get('id'),'model':data.get('model'),'usage':usage}
        except urllib.error.HTTPError as error:
            code='http_error'
            try:
                detail=json.loads(error.read(32000)).get('error',{}).get('code')
                if detail in ('insufficient_quota','rate_limit_exceeded','invalid_api_key','model_not_found'):code=detail
            except Exception:pass
            finally:error.close()
            raise APIError(code,error.code) from None
        except APIError:raise
        except (PermissionError,urllib.error.URLError) as error:
            reason=getattr(error,'reason',error)
            code='network_access_denied' if isinstance(reason,PermissionError) or getattr(reason,'winerror',None)==10013 else 'outcome_unknown'
            # Even with a known local cause, do not assume the provider did not
            # receive a request or permit an automatic replay of a paid call.
            raise APIError(code,unknown=True) from None
        except Exception:raise APIError('outcome_unknown',unknown=True) from None
