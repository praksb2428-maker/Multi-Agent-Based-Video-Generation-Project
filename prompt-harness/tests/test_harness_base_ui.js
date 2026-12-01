'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const script=fs.readFileSync('web/app.js','utf8'),tick=()=>new Promise(resolve=>setImmediate(resolve));
function page(session,claimedWorker){
 const elements=new Map(),runId='a'.repeat(32);
 const node=()=>({value:'',hidden:false,disabled:false,textContent:'',replaceChildren(){},append(){}});
 const document={getElementById(id){if(!elements.has(id))elements.set(id,node());return elements.get(id);},querySelectorAll(){return [...elements.values()];},createElement:node};
 const context=vm.createContext({document,setTimeout,clearTimeout,crypto:{randomUUID:()=> 'b'.repeat(32)},sessionStorage:{getItem:key=>session.get(key)||null,setItem:(key,value)=>session.set(key,value)},localStorage:{getItem:()=>runId,setItem(){}},fetch:async path=>({ok:true,json:async()=>path==='/api/bootstrap'?{csrf:'synthetic'}:{id:runId,revision:2,state:'awaiting_host',repair_count:0,repair_limit:1,issue:null,task:{phase:'claimed',worker_id:claimedWorker,request:{id:'c'.repeat(32),sha256:'d'.repeat(64)}},artifacts:[]}})});
 vm.runInContext(script,context);return {elements,context};
}
test('reload resumes the same claimed worker without weakening binding',async()=>{
 const session=new Map();const first=page(session,'b'.repeat(32));await tick();await tick();
 assert.equal(first.elements.get('submit').disabled,false);
 const second=page(session,'b'.repeat(32));await tick();await tick();
 assert.equal(vm.runInContext('worker',first.context),vm.runInContext('worker',second.context));
 assert.equal(second.elements.get('submit').disabled,false);
});
test('a task claimed by another worker stays disabled after restore',async()=>{
 const p=page(new Map(),'f'.repeat(32));await tick();await tick();
 assert.equal(p.elements.get('submit').disabled,true);
});
