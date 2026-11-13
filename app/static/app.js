'use strict';
const $ = id => document.getElementById(id);
const form = $('request-form');
let busy = false;
let activeRequest = null;
const sample = 'Patient John Smith can be reached at 408-555-1234. His email is john.smith@example.com. His medical record number is MRN-123324 and his date of birth is 1900-01-01. He attended a routine follow-up visit.';
const mode = () => form.elements.mode.value;
const length = value => { let count = 0; for (const character of value) { if (++count > 20000) break; } return count; };
const IDLE_MS = 5 * 60 * 1000;
let lastActivity = Date.now();
let sessionVersion = 0;
let revealTimer;
function hideKey() {
  clearTimeout(revealTimer);
  $('api-key').type = 'password';
  $('toggle-key').textContent = 'Show';
  $('toggle-key').setAttribute('aria-pressed', 'false');
}
function endSession(message = 'Session ended. Key, notes, and results cleared.') {
  sessionVersion++;
  activeRequest?.abort();
  activeRequest = null;
  ['api-key', 'note', 'project', 'simulated-response'].forEach(id => { $(id).value = ''; });
  hideKey();
  clearResult();
  counter();
  setBusy(false);
  $('session-status').textContent = message;
  lastActivity = Date.now();
}
function checkIdle() {
  if (Date.now() - lastActivity >= IDLE_MS) endSession('Session cleared after 5 minutes of inactivity.');
}
['pointerdown', 'keydown', 'input'].forEach(event => document.addEventListener(event, () => {
  checkIdle();
  lastActivity = Date.now();
}, true));
setInterval(checkIdle, 1000);
window.addEventListener('focus', checkIdle);
window.addEventListener('blur', hideKey);
document.addEventListener('visibilitychange', () => { hideKey(); checkIdle(); });

function clearResult() {
  $('empty-state').hidden = false;
  $('result-content').hidden = true;
  $('result-sections').replaceChildren();
  $('raw-json').textContent = '';
  $('request-id').textContent = '';
  $('error').hidden = true;
  $('error').textContent = '';
  $('result-status').textContent = '';
}
function counter() {
  const count = length($('note').value);
  $('note-count').textContent = `${count.toLocaleString()} / 20,000`;
  $('note-count').classList.toggle('over-limit', count > 20000);
}
function updateMode() {
  $('simulation-options').hidden = mode() !== 'simulate';
  $('mode-help').textContent = mode() === 'simulate' ? 'Test masking and local token restoration. No cloud LLM is called.' : 'Detect identifiers and inspect the masked note.';
  $('submit').textContent = mode() === 'simulate' ? 'Simulate round trip →' : 'Analyze note →';
  clearResult();
}
function showError(message) {
  $('error').textContent = message;
  $('error').hidden = false;
}
function setBusy(value) {
  busy = value;
  form.querySelectorAll('input,textarea,button').forEach(element => { element.disabled = value; });
  $('api-key').disabled = value;
  $('toggle-key').disabled = value;
  $('clear-key').disabled = value;
  $('results-title').textContent = value ? 'Processing your note…' : 'Review the result';
  $('results-title').closest('section').setAttribute('aria-busy', String(value));
  $('submit').textContent = value ? 'Processing…' : mode() === 'simulate' ? 'Simulate round trip →' : 'Analyze note →';
}
function section(title, value) {
  const container = document.createElement('section');
  container.className = 'result-section';
  const heading = document.createElement('h3');
  heading.textContent = title;
  const content = document.createElement('pre');
  content.className = 'text-result';
  content.textContent = value;
  container.append(heading, content);
  $('result-sections').append(container);
}
function render(data, workflow, elapsed, requestId) {
  $('empty-state').hidden = true;
  $('result-content').hidden = false;
  $('policy').textContent = `POLICY · ${data.policy_action}`;
  $('policy').classList.toggle('block', data.policy_action === 'BLOCK');
  $('elapsed').textContent = `${workflow === 'analyze' ? 'Analysis' : 'Simulation'} · ${(elapsed / 1000).toFixed(2)} s`;
  $('policy-help').textContent = data.policy_action === 'BLOCK' ? 'The policy blocks onward processing. Masked text is shown for review; simulation restoration is skipped.' : data.policy_action === 'MASK' ? 'Identifiers were detected and replaced with tokens. Review the result for missed information.' : 'The current policy permits processing. This does not certify the note is free of identifying information.';
  section('Masked note', data.masked_text);
  if (workflow === 'analyze') {
    const entities = data.phi_detected || [];
    const container = document.createElement('section');
    container.className = 'result-section';
    const heading = document.createElement('h3');
    heading.textContent = `Detected entities · ${entities.length}`;
    container.append(heading);
    if (!entities.length) {
      const empty = document.createElement('p');
      empty.className = 'result-help';
      empty.textContent = 'No identifiers detected. Detection is not a guarantee of de-identification.';
      container.append(empty);
    } else {
      const wrapper = document.createElement('div');
      wrapper.className = 'table-wrap';
      const table = document.createElement('table');
      const head = table.createTHead().insertRow();
      ['Entity', 'Original value', 'Score'].forEach(label => { const cell = document.createElement('th'); cell.scope = 'col'; cell.textContent = label; head.append(cell); });
      const body = table.createTBody();
      entities.forEach(entity => {
        const row = body.insertRow();
        [entity.entity_type, entity.value, `${Math.round(entity.score * 100)}%`].forEach(value => { row.insertCell().textContent = value; });
      });
      wrapper.append(table); container.append(wrapper);
    }
    $('result-sections').append(container);
    section('Classification', `Confidentiality: ${data.confidentiality}\nSensitivity: ${(data.sensitivity || []).join(', ') || 'None detected'}`);
  } else if (data.policy_action !== 'BLOCK') {
    section('Simulated response', data.simulated_response ?? '');
    section('Restored response', data.restored_text ?? '');
    if (data.unresolved_tokens?.length) section('Unresolved tokens — review required', data.unresolved_tokens.join('\n'));
  }
  $('raw-json').textContent = JSON.stringify(data, null, 2);
  $('request-id').textContent = requestId || 'Not provided';
  $('result-status').textContent = `${workflow === 'analyze' ? 'Analysis' : 'Simulation'} complete. Policy: ${data.policy_action}.`;
}

form.addEventListener('submit', async event => {
  event.preventDefault();
  if (busy) return;
  clearResult();
  const key = $('api-key').value;
  const note = $('note').value;
  const project = $('project').value;
  const workflow = mode();
  if (!key || !/^[\x21-\x7e]{1,128}$/.test(key)) { showError('Enter your tester API key without spaces (up to 128 characters).'); $('api-key').focus(); return; }
  if (!note.trim() || length(note) > 20000) { showError('Enter a nonblank note of up to 20,000 characters.'); $('note').focus(); return; }
  if (project && !/^[A-Za-z0-9_-]{1,64}$/.test(project)) { showError('Project IDs allow 1–64 letters, numbers, hyphens, and underscores.'); $('project').focus(); return; }
  const payload = {text: note};
  if (project) payload.research_project = project;
  if (workflow === 'simulate' && $('simulated-response').value !== '') payload.simulated_response = $('simulated-response').value;
  if (payload.simulated_response && length(payload.simulated_response) > 20000) { showError('The simulated response must be at most 20,000 characters.'); return; }
  const encoded = JSON.stringify(payload);
  if (new TextEncoder().encode(encoded).length > 102400) { showError('This request exceeds the 100 KiB limit. Shorten the note or simulated response.'); return; }
  setBusy(true);
  const controller = new AbortController();
  const requestVersion = sessionVersion;
  activeRequest = controller;
  const timeout = setTimeout(() => controller.abort(), 45000);
  const started = performance.now();
  try {
    const response = await fetch(`/${workflow}`, {method: 'POST', headers: {'Content-Type': 'application/json', 'X-API-Key': key}, body: encoded, signal: controller.signal, cache: 'no-store', credentials: 'omit', redirect: 'error'});
    if (!response.ok) {
      const retry = Number(response.headers.get('Retry-After'));
      const messages = {401: 'The API key is missing, invalid, or revoked.', 408: 'The upload timed out. Try a shorter note.', 413: 'The request is too large. Shorten the note.', 415: 'The server requires an uncompressed JSON request.', 422: 'Check the field limits and remove unsupported control characters.', 429: 'A request or authentication limit was reached.', 503: 'The service is busy or a required service is unavailable. Try again shortly.'};
      let message = messages[response.status] || 'The request could not be completed. Please try again later.';
      if (retry > 0 && Number.isFinite(retry)) message += ` Wait ${Math.ceil(retry)} seconds before retrying.`;
      const requestId = response.headers.get('X-Request-ID');
      if (requestId) message += ` Request ID: ${requestId}`;
      throw new Error(message);
    }
    const data = await response.json();
    checkIdle();
    if (requestVersion !== sessionVersion) return;
    render(data, workflow, performance.now() - started, response.headers.get('X-Request-ID'));
  } catch (error) {
    if (requestVersion !== sessionVersion) return;
    showError(error.name === 'AbortError' ? 'The browser stopped waiting after 45 seconds. The server may still be processing; wait before retrying.' : error instanceof TypeError ? 'Could not reach the gateway. Check your connection and try again.' : error.message);
  } finally {
    clearTimeout(timeout);
    if (requestVersion === sessionVersion) { activeRequest = null; setBusy(false); }
  }
});
form.querySelectorAll('input[name="mode"]').forEach(element => element.addEventListener('change', updateMode));
['note', 'project', 'simulated-response'].forEach(id => $(id).addEventListener('input', () => { counter(); clearResult(); }));
$('api-key').addEventListener('input', clearResult);
$('toggle-key').addEventListener('click', () => {
  const show = $('api-key').type === 'password';
  hideKey();
  $('api-key').type = show ? 'text' : 'password';
  $('toggle-key').textContent = show ? 'Hide' : 'Show';
  $('toggle-key').setAttribute('aria-pressed', String(show));
  if (show) revealTimer = setTimeout(hideKey, 10000);
});
$('clear-key').addEventListener('click', () => { $('api-key').value = ''; hideKey(); clearResult(); });
$('end-session').addEventListener('click', () => endSession());
$('load-sample').addEventListener('click', () => { $('note').value = sample; counter(); clearResult(); $('note').focus(); });
$('reset').addEventListener('click', () => { $('note').value = ''; $('project').value = ''; $('simulated-response').value = ''; counter(); clearResult(); });
window.addEventListener('pagehide', () => endSession());
window.addEventListener('pageshow', checkIdle);
['note', 'simulated-response'].forEach(id => {
  const field = $(id);
  field.addEventListener('paste', event => {
    const pasted = event.clipboardData?.getData('text/plain');
    if (pasted === undefined) return;
    const retained = field.value.slice(0, field.selectionStart) + field.value.slice(field.selectionEnd);
    if (pasted.length > 40000 || length(retained) + length(pasted) > 20000) {
      event.preventDefault();
      showError('Paste rejected: each note or response is limited to 20,000 characters.');
    }
  });
  field.addEventListener('input', () => {
    if (length(field.value) <= 20000) return;
    // Native maxlength bounds insertion; preserve complete Unicode code points.
    let end = 0, count = 0;
    for (const character of field.value) { if (count++ === 20000) break; end += character.length; }
    field.value = field.value.slice(0, end);
    counter();
    showError('Input limited to 20,000 characters. Review the text before submitting.');
  });
});
fetch('/health', {cache: 'no-store', credentials: 'omit'}).then(response => { if (!response.ok) throw new Error(); return response.json(); }).then(data => { $('service-status').textContent = data.status === 'running' ? 'Gateway online' : 'Service unavailable'; $('service-status').classList.toggle('online', data.status === 'running'); }).catch(() => { $('service-status').textContent = 'Service unavailable'; });
