const {test}=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
test('shared key reveal automatically hides and clears without persistence',()=>{
  const elements={},events={},timers=new Map();let serial=0,cleared=false;
  const el=id=>elements[id]??=( {type:'password',textContent:'',events:{},setAttribute(k,v){this[k]=v;},addEventListener(n,f){this.events[n]=f;}} );
  const context={window:{addEventListener(n,f){events[n]=f;}},document:{hidden:false,getElementById:el,addEventListener(n,f){events[n]=f;}},
    setTimeout(f,ms){timers.set(++serial,{f,ms});return serial;},clearTimeout(id){timers.delete(id);}};
  vm.runInNewContext(fs.readFileSync('app/static/key-controls.js','utf8'),context);
  context.window.GatewayKeyControls({prefix:'test',clear(){cleared=true;}});
  el('test-toggle-key').events.click();assert.equal(el('test-key').type,'text');
  const timer=[...timers.values()][0];assert.equal(timer.ms,10000);timer.f();assert.equal(el('test-key').type,'password');
  el('test-toggle-key').events.click();events.blur();assert.equal(el('test-key').type,'password');
  el('test-toggle-key').events.click();context.document.hidden=true;events.visibilitychange();assert.equal(el('test-key').type,'password');
  el('test-clear-key').events.click();assert.equal(cleared,true);
  assert.equal(el('test-toggle-key')['aria-pressed'],'false');
});
