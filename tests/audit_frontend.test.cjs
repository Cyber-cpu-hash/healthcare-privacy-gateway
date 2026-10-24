const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
function setup() {
  let now = 0, pending;
  const elements = new Map(), handlers = {}, calls = [];
  function node() { return {value:'',textContent:'',disabled:false,children:[],events:{},
    addEventListener(name,fn){this.events[name]=fn;},
    replaceChildren(...children){this.children=children;},appendChild(child){this.children.push(child);}}; }
  function el(id) { if(!elements.has(id)) elements.set(id,node()); return elements.get(id); }
  const document = {hidden:false,getElementById:el,createElement:node,addEventListener(n,f){handlers[n]=f;}};
  class Clock extends Date {static now(){return now;}}
  const context = {document,window:{addEventListener(n,f){handlers[n]=f;}},Date:Clock,AbortController,
    setTimeout(){return 1;},clearTimeout(){},setInterval(f){handlers.tick=f;},
    fetch(url,options){calls.push({url,options});return new Promise(resolve=>{pending=resolve;});}};
  vm.runInNewContext(fs.readFileSync('app/static/audit.js','utf8'), context);
  return {el,document,handlers,calls,advance(ms){now+=ms;},finish(data,status=200){pending({ok:status===200,status,headers:{get(){return '60';}},json:async()=>data});},
    connect(){el('audit-key').value='k'.repeat(40);return el('audit-connect').events.submit({preventDefault(){}});}};
}
const event = {occurred_at:'2026-10-17T00:00:00Z',request_id:'<script>bad()</script>',endpoint:'/analyze',event_type:'completed',policy_action:'MASK',status_code:200,duration_ms:20,request_source:'ui'};
test('renders text safely and sends key only in header',async()=>{
  const s=setup(), request=s.connect();s.finish({events:[event],fetched_at:event.occurred_at});await request;
  assert.equal(s.calls[0].url,'/audit/events');assert.equal(s.calls[0].options.headers['X-API-Key'],'k'.repeat(40));
  assert.equal(s.el('audit-key').value,'');assert.equal(s.el('audit-rows').children[0].children[1].textContent,event.request_id);
  assert.equal(s.el('audit-refresh').disabled,true);
});
test('clear blocks late responses and clears rows',async()=>{
  const s=setup(),request=s.connect();s.el('audit-clear').events.click();s.finish({events:[event]});await request;
  assert.equal(s.el('audit-rows').children.length,0);assert.equal(s.el('audit-refresh').disabled,true);
});
test('automatic refresh waits ten minutes and pauses in hidden tabs',async()=>{
  const s=setup(),request=s.connect();s.finish({events:[],fetched_at:event.occurred_at});await request;
  s.advance(599999);s.handlers.tick();assert.equal(s.calls.length,1);
  s.document.hidden=true;s.advance(1);s.handlers.tick();assert.equal(s.calls.length,1);
  s.document.hidden=false;const refresh=s.handlers.tick();assert.equal(s.calls.length,2);
  s.finish({events:[],fetched_at:event.occurred_at});await refresh;
});
test('429 honors cooldown and idle session clears key',async()=>{
  const s=setup(),request=s.connect();s.finish({},429);await request;
  s.advance(30000);s.handlers.tick();assert.equal(s.el('audit-refresh').disabled,true);
  s.advance(30000);s.handlers.tick();assert.equal(s.el('audit-refresh').disabled,false);
  s.advance(900000);s.handlers.tick();assert.equal(s.el('audit-refresh').disabled,true);
  assert.equal(s.el('audit-count').textContent,'0');
});
