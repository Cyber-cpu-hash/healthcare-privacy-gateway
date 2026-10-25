'use strict';
(() => {
  const el = id => document.getElementById(id);
  const interval = 60 * 1000;
  let version = 0, controller = null, busy = false, stopped = false;
  let nextRefresh = 0, cooldown = 0;
  const message = text => { el('audit-status').textContent = text; };
  function controls() { el('audit-refresh').disabled = busy || Date.now() < cooldown; }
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
    message(rows.length ? 'Showing the latest activity across all testers.' : 'No audit events yet. New activity will appear here automatically.');
  }
  async function refresh() {
    if (stopped || busy || document.hidden || Date.now() < cooldown) return;
    const current = version;
    const active = new AbortController(); controller = active; busy = true; controls();
    message('Loading recorded events…');
    const timeout = setTimeout(() => active.abort(), 15000);
    cooldown = Date.now() + 30000;
    nextRefresh = Date.now() + interval;
    try {
      const response = await fetch('/audit/events', {cache:'no-store', credentials:'omit', redirect:'error', signal:active.signal});
      if (current !== version) return;
      if (response.status === 429 || response.status === 503) {
        const retry = Number(response.headers.get('Retry-After'));
        const seconds = Number.isFinite(retry) && retry > 0 ? Math.min(retry, 600) : 60;
        cooldown = Date.now() + seconds * 1000;
        nextRefresh = Math.max(nextRefresh, cooldown);
        message('Audit feed is busy or unavailable. It will refresh automatically; displayed records may be out of date.');
        return;
      }
      if (!response.ok) throw new Error('Unavailable');
      const data = await response.json();
      if (current !== version) return;
      render(data);
    } catch (_) {
      if (current === version) message('Audit records could not be refreshed. Displayed records may be out of date.');
    } finally {
      clearTimeout(timeout);
      if (current === version) { busy = false; controller = null; controls(); }
    }
  }
  function tick() {
    controls();
    if (!stopped && !document.hidden && Date.now() >= nextRefresh) return refresh();
  }
  el('audit-refresh').addEventListener('click', refresh);
  document.addEventListener('visibilitychange', tick);
  window.addEventListener('focus', tick);
  window.addEventListener('pagehide', () => { stopped = true; version++; controller?.abort(); controller = null; busy = false; });
  window.addEventListener('pageshow', () => { stopped = false; return tick(); });
  setInterval(tick, 1000);
  refresh();
})();
