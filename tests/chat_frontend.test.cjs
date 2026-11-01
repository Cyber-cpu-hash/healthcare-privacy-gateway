const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
function setup() {
  let now=0, serial=0;
  const elements=new Map(), handlers={}, calls=[], pending=[];
  function node(){return {value:'',textContent:'',disabled:false,hidden:false,children:[],events:{},
    setAttribute(n,v){this[n]=v;},
    addEventListener(n,f){const prior=this.events[n];this.events[n]=prior?(...args)=>{prior(...args);return f(...args);}:f;},append(...items){this.children.push(...items);},
    replaceChildren(...items){this.children=items;}};}
  function el(id){if(!elements.has(id))elements.set(id,node());return elements.get(id);}
  class Clock extends Date {static now(){return now;}}
  const context={document:{getElementById:el,createElement:node,addEventListener(n,f){handlers[n]=f;}},
    window:{addEventListener(n,f){handlers[n]=f;}},Date:Clock,AbortController,TextEncoder,
    crypto:{randomUUID(){return `operation-${++serial}`;}},setTimeout(){return 1;},clearTimeout(){},
    setInterval(f){handlers.tick=f;},fetch(url,options){calls.push({url,options});return new Promise(resolve=>pending.push(resolve));}};
  vm.runInNewContext(fs.readFileSync('app/static/key-controls.js','utf8'),context);
  vm.runInNewContext(fs.readFileSync('app/static/chat.js','utf8'),context);
  const state={conversation_id:'conversation-one',version:0,turns_remaining:20,idle_seconds_remaining:900,lifetime_seconds_remaining:3600,messages:[]};
  function finish(data,status=200){pending.shift()({ok:status===200,status,headers:{get(){return null;}},json:async()=>data});}
  async function flush(){for(let i=0;i<8;i++)await Promise.resolve();}
  return {el,handlers,calls,finish,state,advance(ms){now+=ms;},flush,
    async connect(){el('chat-key').value='k'.repeat(40);const task=el('chat-connect').events.submit({preventDefault(){}});finish(state);await flush();finish(state);await task;},
    send(text){el('chat-message').value=text;return el('chat-compose').events.submit({preventDefault(){}});}};
}
test('chat sends only new text; key stays in headers; replies render as text',async()=>{
  const s=setup();await s.connect();const task=s.send('Synthetic note.');
  const call=s.calls.at(-1),body=JSON.parse(call.options.body);
  assert.equal(call.url,'/chat/turn');assert.equal(call.options.headers['X-API-Key'],'k'.repeat(40));
  assert.equal(body.text,'Synthetic note.');assert.equal(body.version,0);
  assert.equal('messages' in body,false);assert.equal('mapping' in body,false);
  s.finish({...s.state,status:'complete',version:1,reply:'<img src=x onerror=alert(1)>'});await task;
  assert.equal(s.el('chat-messages').children[1].children[1].textContent,'<img src=x onerror=alert(1)>');
  assert.equal(s.el('chat-key').value,'');
});
test('ambiguous failure reuses operation ID and does not append history',async()=>{
  const s=setup();await s.connect();let task=s.send('Synthetic note.');
  const first=JSON.parse(s.calls.at(-1).options.body).operation_id;
  s.finish({code:'MODEL_TIMEOUT'},504);await task;
  assert.equal(s.el('chat-messages').children.length,0);
  task=s.send('Synthetic note.');assert.equal(JSON.parse(s.calls.at(-1).options.body).operation_id,first);
  s.finish({code:'GENERATION_ALREADY_ATTEMPTED'},409);await task;
});
test('end session discards a late answer and requests deletion',async()=>{
  const s=setup();await s.connect();const task=s.send('Synthetic note.');
  s.el('chat-end').events.click();assert.equal(s.calls.at(-1).url,'/chat/close');
  s.finish({...s.state,status:'complete',version:1,reply:'Late response'});await task;
  assert.equal(s.el('chat-messages').children.length,0);assert.equal(s.el('chat-message').value,'');
  assert.equal(s.el('chat-send').disabled,true);
});
test('chat key clear rejects late verification and clears status',async()=>{
  const s=setup();s.el('chat-key').value='k'.repeat(40);
  const task=s.el('chat-connect').events.submit({preventDefault(){}});
  s.el('chat-clear-key').events.click();s.finish(s.state);await task;
  assert.doesNotMatch(s.el('chat-key-status').textContent,/Key verified/);
  assert.equal(s.el('chat-send').disabled,true);
});
test('successful chat connection confirms the key next to access controls',async()=>{
  const s=setup();await s.connect();
  assert.match(s.el('chat-key-status').textContent,/Key verified/);
  assert.equal(s.el('chat-key').value,'');
  assert.equal(s.el('chat-toggle-key').disabled,true);
});
test('blocked turn does not become displayed approved history',async()=>{
  const s=setup();await s.connect();const task=s.send('Synthetic blocked note');
  s.finish({...s.state,status:'blocked'});await task;
  assert.equal(s.el('chat-messages').children.length,0);
  assert.match(s.el('chat-status').textContent,/not sent/);
});
test('grounding status distinguishes source excerpts from insufficient evidence',async()=>{
  const s=setup();await s.connect();let task=s.send('Synthetic note.');
  s.finish({...s.state,status:'complete',version:1,reply:'Synthetic note.',grounding:{status:'verified_excerpts',source_ids:['U1']}});await task;
  assert.match(s.el('chat-status').textContent,/Verified excerpts from user messages 1/);
  task=s.send('Unknown measurement?');
  s.finish({...s.state,status:'complete',version:2,reply:'The approved conversation does not contain enough information to answer that.',grounding:{status:'rejected_evidence',source_ids:[]}});await task;
  assert.match(s.el('chat-status').textContent,/Not enough verified source evidence/);
});
test('idle expiry clears the key and messages; blur requires explicit resume',async()=>{
  const s=setup();await s.connect();s.handlers.blur();assert.equal(s.el('chat-private').hidden,true);
  s.handlers.focus();assert.equal(s.el('chat-private').hidden,true);
  s.el('chat-resume').events.click();assert.equal(s.el('chat-private').hidden,false);
  s.advance(900001);s.handlers.tick();assert.equal(s.el('chat-send').disabled,true);
  assert.equal(s.calls.at(-1).url,'/chat/close');assert.equal(s.el('chat-messages').children.length,0);
});
test('reload restores server history and current version',async()=>{
  const s=setup();await s.connect();const task=s.el('chat-sync').events.click();
  s.finish({...s.state,version:1,messages:[{role:'user',content:'Synthetic note'},{role:'assistant',content:'Saved reply'}]});await task;
  assert.equal(s.el('chat-messages').children.length,2);
  const turn=s.send('Follow up');assert.equal(JSON.parse(s.calls.at(-1).options.body).version,1);
  s.finish({...s.state,status:'blocked'});await turn;
});
function allText(node){return [node.textContent,...node.children.map(allText)].join(' ');}
const reviewFixture={policy:{action:'MASK',matched_rule_ids:['MASK_PERSON'],authority:'local_llm',profile_version:'1.0.0',security_labels:{meta:{security:[{code:'R',display:'restricted'}]}}},guard:{status:'findings'},
  masked_user_message:'[PERSON_001] visited.',validated_model_response:'[PERSON_001] visited.',
  grounding:{status:'verified_excerpts'},detectors:{local_llm:{status:'complete',count:1,entities:[{entity_type:'PERSON',value:'<img onerror=alert(1)>',score:.9}]},presidio:{status:'complete',count:0,entities:[]}}};
test('privacy details render safe text, decision, masked input and validated response',async()=>{
  const s=setup();await s.connect();const task=s.send('Synthetic note');
  s.finish({...s.state,status:'complete',version:1,reply:'Restored reply',privacy_review:reviewFixture});await task;
  const answer=s.el('chat-messages').children[1], text=allText(answer);
  for(const label of ['Privacy decision','MASK','Privacy details','Masked note','Local LLM','Microsoft Presidio','90%','[PERSON_001]','<img onerror=alert(1)>','Security classification','restricted (R)','Informational only','do not change masks or block cloud calls'])assert.ok(text.includes(label),label);
  assert.equal(answer.children.at(-1).open,undefined);
  s.el('chat-end').events.click();assert.equal(s.el('chat-messages').children.length,0);
});
test('blocked review stays outside approved history and is cleared on reload',async()=>{
  const s=setup();await s.connect();const task=s.send('Blocked note');
  s.finish({...s.state,status:'blocked',privacy_review:{...reviewFixture,policy:{action:'BLOCK'},guard:{status:'blocked'}}});await task;
  assert.equal(s.el('chat-messages').children.length,0);
  assert.match(allText(s.el('chat-blocked')),/Not sent to cloud/);
  assert.match(allText(s.el('chat-blocked')),/No cloud response/);
  const sync=s.el('chat-sync').events.click();s.finish(s.state);await sync;
  assert.equal(s.el('chat-blocked').children.length,0);
});
test('reload restores privacy details without showing rejected model output',async()=>{
  const s=setup();await s.connect();const sync=s.el('chat-sync').events.click();
  s.finish({...s.state,version:1,messages:[{role:'user',content:'A note'},{role:'assistant',content:'Insufficient information'}],reviews:[{...reviewFixture,grounding:{status:'rejected_evidence'},validated_model_response:'DO_NOT_DISPLAY'}]});await sync;
  const text=allText(s.el('chat-messages'));
  assert.match(text,/No verified model excerpt/);assert.doesNotMatch(text,/DO_NOT_DISPLAY/);
});
