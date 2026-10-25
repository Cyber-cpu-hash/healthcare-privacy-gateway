const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
function setup() {
  let now=0,pending;
  const elements=new Map(),handlers={},calls=[];
  function node(){return {textContent:'',disabled:false,children:[],events:{},addEventListener(n,f){this.events[n]=f;},replaceChildren(...items){this.children=items;},appendChild(item){this.children.push(item);}};}
  function el(id){if(!elements.has(id))elements.set(id,node());return elements.get(id);}
  const document={hidden:false,getElementById:el,createElement:node,addEventListener(n,f){handlers[n]=f;}};
  class Clock extends Date {static now(){return now;}}
  vm.runInNewContext(fs.readFileSync('app/static/audit.js','utf8'),{document,window:{addEventListener(n,f){handlers[n]=f;}},Date:Clock,AbortController,
    setTimeout(){return 1;},clearTimeout(){},setInterval(f){handlers.tick=f;},
    fetch(url,options){calls.push({url,options});return new Promise(resolve=>pending=resolve);}});
  return {el,document,handlers,calls,advance(ms){now+=ms;},async finish(data,status=200){pending({ok:status===200,status,headers:{get(){return '60';}},json:async()=>data});for(let i=0;i<8;i++)await Promise.resolve();}};
}
const event={occurred_at:'2026-10-25T00:00:00Z',request_id:'<script>bad()</script>',endpoint:'/analyze',event_type:'completed',policy_action:'MASK',status_code:200,duration_ms:20,request_source:'ui'};
test('loads on arrival without credentials and renders metadata as text',async()=>{
  const s=setup();assert.equal(s.calls.length,1);await s.finish({events:[event],fetched_at:event.occurred_at});
  assert.equal(s.calls[0].url,'/audit/events');assert.equal(s.calls[0].options.headers,undefined);
  assert.equal(s.calls[0].options.credentials,'omit');assert.equal(s.el('audit-rows').children[0].children[1].textContent,event.request_id);
});
test('refreshes every minute and pauses while hidden',async()=>{
  const s=setup();await s.finish({events:[],fetched_at:event.occurred_at});
  s.advance(59999);s.handlers.tick();assert.equal(s.calls.length,1);
  s.document.hidden=true;s.advance(1);s.handlers.tick();assert.equal(s.calls.length,1);
  s.document.hidden=false;s.handlers.visibilitychange();assert.equal(s.calls.length,2);
  await s.finish({events:[],fetched_at:event.occurred_at});
});
test('manual refresh shares cooldown and no parallel requests',async()=>{
  const s=setup();s.el('audit-refresh').events.click();assert.equal(s.calls.length,1);
  await s.finish({events:[],fetched_at:event.occurred_at});
  s.el('audit-refresh').events.click();assert.equal(s.calls.length,1);
  s.advance(30000);s.el('audit-refresh').events.click();assert.equal(s.calls.length,2);
  await s.finish({},429);s.advance(30000);s.handlers.tick();assert.equal(s.calls.length,2);
  s.advance(30000);s.handlers.tick();assert.equal(s.calls.length,3);
});
test('late responses after navigation are ignored',async()=>{
  const s=setup();s.handlers.pagehide();await s.finish({events:[event],fetched_at:event.occurred_at});
  assert.equal(s.el('audit-rows').children.length,0);s.advance(60000);s.handlers.tick();assert.equal(s.calls.length,1);
  s.handlers.pageshow();assert.equal(s.calls.length,2);
});
test('unavailable feed preserves previous snapshot with stale notice',async()=>{
  const s=setup();await s.finish({events:[event],fetched_at:event.occurred_at});
  s.advance(60000);s.handlers.tick();await s.finish({},503);
  assert.equal(s.el('audit-rows').children.length,1);assert.match(s.el('audit-status').textContent,/out of date/);
});
