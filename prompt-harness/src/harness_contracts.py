"""Small, closed contracts for the unconnected text harness."""
import hashlib
import json
import re
import time

STAGES=('prompt','examples','enhance','compose','review1','refine','review2','translate','review3')
STATES={'running','awaiting_host','awaiting_approval','blocked','cancelled','completed'}

class ContractError(ValueError):pass
class Conflict(ValueError):pass

def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')

def digest(value):
    return hashlib.sha256(value if isinstance(value,bytes) else canonical(value)).hexdigest()

def exact(value,keys):
    if not isinstance(value,dict) or set(value)!=set(keys):raise ContractError('입력 항목이 계약과 다릅니다.')

def identifier(value):
    if not isinstance(value,str) or not re.fullmatch('[0-9a-f]{32}',value):raise ContractError('식별자를 확인하세요.')
    return value

def text(value,maximum=8000):
    if not isinstance(value,str) or not value.strip() or '\x00' in value or len(value)>maximum:raise ContractError('텍스트 내용·길이를 확인하세요.')
    return value

def now():return time.time()

def envelope(run_id,artifact_id,stage,payload,refs):
    if stage!='prompt':raise ContractError('지원하지 않는 산출물 단계입니다.')
    return {'schema_id':'TextArtifact','schema_version':1,'artifact_id':artifact_id,'run_id':run_id,
            'stage':stage,'input_refs':refs,'payload':payload,'producer_revision':'harness-base-v1'}
