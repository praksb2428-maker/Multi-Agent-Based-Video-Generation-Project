'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const code=fs.readFileSync('web/app.js','utf8'),tick=()=>new Promise(resolve=>setImmediate(resolve));
function page(){
 const elements=new Map(),calls=[];
 const node=()=>({value:'',checked:false,hidden:false,disabled:false,textContent:'',children:[],replaceChildren(){this.children=[];},append(...v){this.children.push(...v);}});
 const document={getElementById(id){if(!elements.has(id))elements.set(id,node());return elements.get(id);},querySelectorAll(){return [...elements.values()];},createElement:node};
 const context=vm.createContext({document,setTimeout:()=>1,clearTimeout(){},crypto:{randomUUID:()=> 'a'.repeat(32)},sessionStorage:{getItem:()=>null,setItem(){}},localStorage:{getItem:()=>null,setItem(){}},fetch:async(path,options)=>{calls.push({path,options});return {ok:true,json:async()=>({csrf:'synthetic',prompt_pipeline:{configured:true,model:'synthetic'}})};}});
 vm.runInContext(code,context);return {elements,calls,context};
}
function run(){return {id:'a'.repeat(32),revision:3,workflow:'api-prompt-v1',prompt_contract_version:7,state:'awaiting_approval',active_stage:'examples',purpose:'video',budget:{used:1,limit:8},candidate:'b'.repeat(64),selected_example:null,outputs:{examples:{value:{examples:Array.from({length:4},(_,i)=>({title:'예시 '+i,description:'방향 설명 '+i}))}}}};}
test('four examples start unselected and require a human choice without auto approval',async()=>{
 const p=page();await tick();vm.runInContext('render('+JSON.stringify(run())+')',p.context);
 const cards=p.elements.get('example-choices').children;assert.equal(cards.length,4);
 assert.ok(cards.every(card=>card.children[0].type==='radio'&&!card.children[0].checked&&!card.children[0].disabled));
 assert.equal(p.elements.get('example-select').disabled,true);assert.equal(p.elements.get('intent-approve').disabled,true);assert.equal(p.elements.get('intent-review').hidden,true);
 cards[2].children[0].onchange();assert.equal(p.elements.get('example-select').disabled,false);assert.equal(p.calls.length,1);
 assert.match(p.elements.get('english-progress').textContent,/예시 하나/);
});
test('select submits one exact index with candidate and locks in-flight choices',async()=>{
 const p=page();await tick();const v=run();vm.runInContext('render('+JSON.stringify(v)+')',p.context);
 p.elements.get('example-choices').children[1].children[0].onchange();let finish;
 p.context.fetch=async(path,options)=>{assert.match(path,/example_select$/);const body=JSON.parse(options.body);assert.equal(body.example_index,1);assert.equal(body.candidate_sha256,v.candidate);await new Promise(resolve=>{finish=resolve;});return {ok:true,json:async()=>({...v,state:'running',active_stage:'enhance',candidate:null,selected_example:{index:1,title:'예시1',description:'선택한 방향'}})};};
 p.elements.get('example-select').onclick();await tick();assert.equal(p.elements.get('example-select').disabled,true);assert.ok(p.elements.get('example-choices').children.every(card=>card.children[0].disabled));
 finish();await tick();await tick();assert.equal(p.elements.get('example-options').hidden,true);assert.equal(p.elements.get('intent-confirm').checked,false);assert.match(p.elements.get('example-status').textContent,/선택한 예시 2/);
});
test('new candidate resets choice and untrusted example text stays text',async()=>{
 const p=page();await tick();const v=run();v.outputs.examples.value.examples[0].description='<img src=x onerror=attack()>';
 vm.runInContext('render('+JSON.stringify(v)+')',p.context);assert.equal(p.elements.get('example-choices').children[0].children[2].textContent,'<img src=x onerror=attack()>');
 p.elements.get('example-choices').children[0].children[0].onchange();const next=run();next.id='c'.repeat(32);vm.runInContext('render('+JSON.stringify(next)+')',p.context);
 assert.equal(p.elements.get('example-select').disabled,true);assert.ok(p.elements.get('example-choices').children.every(card=>!card.children[0].checked));
});
test('new start explicitly requests the eight-call example-first workflow',async()=>{
 const p=page();await tick();p.elements.get('api-authorize').checked=true;vm.runInContext("$('original').value='주제';$('purpose').value='video';",p.context);
 p.context.fetch=async(path,options)=>{assert.equal(path,'/api/prompt-runs');const body=JSON.parse(options.body);assert.equal(body.examples_first,true);assert.equal(body.authorized,true);return {ok:true,json:async()=>({...run(),state:'running'})};};
 p.elements.get('api-form').onsubmit({preventDefault(){}});await tick();await tick();assert.equal(p.elements.get('api-authorize').checked,false);
});

test('direct enhancement omits examples flag and waits for the existing full-pair approval',async()=>{
 const p=page();await tick();p.elements.get('api-authorize').checked=true;
 vm.runInContext("$('original').value='원문을 그대로 보강';$('purpose').value='image';",p.context);
 let request;
 p.context.fetch=async(path,options)=>{request={path,body:JSON.parse(options.body)};return {ok:true,json:async()=>({...run(),prompt_contract_version:6,state:'running',active_stage:'enhance',budget:{used:0,limit:7},outputs:{}})};};
 p.elements.get('api-form').onsubmit({preventDefault(){},submitter:{id:'api-enhance'}});await tick();await tick();
 assert.equal(request.path,'/api/prompt-runs');assert.equal(request.body.brief,'원문을 그대로 보강');assert.equal(request.body.purpose,'image');assert.equal(request.body.authorized,true);assert.equal('examples_first' in request.body,false);
 assert.equal(p.elements.get('examples-panel').hidden,true);assert.equal(p.elements.get('intent-approve').disabled,true);assert.equal(p.elements.get('api-authorize').checked,false);
});

test('explicit examples button retains the example-first request',async()=>{
 const p=page();await tick();p.elements.get('api-authorize').checked=true;
 let body;p.context.fetch=async(path,options)=>{body=JSON.parse(options.body);return {ok:true,json:async()=>run()};};
 p.elements.get('api-form').onsubmit({preventDefault(){},submitter:{id:'api-create'}});await tick();await tick();
 assert.equal(body.examples_first,true);assert.equal(p.elements.get('examples-panel').hidden,false);
});

test('both start buttons require consent and configured server',async()=>{
 const p=page();await tick();
 for(const name of ['api-create','api-enhance'])assert.equal(p.elements.get(name).disabled,true);
 p.elements.get('api-authorize').checked=true;p.elements.get('api-authorize').onchange();
 for(const name of ['api-create','api-enhance'])assert.equal(p.elements.get(name).disabled,false);
 vm.runInContext('boot.prompt_pipeline.configured=false;controls()',p.context);
 for(const name of ['api-create','api-enhance'])assert.equal(p.elements.get(name).disabled,true);
});

test('direct submission without consent sends no API request',async()=>{
 const p=page();await tick();
 p.elements.get('api-form').onsubmit({preventDefault(){},submitter:{id:'api-enhance'}});await tick();await tick();
 assert.equal(p.calls.length,1);assert.match(p.elements.get('error').textContent,/허가/);
});

test('pending direct start locks both buttons and ignores a duplicate start',async()=>{
 const p=page();await tick();p.elements.get('api-authorize').checked=true;
 let finish,count=0;
 p.context.fetch=async()=>{count++;await new Promise(resolve=>{finish=resolve;});return {ok:true,json:async()=>({...run(),prompt_contract_version:6,state:'running',active_stage:'enhance',budget:{used:0,limit:7},outputs:{}})};};
 const event={preventDefault(){},submitter:{id:'api-enhance'}};
 p.elements.get('api-form').onsubmit(event);await tick();
 for(const name of ['api-create','api-enhance'])assert.equal(p.elements.get(name).disabled,true);
 p.elements.get('api-form').onsubmit(event);await tick();assert.equal(count,1);
 finish();await tick();await tick();assert.equal(p.elements.get('api-authorize').checked,false);
});
