'use strict';
(() => {
  const el = id => document.getElementById(id);
  const interval = 10 * 60 * 1000;
  const idle = 15 * 60 * 1000;
  let key = '', version = 0, controller = null, busy = false;
  let lastActivity = Date.now(), nextRefresh = 0, cooldown = 0;
  const message = text => { el('audit-status').textContent = text; };
  function controls() {
    el('audit-load').disabled = busy;
    el('audit-refresh').disabled = !key || busy || Date.now() < cooldown;
  }
  function empty() {
    el('audit-rows').replaceChildren();
    el('audit-count').textContent = '0';
    el('audit-updated').textContent = 'No records loaded yet';
  }
  function clear(text = 'Session cleared. Connect to view your audit trail.') {
    version++;
    if (controller) controller.abort();
    controller = null; key = ''; busy = false; nextRefresh = 0;
    el('audit-key').value = '';
    empty(); controls(); message(text);
  }
  function render(data) {
    if (!Array.isArray(data.events) || data.events.length > 100) throw new Error('Invalid response');
    const rows = data.events.map(event => {
      const row = document.createElement('tr');
      const values = [new Date(event.occurred_at).toLocaleString(), event.request_id,
        event.endpoint, event.event_type, event.policy_action, event.status_code,
        event.duration_ms == null ? null : `${event.duration_ms} ms`, event.request_source];
      for (const value of values) {
        const cell = document.createElement('td');
        cell.textContent = value == null ? '—' : String(value);
        row.appendChild(cell);
      }
      return row;
    });
    el('audit-rows').replaceChildren(...rows);
    el('audit-count').textContent = String(rows.length);
    el('audit-updated').textContent = 'Last refreshed: ' + new Date(data.fetched_at).toLocaleTimeString();
    message(rows.length ? 'Connected. Showing your newest recorded events.' : 'Connected. No audit events yet. Run a request in the research workspace, then refresh here.');
  }
  async function refresh() {
    if (!key || busy || document.hidden || Date.now() < cooldown) return;
    const current = version;
    const requestController = new AbortController();
    controller = requestController; busy = true; controls();
    message('Loading recorded events…');
    const timeout = setTimeout(() => requestController.abort(), 15000);
    cooldown = Date.now() + 30000;
    nextRefresh = Date.now() + interval;
    try {
      const response = await fetch('/audit/events', {headers: {'X-API-Key': key},
        cache: 'no-store', credentials: 'omit', redirect: 'error', signal: requestController.signal});
      if (current !== version) return;
      if (response.status === 401) { clear('API key not accepted. Enter a valid tester key.'); return; }
      if (response.status === 429) {
        const retry = Number(response.headers.get('Retry-After'));
        const seconds = Number.isFinite(retry) && retry > 0 ? Math.min(retry, 600) : 60;
        cooldown = Date.now() + seconds * 1000;
        message(`Refresh limit reached. Try again in ${Math.ceil(seconds)} seconds. Displayed records have not changed.`);
        return;
      }
      if (!response.ok) throw new Error('Unavailable');
      const data = await response.json();
      if (current !== version) return;
      render(data);
    } catch (_) {
      if (current !== version) return;
      empty(); message('Audit records could not be loaded. Please try again shortly.');
    } finally {
      clearTimeout(timeout);
      if (current === version) { busy = false; controller = null; controls(); }
    }
  }
  el('audit-connect').addEventListener('submit', event => {
    event.preventDefault();
    const candidate = el('audit-key').value.trim();
    clear();
    if (!/^[\x21-\x7e]{32,128}$/.test(candidate)) { message('Enter a valid API key (32–128 characters).'); return; }
    key = candidate; lastActivity = Date.now();
    // A new key must not leave records from the previous tester on screen.
    cooldown = 0;
    return refresh();
  });
  el('audit-refresh').addEventListener('click', () => { lastActivity = Date.now(); return refresh(); });
  el('audit-clear').addEventListener('click', () => clear());
  function tick() {
    if (key && Date.now() - lastActivity >= idle) { clear('Session expired after inactivity. Reconnect to continue.'); return; }
    controls();
    if (key && !document.hidden && Date.now() >= nextRefresh) return refresh();
  }
  document.addEventListener('pointerdown', () => { if (Date.now() - lastActivity >= idle && key) clear(); lastActivity = Date.now(); });
  document.addEventListener('keydown', () => { if (Date.now() - lastActivity >= idle && key) clear(); lastActivity = Date.now(); });
  document.addEventListener('visibilitychange', tick);
  window.addEventListener('focus', tick);
  window.addEventListener('pagehide', () => clear());
  setInterval(tick, 1000);
})();
