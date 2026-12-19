/* The screen only: it sends the question to the local Python server and draws each event as a card.
   All text from the server goes in with textContent, because news titles are untrusted web text. */
(function () {
  'use strict';

  const SERVER = 'http://127.0.0.1:8765';
  const $ = (id) => document.getElementById(id);
  const chain = $('chain');
  let events = [];
  let chatId = crypto.randomUUID();  // one conversation; New chat starts another
  let busy = false;

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function card(kind, title, name) {
    const box = el('article', 'card ' + kind);
    const head = el('h2', '', title + ' ');
    if (name) head.appendChild(el('span', 'name', name));
    box.appendChild(head);
    chain.appendChild(box);
    box.scrollIntoView({ block: 'nearest' });
    return box;
  }

  function jsonBlock(box, value, collapse) {
    const text = JSON.stringify(value, null, 2);
    const pre = el('pre', '', text);
    if (collapse && text.length > 600) {
      const details = el('details');
      details.appendChild(el('summary', '', 'Show the full result (' + text.length + ' characters)'));
      details.appendChild(pre);
      box.appendChild(el('pre', '', text.slice(0, 400) + '\n…'));
      box.appendChild(details);
    } else {
      box.appendChild(pre);
    }
  }

  /* Links from tool results (news, filings). Only https links become links. */
  function linkList(box, result) {
    const items = result && Array.isArray(result.items) ? result.items : [];
    const safe = items.filter((i) => i && typeof i.link === 'string' && i.link.startsWith('https://')).slice(0, 10);
    if (!safe.length) return;
    const list = el('ul', 'links');
    for (const item of safe) {
      const li = el('li');
      const a = el('a', '', String(item.date || '') + ' ' + String(item.title || item.form || 'link'));
      a.href = item.link;
      a.target = '_blank';
      a.rel = 'noopener noreferrer';
      li.appendChild(a);
      list.appendChild(li);
    }
    box.appendChild(list);
  }

  function draw(e) {
    if (e.type === 'question') {
      card('question', 'You').appendChild(el('p', '', e.text));
    } else if (e.type === 'llm_reply') {
      const asked = e.tool_calls.map((c) => c.name).join(', ');
      const box = card('llm', 'Turn ' + e.turn + ' · LLM', asked ? 'asks for: ' + asked : 'answers');
      if (e.text) box.appendChild(el('p', '', e.text));
    } else if (e.type === 'tool_call') {
      jsonBlock(card('call', 'Turn ' + e.turn + ' · Tool call', e.name), e.args, false);
    } else if (e.type === 'tool_result') {
      const box = card('result' + (e.ok ? '' : ' failed'), 'Turn ' + e.turn + ' · Tool result' + (e.ok ? '' : ' (error)'), e.name);
      jsonBlock(box, e.result, true);
      if (e.ok) linkList(box, e.result);
    } else if (e.type === 'final') {
      card('answer', 'Answer').appendChild(el('p', '', e.text));
    } else if (e.type === 'error') {
      card('error', 'Error').appendChild(el('p', '', e.message));
    }
  }

  function toMarkdown() {
    const out = ['# Stock Sidekick conversation', ''];
    const block = (v) => '```json\n' + JSON.stringify(v, null, 2) + '\n```';
    for (const e of events) {
      if (e.type === 'question') {
        out.push('## Question', '', e.text, '', '## Steps', '');
      } else if (e.type === 'llm_reply') {
        const asked = e.tool_calls.map((c) => c.name).join(', ') || 'no tool';
        out.push('### Turn ' + e.turn + ': LLM reply (asks for: ' + asked + ')', '', e.text || '_(no text)_', '');
      } else if (e.type === 'tool_call') {
        out.push('**Tool call: `' + e.name + '`**', '', block(e.args), '');
      } else if (e.type === 'tool_result') {
        out.push('**Tool result: `' + e.name + '` (' + (e.ok ? 'ok' : 'error') + ')**', '', block(e.result), '');
      } else if (e.type === 'final') {
        out.push('## Answer', '', e.text, '');
      } else if (e.type === 'error') {
        out.push('## Error', '', e.message, '');
      }
    }
    return out.join('\n');
  }

  async function ask(text) {
    if (busy) return;
    busy = true;
    const asked = { type: 'question', text: text };
    events.push(asked);
    draw(asked);
    $('question').value = '';
    $('ask').disabled = true;
    $('new-chat').disabled = true;
    $('copy').disabled = true;
    $('ask').textContent = 'Working…';
    try {
      const response = await fetch(SERVER + '/ask', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ question: text, chat_id: chatId })
      });
      if (!response.ok) {
        let message = 'The server refused the question (HTTP ' + response.status + ').';
        try { message = (await response.json()).error || message; } catch (e) { /* keep the default */ }
        draw({ type: 'error', message: message });
        return;
      }
      const reader = response.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      for (;;) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buffer += decoder.decode(chunk.value, { stream: true });
        let cut;
        while ((cut = buffer.indexOf('\n\n')) !== -1) {
          const line = buffer.slice(0, cut);
          buffer = buffer.slice(cut + 2);
          if (!line.startsWith('data: ')) continue;
          const event = JSON.parse(line.slice(6));
          events.push(event);
          draw(event);
        }
      }
    } catch (e) {
      draw({ type: 'error', message: 'The server is off or the connection broke. Run: python -m sidekick serve' });
    } finally {
      busy = false;
      $('ask').disabled = false;
      $('ask').textContent = 'Ask';
      $('new-chat').disabled = false;
      $('copy').disabled = events.length === 0;
    }
  }

  async function checkServer() {
    const status = $('status');
    try {
      const health = await (await fetch(SERVER + '/health')).json();
      status.className = 'status on';
      const model = health.model ? 'model ' + health.model : 'no model set';
      $('status-text').textContent = 'Server is on · ' + model + (health.key ? '' : ' · no API key');
    } catch (e) {
      status.className = 'status off';
      $('status-text').textContent = 'Server is off. Run: python -m sidekick serve';
    }
  }

  $('ask-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const text = $('question').value.trim();
    if (text) ask(text);
  });
  $('question').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) $('ask-form').requestSubmit();
  });
  for (const button of document.querySelectorAll('.example')) {
    button.addEventListener('click', () => { $('question').value = button.textContent; $('question').focus(); });
  }
  $('new-chat').addEventListener('click', () => {
    chatId = crypto.randomUUID();
    events = [];
    chain.replaceChildren();
    $('copy').disabled = true;
    $('question').focus();
  });
  $('copy').addEventListener('click', async () => {
    await navigator.clipboard.writeText(toMarkdown());
    $('copy').textContent = 'Copied';
    setTimeout(() => { $('copy').textContent = 'Copy log'; }, 1500);
  });

  checkServer();
  setInterval(checkServer, 5000);
})();
