'use strict';
// Shared presentation only. Each page owns its authenticated session and cleanup.
window.GatewayKeyControls = ({prefix, clear}) => {
  const field = document.getElementById(`${prefix}-key`);
  const toggle = document.getElementById(`${prefix}-toggle-key`);
  const feedback = document.getElementById(`${prefix}-key-status`);
  let timer = null;
  function hide() {
    clearTimeout(timer); timer = null;
    field.type = 'password'; toggle.textContent = 'Show';
    toggle.setAttribute('aria-pressed', 'false');
  }
  function status(text, state = '') {
    feedback.textContent = text;
    feedback.className = `key-status ${state}`;
  }
  toggle.addEventListener('click', () => {
    const reveal = field.type === 'password'; hide();
    if (reveal) {
      field.type = 'text'; toggle.textContent = 'Hide';
      toggle.setAttribute('aria-pressed', 'true');
      timer = setTimeout(hide, 10000);
    }
  });
  document.getElementById(`${prefix}-clear-key`).addEventListener('click', () => { hide(); clear(); });
  field.addEventListener('input', hide);
  window.addEventListener('blur', hide);
  window.addEventListener('pagehide', hide);
  document.addEventListener('visibilitychange', () => { if (document.hidden) hide(); });
  hide();
  return {hide, status};
};
