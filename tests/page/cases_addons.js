'use strict';

// The Add-ons tab: the switches, the reports of the sessions and the rows without data.

const assert = require('assert');
const { textOf } = require('./page');

const INBOX_ROW = 'Questions on the panel';
const NO_REPORTS = 'No session has reported yet.';
const LEFT_OUT = '! Not all reports could be read: there are too many sessions or reports.';
const POSITIONS = ['By default', 'On', 'Off'];
const NOT_REPORTED = 'No report from:';

async function onAddons(page) {
  await page.start();
  await page.openTab('addons');
}

function rows(page) {
  return page.tab('addons').querySelectorAll('tr').filter((row) => row.querySelector('strong'));
}

function row(page, title) {
  const found = rows(page).find((candidate) => candidate.querySelector('strong').textContent === title);
  assert(found, `no row "${title}"`);
  return found;
}

function entryOf(page, id) {
  return page.state.units.addons.data.find((addon) => addon.id === id);
}

function position(page, title, label) {
  return page.button(row(page, title), label);
}

// The label of the pressed position of the switch in the row.
function chosen(page, title) {
  const pressed = POSITIONS.filter((label) => position(page, title, label).getAttribute('aria-pressed') === 'true');
  assert.strictEqual(pressed.length, 1, `pressed in "${title}": ${pressed}`);
  return pressed[0];
}

function startOf(name) {
  return `devenv-shop-1a2b3c4d-${name}.20261224T120000Z.00000000`;
}

// The line of the sessions without a report: the last part of the reports of the row.
function lineAfterReports(page, title) {
  return row(page, title).querySelector('.reports').childNodes.at(-1);
}

// The line of a tool that the panel gives this many sessions for.
async function lineFor(page, number) {
  entryOf(page, 'reports').not_reported = Array.from({ length: number }, (_, index) => startOf(`codex-${index + 1}`));
  await onAddons(page);
  return textOf(lineAfterReports(page, 'Daily reports'));
}

function inboxSwitch(page) {
  return row(page, INBOX_ROW).querySelector('[role="switch"]');
}

module.exports = (it) => {
  for (const [from, on] of [['off', false], ['on', true]]) {
    it(`should send the other value of the inbox switch that is ${from}`, async (page) => {
      page.state.switches.inbox = on;
      await onAddons(page);
      await page.click(inboxSwitch(page));
      assert.deepStrictEqual(page.writes, [['/api/switch', { id: 'inbox', on: !on }]]);
    });
  }

  it('should send null for By default', async (page) => {
    await onAddons(page);
    await page.click(position(page, 'Baseline of owner load', 'By default'));
    assert.deepStrictEqual(page.writes, [['/api/switch', { id: 'baseline', on: null }]]);
  });

  for (const [label, on] of [['On', true], ['Off', false]]) {
    it(`should send the digest of the entry with ${label}`, async (page) => {
      await onAddons(page);
      await page.click(position(page, 'Daily reports', label));
      const seen = entryOf(page, 'reports').switch.digest;
      assert.deepStrictEqual(page.writes, [['/api/switch', { id: 'reports', on, seen }]]);
    });
  }

  it('should disable On and Off without a digest, and not By default', async (page) => {
    await onAddons(page);
    assert.deepStrictEqual(POSITIONS.map((label) => position(page, 'old-tool', label).disabled), [false, true, true]);
    await page.click(position(page, 'old-tool', 'On'));
    assert.deepStrictEqual(page.writes, []);
  });

  it('should send nothing for a click on the chosen position', async (page) => {
    page.state.switches.reports = true;
    await onAddons(page);
    assert.strictEqual(chosen(page, 'Daily reports'), 'On');
    await page.click(position(page, 'Daily reports', 'On'));
    assert.deepStrictEqual(page.writes, []);
  });

  for (const [label, on] of [['On', true], ['Off', false]]) {
    it(`should send a click on the chosen ${label} when the description changed`, async (page) => {
      page.state.switches.baseline = on;
      await onAddons(page);
      assert.strictEqual(chosen(page, 'Baseline of owner load'), label);
      await page.click(position(page, 'Baseline of owner load', label));
      const seen = entryOf(page, 'baseline').switch.digest;
      assert.deepStrictEqual(page.writes, [['/api/switch', { id: 'baseline', on, seen }]]);
    });
  }

  it('should take the position of a switch from the state, not from the entry', async (page) => {
    await onAddons(page);
    assert.strictEqual(chosen(page, 'Daily reports'), 'By default');
    page.state.switches.reports = true;
    await page.poll();
    assert.strictEqual(chosen(page, 'Daily reports'), 'On');
  });

  it('should show By default for a switch that the state holds no value for', async (page) => {
    await onAddons(page);
    assert.strictEqual(chosen(page, 'Baseline of owner load'), 'Off');
    delete page.state.switches.baseline;
    await page.poll();
    assert.strictEqual(chosen(page, 'Baseline of owner load'), 'By default');
  });

  it('should take the position of the inbox switch from the state', async (page) => {
    page.state.switches.inbox = false;
    await onAddons(page);
    assert.strictEqual(inboxSwitch(page).getAttribute('aria-checked'), 'false');
  });

  it('should show a summary in its own block, apart from the line of marks', async (page) => {
    await onAddons(page);
    const [report] = row(page, 'Session self-test').querySelectorAll('li');
    const marks = report.querySelector('div');
    const block = report.querySelector('blockquote');
    assert(block, 'the summary has no block of its own');
    assert.strictEqual(textOf(block), '12 checks passed');
    assert(textOf(marks).startsWith('✓ ok · claude-1 · '), textOf(marks));
    assert(!textOf(marks).includes('12 checks passed'));
  });

  it('should say that no session has reported', async (page) => {
    await onAddons(page);
    assert(textOf(row(page, 'Daily reports')).includes(NO_REPORTS));
  });

  it('should say that reports are left out, and not that no session has reported', async (page) => {
    entryOf(page, 'reports').reports_left_out = true;
    await onAddons(page);
    const text = textOf(row(page, 'Daily reports'));
    assert(text.includes(LEFT_OUT), text);
    assert(!text.includes(NO_REPORTS), text);
  });

  it('should say that reports are left out under the reports that are there', async (page) => {
    entryOf(page, 'selftest').reports_left_out = true;
    await onAddons(page);
    assert.strictEqual(row(page, 'Session self-test').querySelectorAll('li').length, 2);
    assert(textOf(row(page, 'Session self-test')).includes(LEFT_OUT));
  });

  it('should name the sessions without a report after the reports, muted', async (page) => {
    await onAddons(page);
    const line = lineAfterReports(page, 'Session self-test');
    assert.strictEqual(textOf(line), `${NOT_REPORTED} codex-1`);
    assert.strictEqual(line.className, 'note');
    assert.strictEqual(textOf(lineAfterReports(page, 'Daily reports')), `${NOT_REPORTED} claude-1, codex-1`);
  });

  it('should name the sessions of the entry, not those of the session list', async (page) => {
    entryOf(page, 'reports').not_reported = [startOf('codex-7')];
    page.state.sessions = [];
    await onAddons(page);
    assert.strictEqual(textOf(lineAfterReports(page, 'Daily reports')), `${NOT_REPORTED} codex-7`);
  });

  for (const [what, value] of [['null', null], ['an empty list', []], ['no list, as of an older panel', undefined]]) {
    it(`should show no line about missing reports for ${what}`, async (page) => {
      entryOf(page, 'reports').not_reported = value;
      await onAddons(page);
      assert(!textOf(row(page, 'Daily reports')).includes(NOT_REPORTED));
      assert(textOf(row(page, 'Daily reports')).includes(NO_REPORTS));
    });
  }

  it('should name ten sessions without a report and count none more', async (page) => {
    const line = await lineFor(page, 10);
    assert(line.endsWith('codex-9, codex-10'), line);
  });

  it('should name ten sessions without a report and count the others', async (page) => {
    const line = await lineFor(page, 13);
    assert(line.startsWith(`${NOT_REPORTED} codex-1, codex-2, `), line);
    assert(line.endsWith('codex-9, codex-10 and 3 more'), line);
  });

  it('should say in Russian which sessions have no report', async (page) => {
    await lineFor(page, 11);
    await page.chooseLanguage('ru');
    const line = textOf(lineAfterReports(page, 'Ежедневные отчёты'));
    assert(line.startsWith('Нет отчёта: codex-1, '), line);
    assert(line.endsWith('codex-10 и ещё 1'), line);
  });

  it('should show the inbox and one row for each other stored switch without data', async (page) => {
    page.state.units.addons = { data: null, read_at: null, problem: 'failed' };
    await onAddons(page);
    const titles = rows(page).map((found) => found.querySelector('strong').textContent);
    assert.deepStrictEqual(titles, [INBOX_ROW, 'baseline', 'old-tool']);
    assert(inboxSwitch(page), 'the inbox row has no switch');
    assert.strictEqual(chosen(page, 'baseline'), 'Off');
    assert.strictEqual(chosen(page, 'old-tool'), 'Off');
  });
};
