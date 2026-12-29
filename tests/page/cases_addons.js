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

function session(name, changes = {}) {
  return {
    start: startOf(name),
    name: `devenv-shop-1a2b3c4d-${name}`,
    agent: name.split('-')[0],
    role: '',
    started: '2026-12-24T12:00:00Z',
    connected: true,
    open_cards: 0,
    gh_auto: null,
    ...changes
  };
}

function ghBox(page) {
  return page.tab('addons').querySelector('.gh');
}

// The line of the only session in the box whose name starts with `who`.
function ghLine(page, who) {
  const found = ghBox(page).querySelectorAll('li').filter((item) => textOf(item.querySelector('strong')) === who);
  assert.strictEqual(found.length, 1, `not one line of "${who}": ${textOf(ghBox(page))}`);
  return found[0];
}

function ghSwitch(page, who) {
  return ghLine(page, who).querySelector('[role="switch"]');
}

// Shows the box for these sessions alone.
async function onGhBox(page, sessions, notices = []) {
  Object.assign(page.state, { sessions, cards: [], recent: [], notices });
  await onAddons(page);
}

module.exports = (it) => {
  it('should show the switch for gh at each session that has it, else why there is none', async (page) => {
    const image = 'Start a new session. If the switch is missing there too, build the image again with the add-on.';
    const shown = [
      ['claude-1', { gh_auto: false }, 'Claude · claude-1', 'false', ''],
      ['claude-2', { gh_auto: true, role: 'docs' }, 'Claude · claude-2 · docs', 'true', ''],
      ['shell-1', { gh_auto: false }, 'shell · shell-1', 'false', ''],
      ['claude-3', {}, 'Claude · claude-3', null, image],
      ['shell-2', {}, 'shell · shell-2', null, image],
      ['codex-1', {}, 'Codex · codex-1', null, 'Only for Claude.'],
      ['agy-1', {}, 'agy · agy-1', null, 'Only for Claude.'],
      ['claude-4', { connected: false, gh_auto: true }, 'Claude · claude-4', 'true', 'the permission is still there']
    ];
    const hidden = [session('claude-5', { connected: false, gh_auto: false }),
      session('codex-2', { connected: false })];
    await onGhBox(page, [...shown.map(([name, changes]) => session(name, changes)), ...hidden]);
    assert.strictEqual(ghBox(page).querySelectorAll('li').length, shown.length);
    for (const [, , who, isOn, note] of shown) {
      assert.strictEqual(ghSwitch(page, who)?.getAttribute('aria-checked') ?? null, isOn, who);
      const notes = ghLine(page, who).querySelectorAll('p').map(textOf);
      assert.deepStrictEqual(notes.map((text) => text.includes(note)), note ? [true] : [], who);
    }
    const [head, what] = ghBox(page).childNodes.map(textOf);
    assert.strictEqual(head, 'GitHub without questions');
    assert(what.includes('go out without your look, and so do merges'), what);
  });

  it('should stand between the allowlist and the table', async (page) => {
    await onAddons(page);
    const root = page.tab('addons').childNodes.at(-1);
    assert.deepStrictEqual(root.childNodes.slice(0, 3).map((node) => node.className),
      ['box allowlist', 'box gh', 'addons']);
  });

  it('should turn the switch for gh of one session on and off, also as Activity shows it', async (page) => {
    const owner = session('claude-1', { gh_auto: false });
    await onGhBox(page, [owner, session('claude-2', { gh_auto: false })]);
    for (const on of [true, false]) {
      ghSwitch(page, 'Claude · claude-1').focus();
      owner.gh_auto = on;
      await page.click(ghSwitch(page, 'Claude · claude-1'));
      assert.deepStrictEqual(page.writes.pop(), ['/api/gh-auto', { start: owner.start, on }]);
      const control = ghSwitch(page, 'Claude · claude-1');
      assert.strictEqual(control.getAttribute('aria-checked'), String(on));
      assert(page.document.activeElement === control, 'the focus is not on the switch');
      await page.openTab('activity');
      const states = page.tab('activity').querySelectorAll('[role="switch"]');
      assert.deepStrictEqual(states.map((node) => node.getAttribute('aria-checked')), [String(on), 'false']);
      await page.openTab('addons');
    }
  });

  it('should not build the box again for a state that changes nothing in it', async (page) => {
    const owner = session('claude-1', { gh_auto: false });
    await onGhBox(page, [owner]);
    const before = ghSwitch(page, 'Claude · claude-1');
    page.state.now = '2026-12-24T12:31:00Z';
    owner.open_cards = 3;
    await page.poll();
    assert(ghSwitch(page, 'Claude · claude-1') === before, 'the box was built again');
  });

  it('should tell two equal sessions apart by the end of their start', async (page) => {
    const twin = session('claude-1', { start: startOf('claude-1').replace(/0{8}$/, 'abcd0001') });
    await onGhBox(page, [session('claude-1'), twin]);
    assert(ghLine(page, 'Claude · claude-1 · 00000000') && ghLine(page, 'Claude · claude-1 · abcd0001'));
  });

  for (const [what, sessions, notice, line] of [
    ['no session', [], null, 'No session with a panel is connected.'],
    ['only a lost session', [session('claude-1', { connected: false })], null, 'No session with a panel is connected.'],
    ['a session that could not be read', [], ['session', startOf('claude-1'), 'session', 'invalid'],
      'The panel could not read every session.'],
    ['an answer that was cut', [], ['workspace', '', '.', 'cut'], 'The panel could not read every session.'],
    ['too many sessions', [session('codex-1')], ['session', '', 'sessions', 'too-many'],
      'The panel reached its session limit. Some sessions may be missing.'],
    ['no session left in a cut answer', [], ['session', '', 'sessions', 'cut'],
      'The panel reached its session limit. Some sessions may be missing.']
  ]) {
    it(`should say in the box for gh what is true with ${what}`, async (page) => {
      const [source, start, file, problem] = notice || [];
      await onGhBox(page, sessions, notice ? [{ source, start, file, problem, errors: [] }] : []);
      const [, , ...lines] = ghBox(page).childNodes.filter((node) => node.tagName !== 'UL').map(textOf);
      assert.deepStrictEqual(lines, [line]);
    });
  }

  it('should say at the session why a press was not done, also when it is lost by then', async (page) => {
    // With a card, for the state keeps no lost session without one.
    const owner = session('claude-1', { gh_auto: false, open_cards: 1 });
    await onGhBox(page, [owner, session('claude-2', { gh_auto: false })]);
    page.refusal = 'session-not-connected';
    owner.connected = false;
    await page.click(ghSwitch(page, 'Claude · claude-1'));
    assert.deepStrictEqual(ghLine(page, 'Claude · claude-1').querySelectorAll('p').map(textOf),
      ['! The connection to this session is lost, so the switch stays off.']);
    assert.strictEqual(ghBox(page).querySelectorAll('.bad').length, 1);
  });

  it('should take the permission of a lost session back, and then its line away', async (page) => {
    const lost = session('claude-1', { connected: false, gh_auto: true });
    await onGhBox(page, [lost, session('claude-2', { gh_auto: false })]);
    const control = ghSwitch(page, 'Claude · claude-1');
    assert.strictEqual(control.getAttribute('aria-label'), 'GitHub without questions · Claude · claude-1');
    lost.gh_auto = false;
    await page.click(control);
    assert.deepStrictEqual(page.writes, [['/api/gh-auto', { start: lost.start, on: false }]]);
    assert.deepStrictEqual(ghBox(page).querySelectorAll('strong').map(textOf), ['Claude · claude-2']);
  });

  it('should say of a press without an answer that its result is not known until a new state', async (page) => {
    await onGhBox(page, [session('claude-1', { gh_auto: false })]);
    Object.assign(page, { isAnswerLost: true, isOffline: true });
    await page.click(ghSwitch(page, 'Claude · claude-1'));
    const said = () => textOf(ghLine(page, 'Claude · claude-1')).includes('it is not known whether this was done');
    assert(said(), textOf(ghBox(page)));
    page.isOffline = false;
    await page.poll();
    assert(!said(), textOf(ghBox(page)));
  });

  it('should keep the result of a press on its own tab', async (page) => {
    await onGhBox(page, [session('claude-1', { gh_auto: false })]);
    const shows = (id) => textOf(page.tab(id)).includes('does not know this switch');
    const press = (id) => page.click(page.tab(id).querySelector('.gh').querySelector('[role="switch"]'));
    for (const [pressed, other] of [['addons', 'activity'], ['activity', 'addons']]) {
      await page.openTab(pressed);
      page.refusal = 'no-gh-switch';
      await press(pressed);
      assert(shows(pressed), textOf(page.tab(pressed)));
      await page.openTab(other);
      assert(!shows(other), textOf(page.tab(other)));
      // The next press that works takes the line away.
      await page.openTab(pressed);
      await press(pressed);
      assert(!shows(pressed), textOf(page.tab(pressed)));
    }
  });

  it('should show the result of the last press only: of a tool or of the switch for gh', async (page) => {
    page.state.sessions = [session('claude-1', { gh_auto: false })];
    await onAddons(page);
    const status = () => textOf(page.tab('addons').querySelector('.status'));
    await page.click(inboxSwitch(page));
    assert.strictEqual(status(), '✓ Saved.');
    page.refusal = 'no-gh-switch';
    await page.click(ghSwitch(page, 'Claude · claude-1'));
    assert.deepStrictEqual([status(), ghBox(page).querySelectorAll('.bad').length], ['', 1]);
    await page.click(inboxSwitch(page));
    assert.deepStrictEqual([status(), ghBox(page).querySelectorAll('.bad').length], ['✓ Saved.', 0]);
  });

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
