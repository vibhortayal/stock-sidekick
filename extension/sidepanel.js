/* The screen only: it sends questions to the local Python server and draws each answer with its steps.
   All text from the server goes in with textContent, because news titles are untrusted web text. */
(function () {
  'use strict';

  const SERVER = 'http://127.0.0.1:8765';
  const SAVE_KEY = 'sidekick.chat.v1';
  const STEPS_KEY = 'sidekick.steps';
  const KEEP_TURNS = 20;
  const L = window.SidekickLogic;
  const $ = (id) => document.getElementById(id);

  let chatId = crypto.randomUUID();
  let turns = [];  // {question, events, status: busy|done|error|stopped, error, startedAt, endedAt, open}
  let controller = null;

  /* ---------- saving: the chat comes back when the panel opens again ---------- */

  function load() {
    try {
      const saved = JSON.parse(localStorage.getItem(SAVE_KEY) || 'null');
      if (saved && typeof saved.chatId === 'string' && Array.isArray(saved.turns)) {
        chatId = saved.chatId;
        turns = saved.turns.map((t) => (t.status === 'busy' ? Object.assign(t, { status: 'stopped' }) : t));
      }
      $('steps').checked = localStorage.getItem(STEPS_KEY) !== 'off';
    } catch (e) { /* no saved chat */ }
  }

  function save() {
    try {
      localStorage.setItem(SAVE_KEY, JSON.stringify({ chatId: chatId, turns: turns.slice(-KEEP_TURNS) }));
    } catch (e) { /* storage full or blocked: the chat still works */ }
  }

  /* ---------- drawing ---------- */

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function inline(parent, items) {
    for (const i of items) {
      if (i.t === 'b') parent.appendChild(el('strong', '', i.v));
      else if (i.t === 'code') parent.appendChild(el('code', '', i.v));
      else if (i.t === 'a') {
        const a = el('a', '', i.v);
        a.href = i.href; a.target = '_blank'; a.rel = 'noopener noreferrer';
        parent.appendChild(a);
      } else parent.appendChild(document.createTextNode(i.v));
    }
    return parent;
  }

  function formatted(text) {
    const box = el('div', 'answer');
    for (const block of L.parseMarkdown(text)) {
      if (block.type === 'p') box.appendChild(inline(el('p'), block.inline));
      else if (block.type === 'h') box.appendChild(inline(el('h3'), block.inline));
      else {
        const list = el(block.type);
        for (const item of block.items) {
          const li = inline(el('li'), item.inline);
          if (item.children.length) {
            const sub = el('ul');
            for (const child of item.children) sub.appendChild(inline(el('li'), child.inline));
            li.appendChild(sub);
          }
          list.appendChild(li);
        }
        box.appendChild(list);
      }
    }
    return box;
  }

  function json(value) {
    return el('pre', '', typeof value === 'string' ? value : JSON.stringify(value, null, 2));
  }

  function toolRow(call, result) {
    const state = !result ? 'busy' : result.ok ? 'ok' : 'failed';
    const row = el('details', 'tool ' + state);
    const head = el('summary');
    head.appendChild(state === 'busy' ? el('span', 'mark spinner') : el('span', 'mark', state === 'ok' ? '✓' : '✗'));
    head.appendChild(el('span', 'name', call.name));
    head.appendChild(el('span', 'args', L.argsSummary(call.args)));
    if (result && result._ms !== undefined) head.appendChild(el('span', 'ms', (result._ms / 1000).toFixed(1) + ' s'));
    row.appendChild(head);
    row.appendChild(el('p', 'label', 'Input'));
    row.appendChild(json(call.args));
    if (result) {
      row.appendChild(el('p', 'label', result.ok ? 'Result' : 'Error'));
      row.appendChild(json(result.result));
    }
    return row;
  }

  function stepsBlock(turn) {
    const busy = turn.status === 'busy';
    const box = el('details', 'steps');
    box.open = turn.open !== undefined ? turn.open : $('steps').checked;
    box.addEventListener('toggle', () => { turn.open = box.open; save(); });
    const head = el('summary');
    if (busy) head.appendChild(el('span', 'spinner'));
    let line = L.statusText(turn.events, busy);
    if (turn.endedAt && turn.startedAt) line += ' · ' + ((turn.endedAt - turn.startedAt) / 1000).toFixed(0) + ' s';
    head.appendChild(el('span', '', line));
    box.appendChild(head);

    const body = el('div', 'body');
    const results = {};
    for (const e of turn.events) if (e.type === 'tool_result') results[e.id] = e;
    for (const e of turn.events) {
      if (e.type === 'llm_reply' && e.tool_calls.length) {
        if (e.text) body.appendChild(el('p', 'note', e.text));
      } else if (e.type === 'tool_call') {
        body.appendChild(toolRow(e, results[e.id]));
      }
    }
    box.appendChild(body);
    return box;
  }

  function finalText(turn) {
    const final = turn.events.find((e) => e.type === 'final');
    return final ? final.text : '';
  }

  function drawTurn(turn) {
    const box = el('article', 'turn');
    box.appendChild(el('p', 'question', turn.question));
    if (turn.events.length || turn.status === 'busy') box.appendChild(stepsBlock(turn));

    const answer = finalText(turn);
    if (answer) {
      box.appendChild(formatted(answer));
      const sources = L.collectSources(turn.events, 5);
      if (sources.length) {
        const list = el('details', 'sources');
        list.appendChild(el('summary', '', 'Sources (' + sources.length + ')'));
        const ul = el('ul');
        for (const s of sources) {
          const a = el('a', '', (s.date ? s.date + ' · ' : '') + s.title);
          a.href = s.link; a.target = '_blank'; a.rel = 'noopener noreferrer';
          ul.appendChild(el('li')).appendChild(a);
        }
        list.appendChild(ul);
        box.appendChild(list);
      }
      const actions = el('div', 'actions');
      const copy = el('button', 'quiet', 'Copy');
      copy.type = 'button';
      copy.addEventListener('click', async () => {
        await navigator.clipboard.writeText(answer);
        copy.textContent = 'Copied';
        setTimeout(() => { copy.textContent = 'Copy'; }, 1500);
      });
      actions.appendChild(copy);
      box.appendChild(actions);
    } else if (turn.status === 'error') {
      box.appendChild(el('p', 'error', turn.error || 'Something went wrong.'));
      const retry = el('button', 'quiet', 'Try again');
      retry.type = 'button';
      retry.addEventListener('click', () => ask(turn.question));
      box.appendChild(retry);
    } else if (turn.status === 'stopped') {
      box.appendChild(el('p', 'stopped', 'Stopped.'));
    }
    return box;
  }

  function drawAll() {
    $('welcome').hidden = turns.length > 0;
    $('turns').replaceChildren(...turns.map(drawTurn));
  }

  function redraw(turn) {
    const index = turns.indexOf(turn);
    const node = $('turns').children[index];
    const chat = $('chat');
    const atBottom = chat.scrollHeight - chat.scrollTop - chat.clientHeight < 80;
    if (node) node.replaceWith(drawTurn(turn));
    else $('turns').appendChild(drawTurn(turn));
    if (atBottom) chat.scrollTop = chat.scrollHeight;
  }

  /* ---------- asking ---------- */

  /* When an answer is done, show it from its question, so a long answer does not hide what was asked. */
  function showFromStart(turn) {
    const node = $('turns').children[turns.indexOf(turn)];
    if (node) $('chat').scrollTop = node.offsetTop - $('chat').offsetTop - 8;
  }

  function setBusy(busy) {
    $('ask').hidden = busy;
    $('stop').hidden = !busy;
    $('new-chat').disabled = busy;
  }

  async function ask(text) {
    if (controller) return;
    const turn = { question: text, events: [], status: 'busy', startedAt: Date.now() };
    turns.push(turn);
    $('welcome').hidden = true;
    $('question').value = '';
    redraw(turn);
    $('chat').scrollTop = $('chat').scrollHeight;
    controller = new AbortController();
    setBusy(true);
    const calledAt = {};
    try {
      const response = await fetch(SERVER + '/ask', {
        method: 'POST',
        headers: { 'content-type': 'application/json' },
        body: JSON.stringify({ question: text, chat_id: chatId }),
        signal: controller.signal
      });
      if (!response.ok) {
        let message = 'The server refused the question (HTTP ' + response.status + ').';
        try { message = (await response.json()).error || message; } catch (e) { /* keep the default */ }
        throw new Error(message);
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
          if (event.type === 'tool_call') calledAt[event.id] = Date.now();
          if (event.type === 'tool_result' && calledAt[event.id]) event._ms = Date.now() - calledAt[event.id];
          if (event.type === 'error') { turn.status = 'error'; turn.error = event.message; }
          turn.events.push(event);
          redraw(turn);
        }
      }
      if (turn.status === 'busy') turn.status = finalText(turn) ? 'done' : 'error';
      if (turn.status === 'error' && !turn.error) turn.error = 'The answer stopped early. Try again.';
    } catch (e) {
      if (e.name === 'AbortError') turn.status = 'stopped';
      else {
        turn.status = 'error';
        turn.error = e instanceof TypeError ? 'The server is off or the connection broke.' : e.message;
      }
    } finally {
      turn.endedAt = Date.now();
      controller = null;
      setBusy(false);
      redraw(turn);
      showFromStart(turn);
      save();
      $('question').focus();
    }
  }

  /* ---------- server status ---------- */

  async function checkServer() {
    try {
      const health = await (await fetch(SERVER + '/health')).json();
      $('status').className = 'status on';
      $('status-text').textContent = (health.model || 'no model set') + (health.key ? '' : ' · no API key');
      $('offline').hidden = true;
    } catch (e) {
      $('status').className = 'status';
      $('status-text').textContent = 'Server off';
      $('offline').hidden = false;
    }
  }

  /* ---------- controls ---------- */

  $('ask-form').addEventListener('submit', (e) => {
    e.preventDefault();
    const text = $('question').value.trim();
    if (text) ask(text);
  });
  $('question').addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      if (e.isComposing || e.keyCode === 229) return;  // the Enter that confirms Japanese, Chinese or Korean input
      $('ask-form').requestSubmit();
    }
  });
  $('stop').addEventListener('click', () => { if (controller) controller.abort(); });
  for (const button of document.querySelectorAll('.suggestion')) {
    button.addEventListener('click', () => ask(button.textContent));
  }
  $('steps').addEventListener('change', () => {
    try { localStorage.setItem(STEPS_KEY, $('steps').checked ? 'on' : 'off'); } catch (e) { /* ignore */ }
    for (const t of turns) delete t.open;  // the switch sets every answer's steps
    drawAll();
    save();
  });
  $('new-chat').addEventListener('click', () => {
    chatId = crypto.randomUUID();
    turns = [];
    save();
    drawAll();
    $('question').focus();
  });
  $('copy-command').addEventListener('click', async () => {
    await navigator.clipboard.writeText($('command').textContent);
    $('copy-command').textContent = 'Copied';
    setTimeout(() => { $('copy-command').textContent = 'Copy'; }, 1500);
  });

  load();
  drawAll();
  $('chat').scrollTop = $('chat').scrollHeight;
  checkServer();
  setInterval(checkServer, 5000);
})();
