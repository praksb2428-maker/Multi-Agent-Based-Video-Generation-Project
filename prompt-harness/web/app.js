'use strict';
const PROMPT_CONTRACT=6;
const draftContract=v=>[PROMPT_CONTRACT,7].includes(v.prompt_contract_version);
const $=id=>document.getElementById(id),id=()=>crypto.randomUUID().replaceAll('-','');
let boot=null,run=null,busy=false,timer=null;let worker=sessionStorage.getItem('prompt-harness-worker');
let selectedExampleIndex=null;

if(!worker||! /^[0-9a-f]{32}$/.test(worker)){worker=id();sessionStorage.setItem('prompt-harness-worker',worker);}
async function api(path,body){const r=await fetch(path,{method:body?'POST':'GET',headers:body?{'Content-Type':'application/json','X-CSRF-Token':boot.csrf}:{},body:body?JSON.stringify(body):undefined});const v=await r.json();if(!r.ok)throw Error(v.error);return v;}
function pipelineGuidance(){
 if(!run||run.workflow!=='api-prompt-v1')return;
 const questions=run.outputs.enhance?.value.questions||[],awaiting=run.state==='awaiting_approval'&&run.active_stage!=='examples',blocked=awaiting&&questions.length>0,legacy=!draftContract(run);
 $('intent-blocker').hidden=!(awaiting&&(legacy||blocked));
 $('intent-blocker').textContent=awaiting&&legacy?'이전 승인 계약의 작업이므로 여기서 이어서 승인할 수 없습니다. 원문을 확인해 새 작업을 시작하세요.':blocked?'승인할 수 없는 이유: 추가 확인 질문이 남아 있습니다. '+questions.join(' / ')+' 질문의 답을 원래 프롬프트에 포함해 새 작업을 시작하세요. 추가 조건이 없다면 그 뜻을 명시하세요.':'';
 $('english-progress').textContent=run.state==='completed'?'검토를 통과한 영어 결과입니다.':awaiting?(legacy?'이전 계약의 대기 작업입니다. 영어 변환을 진행하려면 새 작업을 시작하세요.':blocked?'추가 확인이 남아 영어 변환을 아직 시작하지 않았습니다.':'두 완성안을 승인하면 검토와 영어 변환을 시작합니다.'):run.state==='running'?'현재 '+run.active_stage+' 단계 진행 중입니다. 3차 의미 검토 통과 후 영어 결과가 표시됩니다.':run.state==='blocked'?'작업이 중단되어 최종 영어 결과를 제공할 수 없습니다. 상단 단계와 오류 내용을 확인하세요.':'종료된 작업입니다.';
 if(run.state==='awaiting_approval'&&run.active_stage==='examples')$('english-progress').textContent='예시 하나를 선택해 보강한 뒤 두 완성안을 확인·승인하면 영어 변환을 시작합니다.';
}
function controls(){for(const b of document.querySelectorAll('button'))b.disabled=busy||!boot;for(const name of ['api-create','api-enhance'])$(name).disabled=busy||!boot?.prompt_pipeline?.configured||!$('api-authorize').checked;$('example-select').disabled=true;if(!run)return;if(run.workflow==='api-prompt-v1'){pipelineGuidance();$('example-select').disabled=busy||run.prompt_contract_version!==7||run.state!=='awaiting_approval'||run.active_stage!=='examples'||selectedExampleIndex===null;$('intent-approve').disabled=busy||!draftContract(run)||run.active_stage==='examples'||run.state!=='awaiting_approval'||!$('intent-confirm').checked||Boolean(run.outputs.enhance?.value.questions.length)||!run.outputs.enhance?.value.draft?.positive?.trim()||!run.outputs.enhance?.value.draft?.negative?.trim();$('api-cancel').disabled=busy||['completed','cancelled'].includes(run.state);exampleControls();return;}const state=run.state;for(const name of ['submit'])$(name).disabled=busy||state!=='awaiting_host'||(run.task.worker_id&&run.task.worker_id!==worker);$('approve').disabled=busy||state!=='awaiting_approval';$('rework').disabled=busy||state!=='awaiting_approval'||run.repair_count>=run.repair_limit;$('cancel').disabled=busy||['completed','cancelled'].includes(state);}
function render(v){clearTimeout(timer);if(v.workflow==='api-prompt-v1')return renderPipeline(v);$('api-work').hidden=true;run=v;$('work').hidden=false;$('run-id').value=v.id;localStorage.setItem('prompt-harness-run',v.id);$('status').textContent=v.id+' · revision '+v.revision+' · '+v.state;$('issue').textContent=v.issue||'';$('task').textContent=JSON.stringify(v.task.request,null,2);$('history').replaceChildren();for(const a of v.artifacts){const p=document.createElement('pre');p.textContent=a.text;$('history').append(p);}$('export').hidden=v.state!=='completed';$('export').href='/api/runs/'+v.id+'/export';controls();}
async function perform(action){if(busy||!boot)return;busy=true;controls();$('error').hidden=true;try{await action();}catch(e){$('error').hidden=false;$('error').textContent=e.message;}finally{busy=false;controls();}}
function actionBody(){return {action_id:id(),revision:run.revision};}
function taskBody(){return {...actionBody(),task_id:run.task.request.id,request_sha256:run.task.request.sha256,worker_id:worker};}
$('create-form').onsubmit=e=>{e.preventDefault();perform(async()=>{render(await api('/api/runs',{action_id:id(),brief:$('brief').value,repair_limit:Number($('limit').value)}));$('result').value='';$('notes').value='';});};
$('restore-form').onsubmit=e=>{e.preventDefault();perform(async()=>render(await api('/api/runs/'+$('run-id').value)));};
$('result-form').onsubmit=e=>{e.preventDefault();perform(async()=>{const result=$('result').value;if(run.task.phase==='pending')render(await api('/api/runs/'+run.id+'/claim',taskBody()));render(await api('/api/runs/'+run.id+'/result',{...taskBody(),text:result}));});};
$('approve').onclick=()=>perform(async()=>render(await api('/api/runs/'+run.id+'/approve',{...actionBody(),candidate_sha256:run.candidate})));
$('rework').onclick=()=>perform(async()=>{render(await api('/api/runs/'+run.id+'/rework',{...actionBody(),candidate_sha256:run.candidate,notes:$('notes').value}));$('result').value='';});
$('cancel').onclick=()=>perform(async()=>render(await api('/api/runs/'+run.id+'/cancel',actionBody())));
(async()=>{try{boot=await api('/api/bootstrap');$('api-config').textContent=boot.prompt_pipeline?.configured?'서버 텍스트 모델: '+boot.prompt_pipeline.model:'서버의 OPENAI_API_KEY와 OPENAI_TEXT_MODEL 설정이 필요합니다.';const prior=localStorage.getItem('prompt-harness-run');if(prior)render(await api('/api/runs/'+prior));}catch(e){$('error').hidden=false;$('error').textContent=e.message;}finally{controls();}})();

function renderPipeline(v){
 clearTimeout(timer);const changed=run?.id!==v.id||run?.candidate!==v.candidate;run=v;
 if(changed){$('intent-confirm').checked=false;selectedExampleIndex=null;}
 $('work').hidden=true;$('api-work').hidden=false;$('run-id').value=v.id;localStorage.setItem('prompt-harness-run',v.id);
 $('status').textContent=v.id+' · revision '+v.revision+' · '+v.state;
 $('api-stage').textContent=v.active_stage+' · '+v.state+' · API '+v.budget.used+'/'+v.budget.limit+(v.issue?' · '+(v.issue==='review_plan_too_large'?'검토 항목이 너무 많습니다. 조건을 통합해 새 작업을 시작하세요.':v.issue):'');
 const intent=v.outputs.enhance?.value;$('enhanced').textContent=intent?.enhanced_prompt||'보강 결과 대기';
 $('intent-details').textContent=intent?(draftContract(v)?'의도: '+intent.intent_summary+'\n\n승인할 조건 (목록 밖 조건은 추가하지 않습니다):\n'+intent.requirements.map(r=>r.id+' · '+(r.polarity==='positive'?'포지티브(포함)':'네거티브(제외)')+': '+r.text).join('\n')+'\n\n가정: '+JSON.stringify(intent.assumptions)+'\n확인할 질문: '+JSON.stringify(intent.questions):'이전 작업 기록입니다. 조건 목록을 확인할 새 작업을 시작하세요.') :'';
 $('intent-review').hidden=!intent;
 renderExamples(v);
 $('draft-positive').textContent=intent?.draft?.positive||'';
 $('draft-negative').textContent=intent?.draft?.negative||'';
 $('draft-pair').hidden=!intent?.draft;
 if(intent&&draftContract(v)){
  $('enhanced').textContent='입력 주제: '+v.brief;
  $('intent-details').textContent='의도: '+intent.intent_summary+'\n\n아래 포지티브·네거티브 전체가 한 번에 승인됩니다.\n추가한 연출·제외 조건: '+(intent.proposals||[]).map(p=>p.text).join(' / ')+'\n확인할 질문: '+JSON.stringify(intent.questions);
 }
 $('pipeline-history').replaceChildren();for(const [stage,a]of Object.entries(v.outputs)){if(stage==='enhance'||stage==='examples')continue;const d=document.createElement('details'),summary=document.createElement('summary'),pre=document.createElement('pre');summary.textContent=stage;pre.textContent=JSON.stringify(a.value,null,2)+(Object.keys(a.citations||{}).length?'\n\n실제 인용(서버 확인):\n'+JSON.stringify(a.citations,null,2):'');d.append(summary,pre);$('pipeline-history').append(d);}
 const en=v.outputs.translate?.value;$('english-final').textContent=v.state==='completed'&&en?'Positive prompt:\n'+en.positive+'\n\nNegative prompt:\n'+en.negative:'';
 $('english-export').hidden=v.state!=='completed';$('english-export').href='/api/runs/'+v.id+'/export';controls();
 if(v.state==='running')timer=setTimeout(async()=>{const wanted=v.id;try{const latest=await api('/api/runs/'+wanted);if(run?.id===wanted)render(latest);}catch(e){$('error').hidden=false;$('error').textContent=e.message;}},700);
}
function renderExamples(v){
 const examples=v.outputs.examples?.value.examples||[],chosen=v.selected_example;
 $('examples-panel').hidden=v.prompt_contract_version!==7;
 $('example-options').hidden=Boolean(chosen);
 $('example-select').hidden=Boolean(chosen);
 $('example-status').textContent=chosen?'선택한 예시 '+(chosen.index+1)+': '+chosen.title+'\n'+chosen.description+'\n이 방향을 보강한 두 완성안은 별도로 확인·승인합니다.':v.state==='running'?'GPT가 서로 다른 예시 4개를 작성하고 있습니다.':v.state==='blocked'?'예시 작업이 중단됐습니다. 상단 오류를 확인하세요.':'예시 4개 중 하나를 선택한 뒤 보강 버튼을 누르세요.';
 $('example-choices').replaceChildren();
 examples.forEach((example,index)=>{
  const label=document.createElement('label'),radio=document.createElement('input'),title=document.createElement('strong'),description=document.createElement('p');
  label.className='example-card';radio.type='radio';radio.name='prompt-example';radio.id='example-option-'+index;radio.value=String(index);radio.checked=selectedExampleIndex===index;
  radio.disabled=busy||v.state!=='awaiting_approval'||v.active_stage!=='examples'||Boolean(chosen);
  radio.onchange=()=>{selectedExampleIndex=index;controls();};title.textContent=(index+1)+'. '+example.title;description.textContent=example.description;
  label.append(radio,title,description);$('example-choices').append(label);
 });
}
function exampleControls(){
 const locked=busy||!run||run.active_stage!=='examples'||run.state!=='awaiting_approval';
 for(const label of $('example-choices').children||[])if(label.children?.[0])label.children[0].disabled=locked;
}
$('api-authorize').onchange=controls;$('intent-confirm').onchange=controls;
$('api-form').onsubmit=e=>{e.preventDefault();const examplesFirst=e.submitter?.id!=='api-enhance';perform(async()=>{if(!$('api-authorize').checked)throw Error('API 전송과 호출 범위를 직접 허가하세요.');const body={action_id:id(),brief:$('original').value,purpose:$('purpose').value,authorized:true};if(examplesFirst)body.examples_first=true;render(await api('/api/prompt-runs',body));$('api-authorize').checked=false;});};
$('example-select').onclick=()=>perform(async()=>{if(selectedExampleIndex===null||run?.active_stage!=='examples'||run?.state!=='awaiting_approval')throw Error('예시 하나를 직접 선택하세요.');render(await api('/api/runs/'+run.id+'/example_select',{...actionBody(),candidate_sha256:run.candidate,example_index:selectedExampleIndex}));});
$('intent-approve').onclick=()=>perform(async()=>{if(!$('intent-confirm').checked)throw Error('의도를 직접 확인하세요.');render(await api('/api/runs/'+run.id+'/intent_approve',{...actionBody(),candidate_sha256:run.candidate}));});
$('api-cancel').onclick=()=>perform(async()=>render(await api('/api/runs/'+run.id+'/cancel',actionBody())));
