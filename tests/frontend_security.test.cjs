const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
test('browser requests do not select a local model', async () => {
  const s = setup();
  s.element('api-key').value = 'k'.repeat(32);
  s.element('note').value = 'Synthetic note';
  for (const workflow of ['analyze', 'simulate', 'generate']) {
    s.element('request-form').elements.mode.value = workflow;
    const pending = s.fire('request-form', 'submit', {preventDefault(){}});
    s.finish({ok:false,status:503,headers:{get(){return null;}}});
    await pending;
    assert.equal(Object.hasOwn(JSON.parse(s.calls.at(-1).options.body), 'local_model'), false);
  }
  assert.equal(fs.readFileSync('app/static/index.html', 'utf8').includes('id="local-model"'), false);
});
function setup() {
  const elements = new Map();
  const handlers = {};
  const timers = [];
  let now = 0;
  const element = id => {
    if (!elements.has(id)) elements.set(id, {
      value: id === 'synthetic-example' ? 'identifiers' : '', textContent: '', hidden: false, type: id === 'api-key' ? 'password' : 'text',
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
  const calls = [];
  const context = {document, window, Date: {now: () => now}, AbortController, TextEncoder, crypto: require('node:crypto').webcrypto,
    performance: {now: () => now}, setTimeout(fn, ms) { const timer = {fn,ms}; timers.push(timer); return timer; },
    clearTimeout(timer) { if (timer) timer.cancelled = true; }, setInterval(fn) { handlers.tick = fn; },
    fetch(url, options) { if (url === '/health') return Promise.resolve({ok:true,json:async()=>({status:'running'})});
      calls.push({url, options});
      return new Promise(resolve => { finishResponse = resolve; }); }
  };
  vm.runInNewContext(fs.readFileSync('app/static/app.js','utf8'),context);
  const fire = (id, name, event = {}) => { let result; for (const fn of element(id).events[name] || []) result = fn(event); return result; };
  return {element,fire,handlers,timers,calls,attempt() { return vm.runInNewContext('generationAttempt', context); },advance(ms) { now += ms; },finish(response) { finishResponse(response); }};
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
  field.value='ðŸ˜€'.repeat(20001); s.fire('note','input');
  assert.equal(field.value,'ðŸ˜€'.repeat(20000));
});
test('restoration-limit response gives a safe actionable message', async () => {
  const s = setup();
  s.element('api-key').value = 'k'.repeat(32);
  s.element('note').value = 'Synthetic note';
  const pending = s.fire('request-form','submit',{preventDefault(){}});
  s.finish({ok:false,status:422,json:async()=>({code:'RESTORATION_LIMIT_EXCEEDED',detail:'untrusted text'}),headers:{get(){return null;}}});
  await pending;
  assert.match(s.element('error').textContent,/100,000/);
  assert.doesNotMatch(s.element('error').textContent,/untrusted text/);
  assert.equal(s.element('result-content').hidden,true);
});

test('generation reuses operation ID after ambiguous failure and sends no simulated response', async () => {
  const s = setup();
  s.element('api-key').value = 'k'.repeat(32);
  s.element('note').value = 'Synthetic note';
  s.element('simulated-response').value = 'must not send';
  s.element('request-form').elements.mode.value = 'generate';
  const submit = async () => {
    const pending = s.fire('request-form', 'submit', {preventDefault(){}});
    s.finish({ok:false,status:503,json:async()=>({detail:'untrusted'}),headers:{get(){return null;}}});
    await pending;
  };
  await submit(); await submit();
  const first = JSON.parse(s.calls[0].options.body);
  const second = JSON.parse(s.calls[1].options.body);
  assert.equal(s.calls[0].url, '/generate');
  assert.equal(s.calls[0].options.headers['X-Gateway-Client'], 'ui');
  assert.equal(first.operation_id, second.operation_id);
  assert.equal(first.simulated_response, undefined);
  assert.doesNotMatch(s.element('error').textContent, /untrusted/);
  s.element('note').value = 'Different synthetic note';
  await submit();
  assert.notEqual(JSON.parse(s.calls[2].options.body).operation_id, first.operation_id);
});

test('clear, reset, input edits and session cleanup discard cached secrets', async () => {
  for (const [id, event] of [['clear-key','click'], ['reset','click'], ['load-sample','click'],
                            ['api-key','input'], ['note','input'], ['project','input'], ['end-session','click']]) {
    const s = setup();
    s.element('api-key').value = 'k'.repeat(32);
    s.element('note').value = 'Private synthetic note';
    s.element('request-form').elements.mode.value = 'generate';
    const pending = s.fire('request-form','submit',{preventDefault(){}});
    s.finish({ok:false,status:503,json:async()=>({code:'GENERATION_DISABLED'}),headers:{get(){return null;}}});
    await pending;
    assert.ok(s.attempt());
    s.fire(id, event);
    assert.equal(s.attempt(), null, id);
  }
});

test('blur shields notes and results until explicit resume, including idle cleanup', () => {
  const s = setup();
  s.element('note').value = 'private note';
  s.element('raw-json').textContent = 'private results';
  s.handlers.blur();
  assert.equal(s.element('workspace-content').hidden, true);
  assert.equal(s.element('privacy-screen').hidden, false);
  s.handlers.focus();
  assert.equal(s.element('workspace-content').hidden, true);
  s.fire('resume-workspace', 'click');
  assert.equal(s.element('workspace-content').hidden, false);
  assert.equal(s.element('note').value, 'private note');
  s.handlers.blur(); s.advance(300001);
  s.fire('resume-workspace', 'click');
  assert.equal(s.element('note').value, '');
  assert.equal(s.element('raw-json').textContent, '');
});

test('unexpected response errors never reveal response fragments', async () => {
  const s = setup();
  s.element('api-key').value = 'k'.repeat(32);
  s.element('note').value = 'Synthetic note';
  const pending = s.fire('request-form', 'submit', {preventDefault(){}});
  s.finish({ok:true,json:async()=>{throw new SyntaxError('PRIVATE_RESPONSE_FRAGMENT');}});
  await pending;
  assert.match(s.element('error').textContent, /could not be processed/);
  assert.doesNotMatch(s.element('error').textContent, /PRIVATE_RESPONSE_FRAGMENT/);
  assert.equal(s.element('result-content').hidden, true);
});

test('verify key sends no note and confirms only a verified response', async () => {
  const s = setup();
  s.element('api-key').value = 'k'.repeat(32);
  s.element('note').value = 'PRIVATE_NOTE';
  const pending = s.fire('verify-key','click');
  assert.equal(s.calls[0].url, '/auth/verify');
  assert.equal(s.calls[0].options.body, '{}');
  assert.equal(s.calls[0].options.redirect, 'error');
  assert.equal(s.element('verify-key').disabled, true);
  s.finish({ok:true,json:async()=>({status:'verified'})});
  await pending;
  assert.match(s.element('key-status').textContent, /Key verified/);
  assert.equal(s.element('verify-key').disabled, false);
  s.fire('api-key','input');
  assert.doesNotMatch(s.element('key-status').textContent, /Key verified/);
});

test('Enter verifies keys and errors do not display server content', async () => {
  const s = setup();
  s.element('api-key').value = 'k'.repeat(32);
  let prevented = false;
  const pending = s.fire('api-key','keydown',{key:'Enter',preventDefault(){prevented=true;}});
  s.finish({ok:false,status:401,json:async()=>({detail:'SECRET'})});
  await pending;
  assert.equal(prevented,true);
  assert.match(s.element('key-status').textContent, /not accepted/);
  assert.doesNotMatch(s.element('key-status').textContent, /SECRET/);
});

test('clear and end session prevent stale key-verification confirmation', async () => {
  for (const action of ['clear-key','end-session']) {
    const s=setup();
    s.element('api-key').value='k'.repeat(32);
    const pending=s.fire('verify-key','click');
    s.fire(action,'click');
    assert.equal(s.calls[0].options.signal.aborted,true);
    s.finish({ok:true,json:async()=>({status:'verified'})});
    await pending;
    assert.doesNotMatch(s.element('key-status').textContent,/Key verified/);
    assert.equal(s.element('api-key').value,'');
  }
});


test('PHI comparison renders separate confidence tables using text only', () => {
  const created = [];
  function node() {
    const item = {children: [], textContent: '', append(...children) { this.children.push(...children); },
      insertRow() { const child = node(); this.append(child); return child; },
      insertCell() { const child = node(); this.append(child); return child; },
      createTHead() { const child = node(); this.append(child); return child; },
      createTBody() { const child = node(); this.append(child); return child; }};
    Object.defineProperty(item, 'innerHTML', {set() { throw Error('Unsafe HTML'); }});
    created.push(item); return item;
  }
  const root = node();
  const source = fs.readFileSync('app/static/app.js', 'utf8');
  const helper = source.slice(source.indexOf('function detectionTable('), source.indexOf('function render('));
  const context = {document: {createElement: node}, $: () => root};
  vm.runInNewContext(helper, context);
  context.detectionTable('Local LLM — primary masking', [{entity_type:'PERSON',value:'<img onerror=attack>',score:.92}], 'Model-estimated confidence, not accuracy.');
  context.detectionTable('Microsoft Presidio — comparison', [], 'Comparison only.');
  assert.equal(root.children.length, 2);
  assert.ok(created.some(n => n.textContent === '92%'));
  assert.ok(created.some(n => n.textContent === '<img onerror=attack>'));
  assert.ok(created.some(n => n.textContent === 'No identifiers detected.'));
});

test('PHI detection failure explains that cloud was not called', async () => {
  for (const workflow of ['analyze','simulate','generate']) {
    const s=setup(); s.element('api-key').value='k'.repeat(32); s.element('note').value='Synthetic note';
    s.element('request-form').elements.mode.value=workflow;
    const pending=s.fire('request-form','submit',{preventDefault(){}});
    s.finish({ok:false,status:503,json:async()=>({code:'PHI_DETECTION_UNAVAILABLE',detail:'SECRET'}),headers:{get(){return null;}}});
    await pending;
    assert.match(s.element('error').textContent,/No cloud request was sent/);
    assert.doesNotMatch(s.element('error').textContent,/SECRET|charged/);
  }
});
