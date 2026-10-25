'use strict';
(() => {
  const $ = id => document.getElementById(id);
  let key = '', chat = null, busy = false, epoch = 0, controller = null, attempt = null;
  let lastActivity = Date.now(), idleDeadline = 0, absoluteDeadline = 0;
  const status = value => { $('chat-status').textContent = value; };
  function controls() {
    $('chat-open').disabled = busy || !!chat;
    $('chat-key').disabled = busy || !!chat;
    $('chat-sync').disabled = busy || !chat;
    $('chat-send').disabled = busy || !chat;
    $('chat-message').disabled = busy || !chat;
  }
  function deadlines(data) {
    idleDeadline = Date.now() + data.idle_seconds_remaining * 1000;
    absoluteDeadline = Date.now() + data.lifetime_seconds_remaining * 1000;
    $('chat-limits').textContent = `${data.turns_remaining} turns remaining · Temporary chat`;
  }
  function bubble(role, text) {
    const box = document.createElement('section'); box.className = `chat-message ${role}`;
    const title = document.createElement('h3'); title.textContent = role === 'user' ? 'YOU' : 'RESEARCH ASSISTANT';
    const body = document.createElement('p'); body.textContent = text;
    box.append(title, body); $('chat-messages').append(box);
    box.scrollIntoView?.({block:'nearest'});
  }
  function clear(message, close = true) {
    const oldKey = key, oldChat = chat;
    epoch++; controller?.abort(); controller = null;
    key = ''; chat = null; attempt = null; busy = false;
    lastActivity = Date.now(); idleDeadline = 0; absoluteDeadline = 0;
    $('chat-key').value = ''; $('chat-message').value = ''; $('chat-messages').replaceChildren();
    $('chat-private').hidden = false; $('chat-shield').hidden = true;
    $('chat-limits').textContent = '20 turns · 15-minute idle expiry'; controls(); status(message);
    if (close && oldKey && oldChat) {
      fetch('/chat/close', {method:'POST',headers:{'Content-Type':'application/json','X-API-Key':oldKey,'X-Gateway-Client':'ui'},
        body:JSON.stringify({conversation_id:oldChat.conversation_id}),credentials:'omit',redirect:'error',cache:'no-store',keepalive:true}).catch(() => {});
    }
  }
  const errors = {
    CHAT_NOT_FOUND:'Chat expired or is no longer available. End this session and reconnect.',
    CHAT_BUSY:'This chat is processing another request. Wait for it to finish.',
    CHAT_VERSION_CONFLICT:'The conversation changed. Select Reload conversation to get its current state.',
    CHAT_DISABLED:'Protected chat is not enabled on this server.',
    CHAT_CONTEXT_LIMIT:'The conversation is too large. Shorten the message or end this chat and start another.',
    CHAT_CONTEXT_AMBIGUOUS:'An identifier spans message boundaries. Start a new chat with the complete synthetic context.',
    CHAT_TURN_LIMIT:'This chat has reached its 20-turn limit. End it to start another.',
    CHAT_BUDGET_LIMIT:'This chat has reached its processing budget. End it to start another.',
    CHAT_RESPONSE_BLOCKED:'The generated answer did not pass privacy checks. It was not added to history; an attempt was consumed.',
    PHI_DETECTION_UNAVAILABLE:'Local PHI detection is unavailable. No cloud request was sent.',
    PHI_GUARD_UNAVAILABLE:'The independent privacy check is unavailable. No cloud request was sent.',
    PHI_DETECTION_BUSY:'The local detector is busy. No cloud request was sent.',
    PHI_INPUT_TOO_LARGE:'The assembled conversation exceeds the local review limit. Start a shorter chat.',
    PHI_DETECTION_DAILY_LIMIT:'Your daily local-review allowance is used up.',
    GENERATION_ALREADY_ATTEMPTED:'This turn was already attempted. Select Reload conversation; do not resubmit it as a new turn.',
    GENERATION_DAILY_LIMIT:'Your daily cloud allowance is used up.',
    GENERATION_DISABLED:'Cloud generation is disabled.',
    MODEL_UNKNOWN_PLACEHOLDERS:'The answer contained invalid tokens and was withheld. An attempt was consumed.',
  };
  async function api(path, body, current) {
    const active = new AbortController(); controller = active;
    const timer = setTimeout(() => active.abort(), 195000);
    try {
      const response = await fetch(path, {method:'POST',headers:{'Content-Type':'application/json','X-API-Key':key,'X-Gateway-Client':'ui'},
        body:JSON.stringify(body),signal:active.signal,credentials:'omit',redirect:'error',cache:'no-store'});
      if (current !== epoch) return null;
      const data = await response.json();
      if (current !== epoch) return null;
      if (!response.ok) {
        const message = errors[data.code] || (response.status === 401 ? 'Tester key not accepted.' : response.status === 422 ? 'Check the message length and avoid reserved token syntax.' : response.status === 429 ? 'Request limit reached. Wait before trying again.' : 'Request failed. A cloud attempt may have been consumed; do not create a new turn to retry automatically.');
        status(message + (response.headers.get('X-Request-ID') ? ` Request ID: ${response.headers.get('X-Request-ID')}` : ''));
        return null;
      }
      return data;
    } catch (_) {
      if (current === epoch) status('Request interrupted. Its outcome may be uncertain. Select Reload conversation before sending another turn.');
      return null;
    } finally {
      clearTimeout(timer); if (controller === active) controller = null;
    }
  }
  $('chat-connect').addEventListener('submit', async event => {
    event.preventDefault(); if (busy || chat) return;
    const candidate = $('chat-key').value;
    if (!/^[\x21-\x7e]{32,128}$/.test(candidate)) { status('Enter a valid tester key without spaces.'); return; }
    key = candidate; $('chat-key').value = ''; lastActivity = Date.now(); busy = true; controls();
    const current = epoch; status('Opening your protected chat…');
    const opened = await api('/chat/open', {}, current);
    if (current !== epoch) return;
    if (opened) {
      chat = opened; deadlines(opened);
      const state = await api('/chat/state', {conversation_id:chat.conversation_id}, current);
      if (current !== epoch) return;
      if (state) {
        chat = state; deadlines(state); $('chat-messages').replaceChildren();
        state.messages.forEach(item => bubble(item.role, item.content));
        status('Connected. New messages are checked locally before any cloud call.');
      }
    }
    busy = false; controls();
  });
  $('chat-compose').addEventListener('submit', async event => {
    event.preventDefault(); if (busy || !chat) return;
    const text = $('chat-message').value;
    if (!text.trim() || Array.from(text).length > 20000 || new TextEncoder().encode(text).length > 80000) { status('Enter 1–20,000 characters within the request size limit.'); return; }
    const signature = JSON.stringify([chat.conversation_id,chat.version,text]);
    if (!attempt || attempt.signature !== signature) attempt = {signature,id:crypto.randomUUID()};
    const current = epoch; busy = true; controls(); lastActivity = Date.now();
    status('Checking the conversation, then preparing your answer…');
    const result = await api('/chat/turn', {conversation_id:chat.conversation_id,version:chat.version,text,operation_id:attempt.id}, current);
    if (current !== epoch) return;
    if (result?.status === 'blocked') {
      status('Blocked by privacy policy. This message was not sent to the cloud or added to approved history. Revise the message.');
    } else if (result?.status === 'complete') {
      bubble('user',text); bubble('assistant',result.reply);
      chat = result; deadlines(result); attempt = null; $('chat-message').value = '';
      status(result.grounding?.status === 'verified_excerpts'
        ? `Verified excerpts from user messages ${result.grounding.source_ids.map(id => id.slice(1)).join(', ')}. Identifiers restored locally.`
        : 'Not enough verified source evidence to answer. You can provide more context.');
    }
    busy = false; controls();
  });
  $('chat-message').addEventListener('input', () => { if (!busy) attempt = null; });
  $('chat-sync').addEventListener('click', async () => {
    if (busy || !chat) return;
    const current = epoch; busy = true; controls();
    const state = await api('/chat/state', {conversation_id:chat.conversation_id}, current);
    if (current !== epoch) return;
    if (state) {
      if (state.version !== chat.version) attempt = null;
      chat = state; deadlines(state); $('chat-messages').replaceChildren();
      state.messages.forEach(item => bubble(item.role, item.content));
      status('Conversation reloaded from the gateway.');
    }
    busy = false; controls();
  });
  $('chat-end').addEventListener('click', () => clear('Chat ended. Server deletion was requested; expiry also removes temporary state.'));
  $('chat-example').addEventListener('click', () => { if (!busy) { $('chat-message').value = 'Synthetic patient Jane Doe, email jane.doe@example.com, attended routine follow-up. Blood pressure is stable. Summarize the visit.'; attempt = null; } });
  function expire() {
    const now = Date.now();
    if ((chat && (now >= idleDeadline || now >= absoluteDeadline)) || now - lastActivity >= 15*60*1000) clear('Session expired. Reconnect to begin another chat.');
  }
  ['pointerdown','keydown'].forEach(event => document.addEventListener(event, () => { expire(); lastActivity = Date.now(); }));
  window.addEventListener('blur', () => { if (key || $('chat-message').value) { $('chat-private').hidden = true; $('chat-shield').hidden = false; } });
  $('chat-resume').addEventListener('click', () => { expire(); $('chat-private').hidden = false; $('chat-shield').hidden = true; });
  window.addEventListener('focus', expire);
  window.addEventListener('pageshow', expire);
  window.addEventListener('pagehide', () => clear('Session cleared.'));
  document.addEventListener('visibilitychange', expire);
  setInterval(expire,1000);
  controls();
})();
