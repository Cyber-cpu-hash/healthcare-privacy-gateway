'use strict';
(() => {
  const $ = id => document.getElementById(id);
  let key = '', chat = null, busy = false, epoch = 0, controller = null, attempt = null;
  let pdfText = '';
  let lastActivity = Date.now(), idleDeadline = 0, absoluteDeadline = 0;
  const status = value => { $('chat-status').textContent = value; };
  const keyControls = window.GatewayKeyControls({prefix:'chat', clear:() => clear('Key and chat cleared. Reconnect to begin.')});
  function controls() {
    $('chat-open').disabled = busy || !!chat;
    $('chat-key').disabled = busy || !!chat;
    $('chat-toggle-key').disabled = busy || !!chat;
    $('chat-open').textContent = busy && !chat ? 'Verifying…' : 'Verify key';
    $('chat-sync').disabled = busy || !chat;
    $('chat-send').disabled = busy || !chat;
    $('chat-message').disabled = busy || !chat;
    $('chat-pdf').disabled = busy || !chat || !!chat.pdf_used;
    $('chat-pdf-extract').disabled = busy || !chat || !!chat.pdf_used;
    $('chat-pdf-remove').disabled = busy || !pdfText;
  }
  function deadlines(data) {
    idleDeadline = Date.now() + data.idle_seconds_remaining * 1000;
    absoluteDeadline = Date.now() + data.lifetime_seconds_remaining * 1000;
    $('chat-limits').textContent = `${data.turns_remaining} turns remaining · Temporary chat`;
  }
  function bubble(role, text) {
    const box = document.createElement('section'); box.className = `chat-message ${role}`;
    const title = document.createElement('h3'); title.textContent = role === 'user' ? 'YOU' : 'RESTORED RESPONSE';
    const body = document.createElement('p'); body.textContent = text;
    box.append(title, body); $('chat-messages').append(box);
    box.scrollIntoView?.({block:'nearest'});
    return box;
  }
  function section(parent, heading, value) {
    const block = document.createElement('section'); block.className = 'chat-review-section';
    const title = document.createElement('h4'); title.textContent = heading;
    const body = document.createElement('p'); body.textContent = value;
    block.append(title, body); parent.append(block); return block;
  }
  function privacyReview(parent, review, blocked = false) {
    if (!review) return;
    const action = review.policy?.action;
    const reason = review.policy?.matched_rule_ids || [];
    section(parent, 'Privacy decision', `${action || 'Unavailable'} · ${blocked ? 'Not sent to cloud. Not added to approved history.' : 'Passed the configured forwarding checks.'}${reason.length ? '\nRules: ' + reason.join(', ') : ''}`);
    if (blocked && review.policy?.configured_rule_ids?.length) {
      section(parent, 'Configured policy restriction', `Matched rules: ${review.policy.configured_rule_ids.join(', ')}. Local model assessment: ${review.policy.model_action || 'unavailable'}. Explicit blocking rules cannot be overridden by the model.`);
    }
    const details = document.createElement('details'); details.className = 'chat-privacy-details';
    const summary = document.createElement('summary'); summary.textContent = 'Privacy details'; details.append(summary);
    if (review.policy?.security_labels) {
      const label = review.policy.security_labels.meta.security[0];
      section(details, 'Security classification', `${label.display} (${label.code}) · ${review.policy.authority}\nProject-specific HL7 DS4P profile ${review.policy.profile_version}. Labels remain after masking; they do not authorize disclosure.`);
    }
    section(details, 'Review scope', 'Detection results below cover this new message. Privacy checks cover the conversation. The cloud also receives approved conversation context.');
    section(details, 'Masked note', review.masked_user_message ?? 'Not prepared. Policy blocked this request before detection and masking.');
    for (const [name, title] of [['local_llm','Local LLM — primary detection and policy'],['presidio','Microsoft Presidio — reference only']]) {
      const detector = review.detectors?.[name];
      const block = section(details, title, detector?.status === 'complete'
        ? `${detector.count} finding${detector.count === 1 ? '' : 's'} in this message. Confidence scores are detector estimates, not measured accuracy.${name === 'local_llm' ? ' Gateway code applies the masks, including existing conversation tokens.' : ''}`
        : detector?.status === 'unavailable' ? 'Reference comparison unavailable. Routing is unchanged.' : 'Not run. The request was blocked before detection.');
      if (name === 'presidio') section(block, 'Reference only', 'These findings do not change masks or block cloud calls.');
      if (detector?.entities?.length) {
        const table = document.createElement('table');
        const caption = document.createElement('caption'); caption.textContent = 'Detected identifiers and confidence'; table.append(caption);
        const head = document.createElement('thead'), headings = document.createElement('tr');
        ['Type','Detected value','Confidence'].forEach(label => { const cell = document.createElement('th'); cell.setAttribute('scope','col'); cell.textContent = label; headings.append(cell); });
        head.append(headings); table.append(head);
        const body = document.createElement('tbody');
        detector.entities.slice(0,128).forEach(item => {
          const row = document.createElement('tr');
          [item.entity_type,item.value,Number.isFinite(item.score) ? `${Math.round(item.score*100)}%` : 'Unavailable'].forEach(value => {const cell = document.createElement('td');cell.textContent = value;row.append(cell);});
          body.append(row);
        });
        table.append(body); block.append(table);
        if (detector.count > detector.entities.length) section(block,'Display limit',`Showing ${detector.entities.length} of ${detector.count} finding${detector.count === 1 ? '' : 's'}.`);
      }
    }
    section(details,'Presidio reference scan', review.guard?.status === 'clear' ? 'No additional identifiers reported in the assembled conversation. Informational only.' : review.guard?.status === 'findings' ? 'Possible identifiers remain outside the masks. Informational only.' : review.guard?.status === 'unavailable' ? 'Reference scan unavailable. Routing is unchanged.' : 'Not run.');
    section(details,'Model response before restoration', blocked ? 'No cloud response. This request was not sent.' : review.grounding?.status === 'verified_excerpts'
      ? review.validated_model_response : 'No verified model excerpt to display. The gateway returned an insufficient-information response.');
    parent.append(details);
  }
  function renderHistory(state) {
    $('chat-messages').replaceChildren(); $('chat-blocked').replaceChildren();
    let turn = 0;
    state.messages.forEach(item => {
      const box = bubble(item.role, item.content);
      if (item.role === 'assistant') privacyReview(box, state.reviews?.[turn++]);
    });
  }
  function clear(message, close = true) {
    const oldKey = key, oldChat = chat;
    epoch++; controller?.abort(); controller = null;
    key = ''; chat = null; attempt = null; busy = false;
    pdfText = ''; $('chat-pdf').value = ''; $('chat-pdf-text').value = '';
    $('chat-pdf-preview').hidden = true;
    $('chat-pdf-status').textContent = 'The file is processed in memory. Extracted text is temporary chat input.';
    keyControls.hide(); keyControls.status('Enter your key, then select Verify key.');
    lastActivity = Date.now(); idleDeadline = 0; absoluteDeadline = 0;
    $('chat-key').value = ''; $('chat-message').value = ''; $('chat-messages').replaceChildren(); $('chat-blocked').replaceChildren();
    $('chat-private').hidden = false; $('chat-shield').hidden = true;
    $('chat-limits').textContent = '20 turns · 15-minute idle expiry'; controls(); status(message);
    if (close && oldKey && oldChat) {
      fetch('/chat/close', {method:'POST',headers:{'Content-Type':'application/json','X-API-Key':oldKey,'X-Gateway-Client':'ui'},
        body:JSON.stringify({conversation_id:oldChat.conversation_id}),credentials:'omit',redirect:'error',cache:'no-store',keepalive:true}).catch(() => {});
    }
  }
  const errors = {
    DOCX_REVISIONS:'This document contains tracked changes. Review and accept or reject the changes in Word, then save a new copy.',
    DOCX_HIDDEN:'The document uses hidden text or formatting the gateway cannot verify. Review it in Word and make a plain copy with automatic text color on a white background.',
    DOCX_COMMENTS:'Remove comments in Word and save a clean copy before uploading.',
    DOCX_EXTERNAL:'Remove external links or linked resources in Word before uploading.',
    DOCX_REJECTED:'Use a plain .docx with body paragraphs or tables. Macros, embedded objects and unsupported document features are rejected.',
    PDF_UNAVAILABLE:'Document extraction is disabled or its secure sandbox is unavailable. No cloud request was sent.',
    PDF_REJECTED:'The PDF could not be safely extracted. Use a text PDF without forms, annotations, attachments or active content, within 20 pages and 18,000 extracted characters. No cloud request was sent.',
    PDF_TIMEOUT:'Document processing exceeded its time limit. No cloud request was sent.',
    PDF_BUSY:'Document extraction is busy. Wait before trying again.',
    PDF_RATE_LIMIT:'Document limit reached: wait at least 20 seconds between attempts; up to 3 attempts per 10 minutes per tester. Failed attempts count too.',
    PDF_SUSPICIOUS_TEXT:'Document contains instructions that may interfere with privacy checks. It was withheld; no LLM was called.',
    PROMPT_INJECTION_BLOCKED:'Text contains instructions that may interfere with privacy checks. The request was withheld before calling an LLM.',
    PDF_DAILY_LIMIT:'Your daily local-processing allowance is used up. No cloud request was sent.',
    PDF_ALREADY_ADDED:'One document has already been extracted for this chat. Start a new chat for another document.',
    PDF_INVALID_REQUEST:'The Document upload request is invalid. Reconnect and try again.',
    CHAT_NOT_FOUND:'Chat expired or is no longer available. End this session and reconnect.',
    CHAT_BUSY:'This chat is processing another request. Wait for it to finish.',
    CHAT_VERSION_CONFLICT:'The conversation changed. Select Reload conversation to get its current state.',
    CHAT_DISABLED:'Protected chat is not enabled on this server.',
    CHAT_CONTEXT_LIMIT:'The conversation is too large. Shorten the message or end this chat and start another.',
    CHAT_CONTEXT_AMBIGUOUS:'An identifier spans message boundaries. Start a new chat with the complete synthetic context.',
    CHAT_TURN_LIMIT:'This chat has reached its 20-turn limit. End it to start another.',
    CHAT_BUDGET_LIMIT:'This chat has reached its processing budget. End it to start another.',
    CHAT_RESPONSE_BLOCKED:'The generated answer did not pass privacy checks. It was not added to history; an attempt was consumed.',
    PHI_DETECTION_UNAVAILABLE:'Local detection and policy assessment are unavailable. No cloud request was sent.',
    POLICY_UNAVAILABLE:'A valid privacy policy decision is unavailable. No cloud request was sent.',
    PHI_GUARD_UNAVAILABLE:'The independent privacy check is unavailable. No cloud request was sent.',
    PHI_DETECTION_BUSY:'The local detector is busy. No cloud request was sent.',
    PHI_INPUT_TOO_LARGE:'The assembled conversation exceeds the local review limit. Start a shorter chat.',
    PHI_DETECTION_DAILY_LIMIT:'Your daily local-review allowance is used up.',
    GENERATION_ALREADY_ATTEMPTED:'This turn was already attempted. Select Reload conversation; do not resubmit it as a new turn.',
    GENERATION_DAILY_LIMIT:'Your daily cloud allowance is used up.',
    GENERATION_DISABLED:'Cloud generation is disabled.',
    MODEL_UNKNOWN_PLACEHOLDERS:'The answer contained invalid tokens and was withheld. An attempt was consumed.',
  };
  async function api(path, body, current, isPdf = false) {
    const active = new AbortController(); controller = active;
    const timer = setTimeout(() => active.abort(), isPdf ? 30000 : 195000);
    try {
      const response = await fetch(path, {method:'POST',headers:{'Content-Type':isPdf ? (/\.docx$/i.test(body.name) ? 'application/vnd.openxmlformats-officedocument.wordprocessingml.document' : 'application/pdf') : 'application/json','X-API-Key':key,'X-Gateway-Client':'ui',
        ...(isPdf ? {'X-Conversation-ID':chat.conversation_id} : {})},
        body:isPdf ? body : JSON.stringify(body),signal:active.signal,credentials:'omit',redirect:'error',cache:'no-store'});
      if (current !== epoch) return null;
      const data = await response.json();
      if (current !== epoch) return null;
      if (!response.ok) {
        if (response.status === 401) {
          clear('Tester key not accepted. Enter a valid key to reconnect.', false);
          keyControls.status('API key not accepted.', 'error');
          return null;
        }
        const message = errors[data.code] || (isPdf ? 'Document upload was rejected or is unavailable. Check the 2 MiB limit and wait before retrying. No cloud request was sent.' : response.status === 401 ? 'Tester key not accepted.' : response.status === 422 ? 'Check the message length and avoid reserved token syntax.' : response.status === 429 ? 'Request limit reached. Wait before trying again.' : 'Request failed. A cloud attempt may have been consumed; do not create a new turn to retry automatically.');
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
    if (!/^[\x21-\x7e]{32,128}$/.test(candidate)) { status('Enter a valid tester key without spaces.'); keyControls.status('Enter a valid tester key without spaces.', 'error'); return; }
    keyControls.hide(); keyControls.status('Verifying your key…');
    key = candidate; $('chat-key').value = ''; lastActivity = Date.now(); busy = true; controls();
    const current = epoch; status('Opening your protected chat…');
    const opened = await api('/chat/open', {}, current);
    if (current !== epoch) return;
    if (opened) {
      keyControls.status('Key verified. Protected chat connected.', 'success');
      chat = opened; deadlines(opened);
      const state = await api('/chat/state', {conversation_id:chat.conversation_id}, current);
      if (current !== epoch) return;
      if (state) {
        chat = state; deadlines(state); renderHistory(state);
        status('Connected. New messages are checked locally before any cloud call.');
      }
    } else { key = ''; keyControls.status('Could not verify or connect. Check your key and try again.', 'error'); }
    busy = false; controls();
  });
  $('chat-compose').addEventListener('submit', async event => {
    event.preventDefault(); if (busy || !chat) return;
    const text = $('chat-message').value + (pdfText ? '\n\nDocument text:\n' + pdfText : '');
    if (!text.trim() || Array.from(text).length > 20000 || new TextEncoder().encode(text).length > 80000) { status('The message and document together must contain 1–20,000 characters within the request size limit.'); return; }
    const signature = JSON.stringify([chat.conversation_id,chat.version,text]);
    if (!attempt || attempt.signature !== signature) attempt = {signature,id:crypto.randomUUID()};
    const current = epoch; busy = true; controls(); lastActivity = Date.now();
    status('Checking the conversation, then preparing your answer…');
    const result = await api('/chat/turn', {conversation_id:chat.conversation_id,version:chat.version,text,operation_id:attempt.id}, current);
    if (current !== epoch) return;
    if (result?.status === 'blocked') {
      $('chat-blocked').replaceChildren();
      privacyReview($('chat-blocked'), result.privacy_review, true);
      status('Blocked by privacy policy. This message was not sent to the cloud or added to approved history. Revise the message.');
    } else if (result?.status === 'complete') {
      $('chat-blocked').replaceChildren();
      bubble('user',text); const answer = bubble('assistant',result.reply);
      privacyReview(answer, result.privacy_review);
      chat = result; deadlines(result); attempt = null; $('chat-message').value = '';
      pdfText = ''; $('chat-pdf-text').value = ''; $('chat-pdf-preview').hidden = true;
      if (chat.pdf_used) $('chat-pdf-status').textContent = 'Document text was submitted with this conversation. Start a new chat to add another document.';
      status(result.grounding?.status === 'verified_excerpts'
        ? `Verified excerpts from user messages ${result.grounding.source_ids.map(id => id.slice(1)).join(', ')}. Identifiers restored locally.`
        : 'Not enough verified source evidence to answer. You can provide more context.');
    }
    busy = false; controls();
  });
  $('chat-message').addEventListener('input', () => { if (!busy) attempt = null; });
  $('chat-pdf-extract').addEventListener('click', async () => {
    if (busy || !chat || chat.pdf_used) return;
    const files = $('chat-pdf').files;
    if (!files || files.length !== 1 || !/\.(?:pdf|docx)$/i.test(files[0].name) || files[0].size <= 0 || files[0].size > 2*1024*1024) {
      status('Select one PDF or Word (.docx) file up to 2 MiB.'); return;
    }
    const file = files[0], current = epoch;
    busy = true; controls(); lastActivity = Date.now();
    status('Extracting plain text in the isolated document parser. No LLM is called.');
    const pending = api('/chat/pdf-text', file, current, true);
    $('chat-pdf').value = ''; // Do not retain the selected file after dispatch.
    const result = await pending;
    if (current !== epoch) return;
    if (result?.status === 'extracted') {
      chat = {...chat, pdf_used:true};
      pdfText = result.text; attempt = null;
      $('chat-pdf-text').value = pdfText; $('chat-pdf-preview').hidden = false;
      $('chat-pdf-status').textContent = `${result.pages == null ? 'Word text extracted' : result.pages + ' page(s) extracted'}. Review the text, then send it with your message. The file is not retained.`;
      status('Text extracted. Privacy checks have not run yet; they run when you send.');
    }
    busy = false; controls();
  });
  $('chat-pdf-remove').addEventListener('click', () => {
    if (busy) return;
    pdfText = ''; attempt = null; $('chat-pdf-text').value = ''; $('chat-pdf-preview').hidden = true;
    $('chat-pdf-status').textContent = 'Document removed from draft. Start a new chat to add another document.';
    controls();
  });
  $('chat-sync').addEventListener('click', async () => {
    if (busy || !chat) return;
    const current = epoch; busy = true; controls();
    const state = await api('/chat/state', {conversation_id:chat.conversation_id}, current);
    if (current !== epoch) return;
    if (state) {
      if (state.version !== chat.version) attempt = null;
      chat = state; deadlines(state); renderHistory(state);
      status('Conversation reloaded from the gateway.');
    }
    busy = false; controls();
  });
  $('chat-end').addEventListener('click', () => clear('Chat ended. Server deletion was requested; expiry also removes temporary state.'));
  $('chat-key').addEventListener('input', () => keyControls.status('Enter your key, then select Verify key.'));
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
