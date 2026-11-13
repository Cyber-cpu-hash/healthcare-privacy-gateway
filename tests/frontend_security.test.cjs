const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
function setup() {
  const elements = new Map();
  const handlers = {};
  const timers = [];
  let now = 0;
  const element = id => {
    if (!elements.has(id)) elements.set(id, {
      value: '', textContent: '', hidden: false, type: id === 'api-key' ? 'password' : 'text',
      classList: {toggle() {}}, events: {}, disabled: false,
      addEventListener(name, fn) { (this.events[name] ||= []).push(fn); },
      replaceChildren() { this.textContent = ''; }, setAttribute() {}, focus() {},
      closest() { return this; }, querySelectorAll() { return []; },
      elements: {mode: {value: 'analyze'}},
    });
    return elements.get(id);
  };
  const document = {getElementById: element, addEventListener(name, fn) { handlers['doc:'+name] = fn; }};
  const window = {addEventListener(name, fn) { handlers[name] = fn; }};
  let finishResponse;
  const context = {document, window, Date: {now: () => now}, AbortController, TextEncoder,
    performance: {now: () => now}, setTimeout(fn, ms) { const timer = {fn,ms}; timers.push(timer); return timer; },
    clearTimeout(timer) { if (timer) timer.cancelled = true; }, setInterval(fn) { handlers.tick = fn; },
    fetch(url) { if (url === '/health') return Promise.resolve({ok:true,json:async()=>({status:'running'})});
      return new Promise(resolve => { finishResponse = resolve; }); }
  };
  vm.runInNewContext(fs.readFileSync('app/static/app.js','utf8'),context);
  const fire = (id, name, event = {}) => { let result; for (const fn of element(id).events[name] || []) result = fn(event); return result; };
  return {element,fire,handlers,timers,advance(ms) { now += ms; },finish(response) { finishResponse(response); }};
}
test('end session clears all fields and blocks a late response', async () => {
  const s = setup();
  for (const id of ['api-key','note','project','simulated-response']) s.element(id).value = id === 'api-key' ? 'k'.repeat(32) : 'synthetic';
  const pending = s.fire('request-form','submit',{preventDefault(){}});
  s.fire('end-session','click');
  s.finish({ok:true,json:async()=>({masked_text:'late data'}),headers:{get(){return null;}}});
  await pending;
  for (const id of ['api-key','note','project','simulated-response']) assert.equal(s.element(id).value,'');
  assert.equal(s.element('result-content').hidden,true);
  assert.equal(s.element('error').hidden,true);
  assert.equal(s.element('submit').disabled,false);
});
test('idle cleanup also runs on return from a suspended tab', () => {
  const s=setup(); s.element('api-key').value='key'; s.element('note').value='note';
  s.advance(300001); s.handlers.focus();
  assert.equal(s.element('api-key').value,''); assert.equal(s.element('note').value,'');
});
test('revealed keys hide after ten seconds and on blur', () => {
  const s=setup(); s.fire('toggle-key','click'); assert.equal(s.element('api-key').type,'text');
  s.timers.find(t=>t.ms===10000).fn(); assert.equal(s.element('api-key').type,'password');
  s.fire('toggle-key','click'); s.handlers.blur(); assert.equal(s.element('api-key').type,'password');
});
test('oversized paste is rejected and Unicode input is bounded without splitting characters', () => {
  const s=setup(); const field=s.element('note'); field.selectionStart=field.selectionEnd=0;
  let prevented=false;
  s.fire('note','paste',{clipboardData:{getData:()=> 'a'.repeat(1000000)},preventDefault(){prevented=true;}});
  assert.equal(prevented,true); assert.equal(field.value,'');
  field.value='😀'.repeat(20001); s.fire('note','input');
  assert.equal(field.value,'😀'.repeat(20000));
});
