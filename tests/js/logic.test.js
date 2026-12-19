// Unit tests for extension/logic.js. Run: node --test tests/js
const test = require('node:test');
const assert = require('node:assert/strict');
const L = require('../../extension/logic.js');

test('paragraphs, bold, code and bullets become blocks, with no raw stars or backticks', () => {
  const blocks = L.parseMarkdown('Leading sector:\n\n* From `rank_sectors`: **XLC** +10.93%\n  * RSI 62.78\n* Rank 1');
  assert.deepEqual(blocks[0], { type: 'p', inline: [{ t: 'text', v: 'Leading sector:' }] });
  assert.equal(blocks[1].type, 'ul');
  assert.deepEqual(blocks[1].items[0].inline, [
    { t: 'text', v: 'From ' }, { t: 'code', v: 'rank_sectors' }, { t: 'text', v: ': ' },
    { t: 'b', v: 'XLC' }, { t: 'text', v: ' +10.93%' }]);
  assert.deepEqual(blocks[1].items[0].children, [{ inline: [{ t: 'text', v: 'RSI 62.78' }] }]);
  assert.equal(blocks[1].items.length, 2);
});

test('headings and numbered lists', () => {
  const blocks = L.parseMarkdown('## Filings\n1. 10-Q\n2. 8-K');
  assert.equal(blocks[0].type, 'h');
  assert.equal(blocks[1].type, 'ol');
  assert.equal(blocks[1].items.length, 2);
});

test('only https links become links; anything else stays text', () => {
  const ok = L.parseMarkdown('[SEC](https://www.sec.gov/x) and [bad](javascript:alert(1))')[0].inline;
  assert.deepEqual(ok[0], { t: 'a', v: 'SEC', href: 'https://www.sec.gov/x' });
  assert.ok(ok.every((i) => i.t !== 'a' || i.href.startsWith('https://')));
  assert.ok(ok.some((i) => i.t === 'text' && i.v.includes('javascript:')));
});

test('a lone star or an unclosed backtick is kept as text', () => {
  assert.deepEqual(L.parseMarkdown('5 * 3 and `x')[0].inline, [{ t: 'text', v: '5 * 3 and `x' }]);
});

test('tool inputs become one short line', () => {
  assert.equal(L.argsSummary({ ticker: 'XLC', days: 30 }), 'XLC · days 30');
  assert.equal(L.argsSummary({ ticker: 'XLC', indicators: ['sma20', 'rsi14'] }), 'XLC · sma20, rsi14');
  assert.equal(L.argsSummary({ ticker: 'NVDA', level: 130, direction: 'below' }), 'NVDA · level 130 · below');
  assert.equal(L.argsSummary({}), '');
  assert.ok(L.argsSummary({ ticker: 'A', note: 'x'.repeat(200) }).length <= 60);
});

const run = [
  { type: 'llm_reply', turn: 1, text: 'Pulling data.', tool_calls: [{ name: 'get_stock_news' }, { name: 'get_recent_filings' }] },
  { type: 'tool_call', turn: 1, id: 'a', name: 'get_stock_news', args: {} },
  { type: 'tool_call', turn: 1, id: 'b', name: 'get_recent_filings', args: {} },
  { type: 'tool_result', turn: 1, id: 'a', name: 'get_stock_news', ok: true, result: { items: [
    { date: '2026-12-18', title: 'Headline', link: 'https://news.example/a' },
    { date: '2026-12-17', title: 'Dup', link: 'https://news.example/a' },
    { date: '2026-12-16', title: 'Not https', link: 'http://x.example' }] } },
  { type: 'tool_result', turn: 1, id: 'b', name: 'get_recent_filings', ok: false, result: 'SEC needs a contact header.' },
  { type: 'llm_reply', turn: 2, text: 'Answer.', tool_calls: [] },
  { type: 'final', turn: 2, text: 'Answer.' }
];

test('sources are https links from good tool results, without repeats', () => {
  assert.deepEqual(L.collectSources(run), [{ date: '2026-12-18', title: 'Headline', link: 'https://news.example/a' }]);
});

test('the summary line counts steps, tools and errors', () => {
  assert.equal(L.statusText(run, false), '2 steps · 2 tools · 1 error');
  assert.equal(L.statusText(run.slice(0, 1), false), '1 step · 0 tools');
});

test('while working, the summary line says what is happening now', () => {
  assert.equal(L.statusText([], true), 'Thinking…');
  assert.equal(L.statusText(run.slice(0, 3), true), 'Calling get_stock_news, get_recent_filings…');
  assert.equal(L.statusText(run.slice(0, 4), true), 'Calling get_recent_filings…');
  assert.equal(L.statusText(run.slice(0, 5), true), 'Thinking…');
});
