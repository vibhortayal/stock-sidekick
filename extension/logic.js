/* Pure functions for the panel, with no DOM: answer formatting, tool summaries, sources and status text.
   The panel turns the blocks into DOM nodes with textContent only. Tested in tests/js with Node. */
(function (root) {
  'use strict';

  /* Inline text: **bold**, `code` and [text](https://link). Anything that does not match stays plain text. */
  function parseInline(text) {
    const out = [];
    const pattern = /\*\*([^*\n]+)\*\*|`([^`\n]+)`|\[([^\]\n]+)\]\((https:\/\/[^\s)]+)\)/g;
    let last = 0;
    let match;
    const push = (item) => {
      const prev = out[out.length - 1];
      if (item.t === 'text' && prev && prev.t === 'text') prev.v += item.v;
      else out.push(item);
    };
    while ((match = pattern.exec(text)) !== null) {
      if (match.index > last) push({ t: 'text', v: text.slice(last, match.index) });
      if (match[1] !== undefined) push({ t: 'b', v: match[1] });
      else if (match[2] !== undefined) push({ t: 'code', v: match[2] });
      else push({ t: 'a', v: match[3], href: match[4] });
      last = pattern.lastIndex;
    }
    if (last < text.length) push({ t: 'text', v: text.slice(last) });
    return out;
  }

  /* Blocks: paragraphs, headings, bullet lists (one level of sub-bullets) and numbered lists. */
  function parseMarkdown(text) {
    const blocks = [];
    let para = [];
    let list = null;
    const endPara = () => {
      if (para.length) blocks.push({ type: 'p', inline: parseInline(para.join('\n')) });
      para = [];
    };
    const endList = () => { if (list) blocks.push(list); list = null; };
    for (const line of String(text || '').split('\n')) {
      const bullet = line.match(/^(\s*)[*-]\s+(.*)$/);
      const numbered = line.match(/^(\s*)\d+[.)]\s+(.*)$/);
      const heading = line.match(/^#{1,6}\s+(.*)$/);
      const item = bullet || numbered;
      if (item) {
        endPara();
        const type = bullet ? 'ul' : 'ol';
        const nested = item[1].length >= 2 && list && list.items.length;
        if (nested) {
          list.items[list.items.length - 1].children.push({ inline: parseInline(item[2]) });
        } else {
          if (!list || list.type !== type) { endList(); list = { type: type, items: [] }; }
          list.items.push({ inline: parseInline(item[2]), children: [] });
        }
      } else if (heading) {
        endPara(); endList();
        blocks.push({ type: 'h', inline: parseInline(heading[1]) });
      } else if (!line.trim()) {
        endPara(); endList();
      } else {
        endList();
        para.push(line.trim());
      }
    }
    endPara(); endList();
    return blocks;
  }

  /* One short line for a tool's inputs: "XLC · days 30". */
  function argsSummary(args) {
    const parts = [];
    for (const [key, value] of Object.entries(args || {})) {
      const shown = Array.isArray(value) ? value.join(', ') : String(value);
      parts.push(key === 'ticker' || key === 'direction' || key === 'indicators' ? shown : key + ' ' + shown);
    }
    const line = parts.join(' · ');
    return line.length > 60 ? line.slice(0, 59) + '…' : line;
  }

  /* https links from tool results that worked (news, filings), without repeats. */
  function collectSources(events, limit) {
    const seen = new Set();
    const out = [];
    for (const e of events) {
      if (e.type !== 'tool_result' || !e.ok || !e.result || !Array.isArray(e.result.items)) continue;
      for (const item of e.result.items) {
        if (!item || typeof item.link !== 'string' || !item.link.startsWith('https://') || seen.has(item.link)) continue;
        seen.add(item.link);
        out.push({ date: String(item.date || ''), title: String(item.title || item.form || 'link'), link: item.link });
      }
    }
    return out.slice(0, limit || 8);
  }

  const plural = (n, word) => n + ' ' + word + (n === 1 ? '' : 's');

  /* The line on each answer's steps: live while it works, a count when it is done. */
  function statusText(events, busy) {
    if (busy) {
      const done = new Set(events.filter((e) => e.type === 'tool_result').map((e) => e.id));
      const waiting = events.filter((e) => e.type === 'tool_call' && !done.has(e.id)).map((e) => e.name);
      return waiting.length ? 'Calling ' + waiting.join(', ') + '…' : 'Thinking…';
    }
    const steps = events.filter((e) => e.type === 'llm_reply').length;
    const tools = events.filter((e) => e.type === 'tool_call').length;
    const failed = events.filter((e) => e.type === 'tool_result' && !e.ok).length;
    return plural(steps, 'step') + ' · ' + plural(tools, 'tool') + (failed ? ' · ' + plural(failed, 'error') : '');
  }

  const api = { parseInline, parseMarkdown, argsSummary, collectSources, statusText };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SidekickLogic = api;
})(typeof window !== 'undefined' ? window : globalThis);
