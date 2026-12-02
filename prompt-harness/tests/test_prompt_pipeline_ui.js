'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const code=fs.readFileSync('web/app.js','utf8'),tick=()=>new Promise(resolve=>setImmediate(resolve));
function page(configured=true){
 const elements=new Map(),calls=[];
 const node=()=>({value:'',checked:false,hidden:false,disabled:false,textContent:'',children:[],replaceChildren(){this.children=[];},append(...v){this.children.push(...v);}});
 const document={getElementById(id){if(!elements.has(id))elements.set(id,node());return elements.get(id);},querySelectorAll(){return [...elements.values()];},createElement:node};
 const context=vm.createContext({document,setTimeout:()=>1,clearTimeout(){},crypto:{randomUUID:()=> 'a'.repeat(32)},sessionStorage:{getItem:()=>null,setItem(){}},localStorage:{getItem:()=>null,setItem(){}},fetch:async(path,options)=>{calls.push({path,options});return {ok:true,json:async()=>({csrf:'synthetic',prompt_pipeline:{configured,model:'synthetic-model'}})};}});
 vm.runInContext(code,context);return {elements,calls,context};
}
function run(state='awaiting_approval'){
 return {id:'a'.repeat(32),revision:2,workflow:'api-prompt-v1',prompt_contract_version:6,state,active_stage:'enhance',purpose:'image',budget:{used:1,limit:7},candidate:'b'.repeat(64),outputs:{enhance:{value:{draft:{positive:'사실적인 제품 사진',negative:'추가 컵'},intent_summary:'의도',requirements:[{id:'R1',text:'사실적인 제품 사진',polarity:'positive'},{id:'R2',text:'추가 컵',polarity:'negative'}],assumptions:[],questions:[]}}}};
}
test('API start needs explicit checkbox and configured server without sending keys',async()=>{
 const p=page();await tick();assert.equal(p.elements.get('api-create').disabled,true);
 p.elements.get('api-authorize').checked=true;p.elements.get('api-authorize').onchange();assert.equal(p.elements.get('api-create').disabled,false);
 const q=page(false);await tick();q.elements.get('api-authorize').checked=true;q.elements.get('api-authorize').onchange();assert.equal(q.elements.get('api-create').disabled,true);
 assert.equal(p.calls.length,1);assert.equal(q.calls.length,1);
});
test('review history distinguishes model reasoning from server-resolved quotes',async()=>{
 const p=page();await tick();const v=run('completed');
 v.outputs.review1={value:{checks:[{id:'purpose',evidence:'설명문',citation_ids:['R1']}]},citations:{purpose:[{id:'R1',source_quote:'사실적인 제품 사진',target_quote:'사실적인 제품 사진'}]}};
 vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 const pre=p.elements.get('pipeline-history').children[0].children[1].textContent;
 assert.match(pre,/설명문/);assert.match(pre,/실제 인용\(서버 확인\)/);assert.match(pre,/source_quote/);assert.match(pre,/사실적인 제품 사진/);
});
test('human intent gate starts unchecked and unresolved questions keep it disabled',async()=>{
 const p=page();await tick();vm.runInContext('render('+JSON.stringify(run())+')',p.context);
 assert.equal(p.elements.get('intent-approve').disabled,true);
 p.elements.get('intent-confirm').checked=true;p.elements.get('intent-confirm').onchange();assert.equal(p.elements.get('intent-approve').disabled,false);
 const unresolved=run();unresolved.outputs.enhance.value.questions=['확인 필요'];vm.runInContext('render('+JSON.stringify(unresolved)+')',p.context);
 assert.equal(p.elements.get('intent-approve').disabled,true);
});
test('failed semantic review hides final export even when translation exists',async()=>{
 const p=page();await tick();const failed=run('blocked');failed.outputs.translate={value:{positive:'English positive',negative:'English negative'}};
 vm.runInContext('render('+JSON.stringify(failed)+')',p.context);
 assert.equal(p.elements.get('english-export').hidden,true);assert.equal(p.elements.get('english-final').textContent,'');
 failed.state='completed';vm.runInContext('render('+JSON.stringify(failed)+')',p.context);
 assert.equal(p.elements.get('english-export').hidden,false);assert.match(p.elements.get('english-final').textContent,/English positive/);
});
test('approval shows included and excluded clauses and blocks legacy approval',async()=>{
 const p=page();await tick();vm.runInContext('render('+JSON.stringify(run())+')',p.context);
 assert.equal(p.elements.get('draft-positive').textContent,'사실적인 제품 사진');
 assert.equal(p.elements.get('draft-negative').textContent,'추가 컵');
 const legacy=run();delete legacy.prompt_contract_version;vm.runInContext('render('+JSON.stringify(legacy)+')',p.context);
 p.elements.get('intent-confirm').checked=true;p.elements.get('intent-confirm').onchange();
 assert.equal(p.elements.get('intent-approve').disabled,true);assert.match(p.elements.get('intent-details').textContent,/새 작업/);
});
test('approval requires both completed draft bodies and has no per-proposal selectors',async()=>{
 const p=page();await tick();const v=run();vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 assert.equal(p.elements.has('proposal-choices'),false);
 assert.equal(p.elements.get('draft-pair').hidden,false);
 p.elements.get('intent-confirm').checked=true;p.elements.get('intent-confirm').onchange();assert.equal(p.elements.get('intent-approve').disabled,false);
 v.outputs.enhance.value.draft.negative='';vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 assert.equal(p.elements.get('intent-approve').disabled,true);
});
test('one confirmation submits exact pair candidate without selecting proposals',async()=>{
 const p=page();await tick();const v=run();vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 p.context.fetch=async(path,options)=>{const body=JSON.parse(options.body);assert.match(path,/intent_approve$/);assert.equal(body.candidate_sha256,v.candidate);assert.equal('selected_proposals' in body,false);return {ok:true,json:async()=>({...v,state:'running'})};};
 p.elements.get('intent-confirm').checked=true;p.elements.get('intent-confirm').onchange();p.elements.get('intent-approve').onclick();await tick();
 assert.equal(p.elements.get('intent-approve').disabled,true);
});

test('checked approval with a pending question explains the blocker without posting',async()=>{
 const p=page();await tick();const v=run();v.purpose='video';v.outputs.enhance.value.questions=['추가 조건을 확인해야 합니다'];
 vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 p.elements.get('intent-confirm').checked=true;p.elements.get('intent-confirm').onchange();
 assert.equal(p.elements.get('intent-approve').disabled,true);
 assert.equal(p.elements.get('intent-blocker').hidden,false);
 assert.match(p.elements.get('intent-blocker').textContent,/추가 조건을 확인해야 합니다/);
 assert.match(p.elements.get('intent-blocker').textContent,/새 작업/);
 assert.match(p.elements.get('english-progress').textContent,/아직 시작하지 않았습니다/);
 assert.equal(p.calls.length,1);
});

test('a new candidate without questions clears the old blocker but still needs human approval',async()=>{
 const p=page();await tick();const v=run();v.outputs.enhance.value.questions=['확인 필요'];
 vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 const next=run();next.id='c'.repeat(32);vm.runInContext('render('+JSON.stringify(next)+')',p.context);
 assert.equal(p.elements.get('intent-blocker').hidden,true);
 assert.equal(p.elements.get('intent-blocker').textContent,'');
 assert.equal(p.elements.get('intent-confirm').checked,false);
 assert.equal(p.elements.get('intent-approve').disabled,true);
 assert.match(p.elements.get('english-progress').textContent,/승인하면/);
});

test('in-progress and blocked translation statuses never expose unverified English as final',async()=>{
 const p=page();await tick();const v=run('running');v.active_stage='translate';
 vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 assert.match(p.elements.get('english-progress').textContent,/translate 단계 진행 중/);
 assert.equal(p.elements.get('english-final').textContent,'');
 v.state='blocked';v.outputs.translate={value:{positive:'Unverified text',negative:'Unverified exclusions'}};
 vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 assert.match(p.elements.get('english-progress').textContent,/작업이 중단/);
 assert.equal(p.elements.get('english-final').textContent,'');
 assert.equal(p.elements.get('english-export').hidden,true);
});

test('legacy pending work requires a new run while historical completed English stays visible',async()=>{
 const p=page();await tick();const v=run();v.prompt_contract_version=5;
 vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 p.elements.get('intent-confirm').checked=true;p.elements.get('intent-confirm').onchange();
 assert.equal(p.elements.get('intent-approve').disabled,true);
 assert.match(p.elements.get('intent-blocker').textContent,/이전 승인 계약/);
 assert.match(p.elements.get('english-progress').textContent,/새 작업/);
 assert.doesNotMatch(p.elements.get('english-progress').textContent,/승인하면/);
 v.state='completed';v.outputs.translate={value:{positive:'Previously verified positive',negative:'Previously verified negative'}};
 vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 assert.match(p.elements.get('english-final').textContent,/Previously verified positive/);
 assert.equal(p.elements.get('english-export').hidden,false);
});
