'use strict';

// The Activity tab: what it says of each session from the state alone, and what it does not claim.

const assert = require('assert');
const { textOf } = require('./page');

const UNKNOWN = 'Activity unknown';
const WITH_CARDS = 'With open cards';
const LOST = 'Connection lost';
const WAITING = 'Waiting for you';
const HOST_RUNS = 'Asked host runs';
const NOT_TAKEN = 'Answer sent, card still open';
const CLOSED = 'Last closed cards';
const NO_SESSIONS = 'No session with a panel is connected.';
const SESSIONS_CUT = 'The panel reached its session limit. Some sessions may be missing.';
const SESSIONS_UNREAD = 'The panel could not read every session.';
const STATE_CUT = 'The answer of the panel was too large: cards or closed cards are left out.';
const HOST_RUN_OLD = 'Asked only. The panel cannot tell whether the script was started or has ended.';
const HOST_RUN_WHAT = 'The panel knows only of a run that was started with the command of the card. ' +
  'The exit code is that of the command. It does not prove what the script did.';
const HOST_RUN_WHAT_RU = 'Пульт знает только о запуске командой с карточки. Код выхода — это код команды. ' +
  'Он не доказывает, что сделал скрипт.';
const STARTED = '2026-12-24T12:13:00Z';
const ENDED = '2026-12-24T12:14:30Z';
const SCRIPT = 'docs/T-12/logs/check.sh';
const CHANGED = '! The card changed after your answer: the answer does not count. Answer in the terminal.';
const STOP = '⛔ Answer in the terminal of the session.';
const FAILED = '! This part of the panel failed. The other parts work.';
const MARKUP = '<img src=x onerror=alert(1)><b>bold</b>';
// What would claim that a session or a run goes on or has ended well.
const CLAIMS = /\b(working|works|running|runs|busy|active|finished|ended|succeeded|done|over)\b/i;
const CLAIMS_RU = /работает|выполняет|запущен|ид[её]т|заверш|успеш|оконч/i;
const KINDS = ['choice', 'confirm', 'text', 'note', 'stop', 'host-run'];

async function onActivity(page) {
  await page.start();
  await page.openTab('activity');
}

function tab(page) {
  return page.tab('activity');
}

function groupTitles(page) {
  return tab(page).querySelectorAll('h2').map((heading) => heading.textContent);
}

function blocks(page) {
  return tab(page).querySelectorAll('.block');
}

// The block of the session whose head starts with `who`.
function block(page, who) {
  const found = blocks(page).filter((node) => textOf(node.querySelector('.head')).startsWith(`${who} · `));
  assert.strictEqual(found.length, 1, `not one block of "${who}": ${textOf(tab(page))}`);
  return found[0];
}

function claude(page) {
  return block(page, 'Claude · claude-1');
}

function codex(page) {
  return block(page, 'Codex · codex-1 · review checkout');
}

function listOf(node, title) {
  return node.querySelectorAll('.list').find((list) => list.querySelector('h3')?.textContent === title);
}

function lines(node, title) {
  const list = listOf(node, title);
  assert(list, `no list "${title}" in: ${textOf(node)}`);
  return list.querySelectorAll('li');
}

function titles(node, title) {
  return lines(node, title).map((line) => line.querySelector('strong').textContent);
}

// The line of the card, the only one with this title.
function line(page, title) {
  const found = tab(page).querySelectorAll('li').filter((item) => item.querySelector('strong')?.textContent === title);
  assert.strictEqual(found.length, 1, `not one line "${title}": ${textOf(tab(page))}`);
  return found[0];
}

// The hour and minute as the page writes them; before them it can write the day.
function assertTime(text, before, time, language = 'en') {
  const clock = new Intl.DateTimeFormat(language, { hour: '2-digit', minute: '2-digit' }).format(new Date(time));
  assert(new RegExp(`${before}(\\S+, )?${clock}`).test(text), `no "${before}${clock}" in: ${text}`);
}

// `expected` holds each time as <ISO time>: the page writes its hour and minute, and can write the day before them.
function assertLine(text, expected, language = 'en') {
  const clock = new Intl.DateTimeFormat(language, { hour: '2-digit', minute: '2-digit' });
  const pattern = expected.split(/<([^<>]+Z)>/).map((piece, index) => index % 2
    ? `(\\S+, )?${clock.format(new Date(piece))}`
    : piece.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('');
  assert(new RegExp(`^${pattern}$`).test(text), `not "${expected}" but: ${text}`);
}

// The lines of the run under one card, each with its tone.
function runParts(node) {
  const found = node.querySelectorAll('.run');
  assert(found.length < 2, `two run blocks: ${textOf(node)}`);
  return found.length ? found[0].elements : [];
}

function runTexts(page, title) {
  return runParts(line(page, title)).map(textOf);
}

function hostRunNote(page, list) {
  return textOf(listOf(claude(page), list).querySelector('p'));
}

// The closed card with this id.
function closedLine(page, id) {
  const found = tab(page).querySelectorAll('li').filter((item) => textOf(item).includes(id));
  assert.strictEqual(found.length, 1, `not one closed line "${id}": ${textOf(tab(page))}`);
  return found[0];
}

/* A state of a case's own */

function session(name, changes = {}) {
  const full = `devenv-shop-1a2b3c4d-${name}`;
  return {
    start: `${full}.20261224T120000Z.00000000`,
    name: full,
    agent: 'claude',
    role: '',
    started: '2026-12-24T12:00:00Z',
    connected: true,
    open_cards: 0,
    ...changes
  };
}

// An entry of `cards` as the server gives it; the number makes its id.
function cardEntry(owner, number, { kind = 'choice', state = 'open', later = false, waiting = 60, ...card } = {}) {
  const id = `q-20261224T120000Z-${String(number).padStart(8, '0')}`;
  const options = [{ label: 'Yes', leads_to: 'It is done.' }, { label: 'No', leads_to: 'It stays.' }];
  return {
    start: owner.start,
    session: owner.name,
    agent: owner.agent,
    role: owner.role,
    connected: owner.connected,
    id,
    sha256: '1'.repeat(64),
    state: owner.connected ? state : 'not-connected',
    later,
    waiting_seconds: waiting,
    card: {
      format: 1,
      id,
      created: '2026-12-24T12:00:00Z',
      kind,
      title: `card ${number}`,
      question: 'Which one?',
      blocking: false,
      wake: 'waiter',
      ...(['choice', 'confirm'].includes(kind) && { options }),
      ...(kind === 'host-run' && { script: 'docs/T-12/logs/check.sh' }),
      ...card
    },
    answer: ['sent', 'changed'].includes(state) ? { answered: '2026-12-24T12:05:00Z', seen: true } : null,
    host_command: null
  };
}

// A host-run card of a panel that records runs; `run` is null without a record.
function hostRunEntry(owner, number, run = null, changes = {}) {
  const entry = cardEntry(owner, number, { kind: 'host-run', ...changes });
  return { ...entry, host_command: 'recorder -- bash -c check', host_command_recorded: true, run };
}

// The record of an open card, as the state holds it.
function record(state, changes = {}) {
  if (state === 'unusable' || state === 'not-read') return { state };
  const end = state === 'ended' ? { ended: ENDED, exit: 0 } : {};
  return { state, run: 1, started: STARTED, same_card: true, ...end, ...changes };
}

// A closing note with the record of a run: the record of a closed card has no `same_card`.
function ranNote(owner, number, run, texts = { title: 'Check the totals', script: SCRIPT }) {
  const { same_card: _, ...kept } = run;
  return { ...closedNote(owner, number), run: { ...kept, ...texts } };
}

function closedNote(owner, number, reason = 'taken') {
  const id = `q-20261224T110000Z-${String(number).padStart(8, '0')}`;
  const closed = `2026-12-24T11:${String(number).padStart(2, '0')}:00Z`;
  return { start: owner.start, session: owner.name, agent: owner.agent, id, reason, closed };
}

function fileNotice(owner, file = 'cards/notes.txt') {
  return { source: 'session', start: owner.start, file, problem: 'bad-name', errors: [] };
}

function stateNotice(source, file, problem) {
  return { source, start: '', file, problem, errors: [] };
}

// Nothing of the example state but what is given. The cards of a session set its `open_cards`.
function only(page, sessions, { cards = [], recent = [], notices = [] } = {}) {
  for (const owner of sessions) {
    const own = cards.filter((entry) => entry.start === owner.start).length;
    if (own) owner.open_cards = own;
  }
  Object.assign(page.state, { sessions, cards, recent, notices });
}

// The titles of the rows under these titles of the Questions tab.
function listedByQuestions(page, ...groups) {
  let group = '';
  const found = [];
  for (const node of page.byId('card-list').childNodes) {
    if (node.tagName === 'H2') group = node.textContent;
    else if (groups.includes(group)) found.push(node.querySelector('strong').textContent);
  }
  return found;
}

module.exports = (it) => {
  it('should call a connected session without a card "activity unknown"', async (page) => {
    only(page, [session('claude-1')]);
    await onActivity(page);
    assert.deepStrictEqual(groupTitles(page), [UNKNOWN]);
    assert(textOf(tab(page)).includes('Connected, and the panel knows of no open card.'), textOf(tab(page)));
  });

  it('should have no word like working or running in a session head or a card line', async (page) => {
    for (const entry of page.state.cards) entry.card.title = `card ${entry.id.slice(-4)}`;
    page.state.sessions.push(session('claude-2'));
    await onActivity(page);
    // Without the run lines: those name the end of a command, and have cases of their own.
    const withoutRuns = (node) => node.querySelectorAll('.run').reduce((text, run) => text.replace(textOf(run), ''),
      textOf(node));
    const shown = () => tab(page).querySelectorAll('.head, li, .quiet').map(withoutRuns);
    assert(shown().length > 8, textOf(tab(page)));
    for (const text of shown()) assert(!CLAIMS.test(text), text);
    await page.chooseLanguage('ru');
    for (const text of shown()) assert(!CLAIMS_RU.test(text), text);
  });

  it('should put a decision, a host run and a sent answer each in its own list', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], {
      cards: [cardEntry(owner, 1), cardEntry(owner, 2, { kind: 'host-run' }), cardEntry(owner, 3, { state: 'sent' })]
    });
    await onActivity(page);
    assert.deepStrictEqual([WAITING, HOST_RUNS, NOT_TAKEN].map((title) => titles(claude(page), title)),
      [['card 1'], ['card 2'], ['card 3']]);
    const sent = textOf(line(page, 'card 3'));
    assertTime(sent, 'sent at ', '2026-12-24T12:05:00Z');
    // It waits for its session and no more for the owner.
    assert(!sent.includes('waits'), sent);
  });

  it('should say of a host run of an older panel that it was only asked for, with its script and time', async (page) => {
    for (const entry of page.state.cards) delete entry.run;
    await onActivity(page);
    const list = listOf(codex(page), HOST_RUNS);
    assert(textOf(list).includes(HOST_RUN_OLD), textOf(list));
    assert.strictEqual(list.querySelectorAll('.run').length, 0, textOf(list));
    const asked = line(page, 'Run the integration tests');
    assert.strictEqual(asked.querySelector('code').textContent, 'docs/T-7-reports/logs/itests-reports.sh');
    assertTime(textOf(asked), 'asked at ', '2026-12-24T12:12:00Z');
  });

  it('should hold in its two waiting lists exactly the cards that Questions has waiting and later', async (page) => {
    const sessions = [];
    const cards = [];
    let number = 0;
    for (const [state, later, connected] of [['open', false, true], ['open', true, true], ['changed', false, true],
      ['changed', true, true], ['sent', false, true], ['sent', true, true], ['open', false, false]]) {
      const owner = session(`claude-${sessions.length + 1}`, { connected });
      owner.start = `${owner.name}.20261224T12000${sessions.length}Z.00000000`;
      sessions.push(owner);
      for (const kind of KINDS) cards.push(cardEntry(owner, ++number, { kind, state, later }));
    }
    only(page, sessions, { cards });
    await onActivity(page);
    const listed = blocks(page).flatMap((node) => [WAITING, HOST_RUNS]
      .flatMap((title) => listOf(node, title) ? titles(node, title) : []));
    const questions = listedByQuestions(page, WAITING, 'Later');
    assert.strictEqual(questions.length, 4 * KINDS.length);
    assert.deepStrictEqual(listed.sort(), questions.sort());
  });

  it('should show the changed text on a decision and on a host run', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], {
      cards: [cardEntry(owner, 1, { state: 'changed' }), cardEntry(owner, 2, { state: 'changed', kind: 'host-run' }),
        cardEntry(owner, 3)]
    });
    await onActivity(page);
    assert.deepStrictEqual(titles(claude(page), HOST_RUNS), ['card 2']);
    assert.deepStrictEqual(['card 1', 'card 2', 'card 3'].map((title) => textOf(line(page, title)).includes(CHANGED)),
      [true, true, false]);
  });

  it('should send a stop card to the terminal', async (page) => {
    await onActivity(page);
    assert(textOf(line(page, 'Allow the commit')).includes(STOP));
    assert(titles(claude(page), WAITING).includes('Allow the commit'));
    assert(!textOf(line(page, 'How to keep the old click prices')).includes(STOP));
  });

  it('should show a card of a lost session only under "Connection lost", without an answer', async (page) => {
    const owner = session('agy-1', { agent: 'agy', connected: false });
    const answered = cardEntry(owner, 1);
    answered.answer = { answered: '2026-12-24T12:05:00Z', text: 'the answer' };
    only(page, [owner], { cards: [answered, cardEntry(owner, 2, { kind: 'host-run' })] });
    await onActivity(page);
    assert.deepStrictEqual(groupTitles(page), [LOST]);
    const lost = block(page, 'agy · agy-1');
    assert.deepStrictEqual(lost.querySelectorAll('li').map(textOf), ['card 1', 'card 2']);
    // Counts and not nodes: the report of a failed comparison of nodes would print the whole page.
    assert.strictEqual(lost.querySelectorAll('h3').length, 0);
    assert.deepStrictEqual(lost.querySelectorAll('button').map(textOf), ['Remove']);
    assert(textOf(lost.querySelector('.head')).includes('✕ connection lost'), textOf(lost));
  });

  it('should show the switch for gh only for a session that has it, and what it lets out', async (page) => {
    const changes = [{ gh_auto: false }, { gh_auto: true, open_cards: 1 }, { gh_auto: null }, {},
      { connected: false, gh_auto: false }, { connected: false, gh_auto: true }];
    only(page, changes.map((change, index) => session(`claude-${index + 1}`, { ...change, start: `start-${index}` })));
    await onActivity(page);
    const switches = tab(page).querySelectorAll('.gh');
    assert.deepStrictEqual(switches.map((node) => node.querySelector('button').getAttribute('aria-checked')),
      ['true', 'false', 'true']);
    for (const words of ['all Claude conversations in the container of the session', 'branches', 'pull requests',
      'comments', 'merges where you have allowed them', 'a marker that a host script wrote goes on']) {
      assert(textOf(switches[0]).includes(words), `not "${words}" in: ${textOf(switches[0])}`);
    }
    assert(textOf(switches[2]).includes('The permission is still there'), textOf(switches[2]));
  });

  it('should turn the switch for gh on and off, and keep the focus on it', async (page) => {
    const owner = session('claude-1', { gh_auto: false });
    only(page, [owner]);
    await onActivity(page);
    for (const on of [true, false]) {
      owner.gh_auto = on;
      await page.click(page.button(tab(page), 'GitHub without questions'));
      const control = page.button(tab(page), 'GitHub without questions');
      assert.deepStrictEqual(page.writes.pop(), ['/api/gh-auto', { start: owner.start, on }]);
      assert.strictEqual(control.getAttribute('aria-checked'), String(on));
      assert(page.document.activeElement === control, 'the focus is not on the switch');
    }
  });

  it('should go from the switch of a lost session to its "Remove" when the switch goes away', async (page) => {
    const lost = session('claude-1', { connected: false, gh_auto: true });
    only(page, [lost], { cards: [cardEntry(lost, 1)] });
    await onActivity(page);
    const control = page.button(tab(page), 'GitHub without questions');
    control.focus();
    lost.gh_auto = false;
    await page.click(control);
    assert.deepStrictEqual(page.writes, [['/api/gh-auto', { start: lost.start, on: false }]]);
    assert.strictEqual(tab(page).querySelectorAll('.gh').length, 0);
    assert(page.document.activeElement === page.button(tab(page), 'Remove'), 'the focus is not on "Remove"');
  });

  it('should remove one lost session, or all that are shown', async (page) => {
    const lost = [1, 2].map((number) => session(`claude-${number}`, { connected: false, start: `start-${number}` }));
    only(page, [session('claude-3'), ...lost], { cards: lost.map((owner, index) => cardEntry(owner, index)) });
    page.answers.set('/api/clear', { not_cleared: [] });
    await onActivity(page);
    assert(textOf(tab(page)).includes('An agent that still waits for an answer gets none.'), textOf(tab(page)));
    await page.click(page.button(block(page, 'Claude · claude-1'), 'Remove'));
    await page.click(page.button(tab(page), 'Remove all'));
    assert.deepStrictEqual(page.writes,
      [['/api/clear', { starts: ['start-1'] }], ['/api/clear', { starts: ['start-1', 'start-2'] }]]);
  });

  it('should offer nothing to remove without a lost session', async (page) => {
    only(page, [session('claude-1')]);
    await onActivity(page);
    assert.strictEqual(tab(page).querySelectorAll('button').length, 0, textOf(tab(page)));
  });

  it('should say at a session that was not removed why, also when it is connected again', async (page) => {
    const back = session('claude-1', { connected: false });
    only(page, [back], { cards: [cardEntry(back, 1)] });
    await onActivity(page);
    page.answers.set('/api/clear', { not_cleared: [{ start: back.start, error: 'session-connected' }] });
    back.connected = true;
    await page.click(page.button(tab(page), 'Remove all'));
    assert.deepStrictEqual(groupTitles(page), [WITH_CARDS]);
    assert(textOf(claude(page)).includes('! This session is connected, or the panel cannot tell. Its cards stay.'));
  });

  it('should keep only the session that was not removed, and say why', async (page) => {
    const [gone, kept] = [1, 2].map((number) => session(`claude-${number}`,
      { connected: false, start: `start-${number}` }));
    only(page, [gone, kept], { cards: [cardEntry(gone, 1), cardEntry(kept, 2)] });
    await onActivity(page);
    page.answers.set('/api/clear', { not_cleared: [{ start: kept.start, error: 'not-cleared' }] });
    only(page, [kept], { cards: [cardEntry(kept, 2)] });
    await page.click(page.button(tab(page), 'Remove all'));
    assert.strictEqual(blocks(page).length, 1);
    assert(textOf(block(page, 'Claude · claude-2')).includes('! The cards of this session could not be moved.'));
  });

  it('should say of a press during another write that it was not sent', async (page) => {
    const owner = session('claude-1', { gh_auto: false });
    const lost = session('claude-2', { connected: false });
    only(page, [owner, lost], { cards: [cardEntry(lost, 1)] });
    page.answers.set('/api/clear', { not_cleared: [] });
    await onActivity(page);
    const release = page.holdAnswers();
    await page.click(page.button(tab(page), 'GitHub without questions'));
    await page.click(page.button(tab(page), 'Remove'));
    const isSaid = () => textOf(block(page, 'Claude · claude-2')).includes('so this one was not sent');
    assert(isSaid(), textOf(tab(page)));
    await release();
    assert(isSaid(), 'the end of the other write took the line away');
    assert.strictEqual(page.writes.length, 1);
    await page.click(page.button(tab(page), 'Remove'));
    assert(!isSaid(), textOf(tab(page)));
  });

  for (const [label, place] of [['GitHub without questions', '.quiet'], ['Remove', '.block'],
    ['Remove all', '.group']]) {
    it(`should say of "${label}" without an answer that its result is not known until a new state`, async (page) => {
      const owner = session('claude-1', { gh_auto: false });
      const lost = session('claude-2', { connected: false });
      only(page, [owner, lost], { cards: [cardEntry(lost, 1)] });
      await onActivity(page);
      page.isAnswerLost = true;
      page.isOffline = true;
      await page.click(page.button(tab(page), label));
      await page.poll();
      const shownLines = () => tab(page).querySelectorAll('.bad').filter((node) => node.isShown());
      const [said, ...others] = shownLines();
      assert(textOf(said).includes('it is not known whether this was done'), textOf(said));
      assert.strictEqual(others.length, 0);
      assert(tab(page).querySelectorAll(place).some((node) => node.contains(said)), 'the line stands elsewhere');
      page.isOffline = false;
      await page.poll();
      assert.deepStrictEqual(shownLines().map(textOf), []);
    });
  }

  it('should put blocking cards first and put-off cards last', async (page) => {
    const owner = session('claude-1');
    const put = (number, changes) => cardEntry(owner, number, changes);
    only(page, [owner], {
      cards: [put(2, { blocking: true, waiting: 100 }),
        put(3, { blocking: true, waiting: 900, later: true }), put(4, { blocking: true, waiting: 200 }),
        put(6, { waiting: 900 }), put(5, { waiting: 900 }),
        put(7, { state: 'sent', waiting: 10 }), put(8, { state: 'sent', blocking: true, later: true })]
    });
    await onActivity(page);
    assert.deepStrictEqual(titles(claude(page), WAITING), [4, 2, 5, 6, 3].map((number) => `card ${number}`));
    assert(textOf(line(page, 'card 3')).includes('◷ later'));
    // Only a card that waits for the owner is put off.
    assert.deepStrictEqual(titles(claude(page), NOT_TAKEN), ['card 8', 'card 7']);
    assert(!textOf(line(page, 'card 8')).includes('later'), textOf(line(page, 'card 8')));
  });

  it('should keep two starts of one name apart', async (page) => {
    const first = session('claude-1');
    const second = session('claude-1');
    second.start = `${second.name}.20261224T121500Z.00000001`;
    only(page, [first, second], {
      cards: [cardEntry(first, 1), cardEntry(second, 2)],
      recent: [closedNote(second, 2), closedNote(first, 1)],
      notices: [fileNotice(second)]
    });
    await onActivity(page);
    const [one, two] = blocks(page);
    assert.deepStrictEqual([titles(one, WAITING), titles(two, WAITING)], [['card 1'], ['card 2']]);
    assert.deepStrictEqual([one, two].map((node) => lines(node, CLOSED).length), [1, 1]);
    assert(textOf(listOf(one, CLOSED)).includes(closedNote(first, 1).id), textOf(one));
    assert.deepStrictEqual([one, two].map((node) => textOf(node).includes('about files')), [false, true]);
  });

  it('should tell two equal heads apart by the end of their start', async (page) => {
    const twins = (name, ...suffixes) => suffixes.map((suffix) => {
      const twin = session(name);
      twin.start = `${twin.name}.20261224T120000Z.${suffix}`;
      return twin;
    });
    const [first, second] = twins('claude-1', 'aaaaaaaa', 'bbbbbbbb');
    const [third, fourth] = twins('claude-2', 'cccccccc', 'dddddddd');
    const [later] = twins('claude-1', 'eeeeeeee');
    later.started = '2026-12-24T13:00:00Z';
    only(page, [first, second, later, third, fourth], { cards: [first, second, later].map(cardEntry) });
    await onActivity(page);
    const shown = tab(page).querySelectorAll('.head, .quiet').map((node) => textOf(node).split(' · ')[2]);
    // The session that started an hour later needs no suffix.
    assert.deepStrictEqual([shown[0], shown[1], shown[3], shown[4]], ['aaaaaaaa', 'bbbbbbbb', 'cccccccc', 'dddddddd']);
    assert.strictEqual(shown[2], '● connected');
  });

  it('should leave out an empty start time', async (page) => {
    const owner = session('claude-1', { started: '' });
    only(page, [owner], { cards: [cardEntry(owner, 1)] });
    await onActivity(page);
    assert.strictEqual(textOf(claude(page).querySelector('.head')),
      'Claude · claude-1 · ● connected · open cards read: 1');
  });

  it('should show no wait for a card that is dated after the state', async (page) => {
    const owner = session('claude-1');
    const created = '2026-12-24T14:00:00Z';
    only(page, [owner], { cards: [cardEntry(owner, 1, { kind: 'host-run', created }), cardEntry(owner, 2)] });
    await onActivity(page);
    const ahead = textOf(line(page, 'card 1'));
    assertTime(ahead, 'asked at ', created);
    assert(!ahead.includes('waits'), ahead);
    assert(textOf(line(page, 'card 2')).includes('waits 1 min'), textOf(line(page, 'card 2')));
  });

  it('should say how many cards are missing', async (page) => {
    const whole = session('claude-1');
    const cut = session('claude-2');
    const lost = session('claude-3', { connected: false });
    only(page, [whole, cut, lost], { cards: [cardEntry(whole, 1), cardEntry(cut, 2), cardEntry(lost, 3)] });
    cut.open_cards = 5;
    lost.open_cards = 2;
    await onActivity(page);
    const missing = blocks(page).map((node) => /Cards left out of this answer[^.]+\./.exec(textOf(node))?.[0]);
    assert.deepStrictEqual(missing,
      [undefined, 'Cards left out of this answer of the panel: 4.', 'Cards left out of this answer of the panel: 1.']);
  });

  it('should keep a session whose cards were all cut out of "activity unknown"', async (page) => {
    only(page, [session('claude-1', { open_cards: 3 })]);
    await onActivity(page);
    assert.deepStrictEqual(groupTitles(page), [WITH_CARDS]);
    assert(textOf(claude(page)).includes('left out of this answer of the panel: 3.'), textOf(claude(page)));
  });

  // Sessions are cut last, so their mark also says that the answer had no room for cards.
  for (const [problem, isStateCut] of [['too-many', false], ['cut', true]]) {
    it(`should say that sessions are ${problem}, and not that none is connected`, async (page) => {
      only(page, [], { notices: [stateNotice('session', 'sessions', problem)] });
      await onActivity(page);
      const text = textOf(tab(page));
      assert(text.includes(SESSIONS_CUT), text);
      assert(!text.includes(NO_SESSIONS) && !text.includes(SESSIONS_UNREAD), text);
      assert.strictEqual(text.includes(STATE_CUT), isStateCut, text);
    });
  }

  const refused = { ...fileNotice(session('claude-9'), 'session'), problem: 'too-large' };
  for (const [what, notice] of [['a session file was refused', refused],
    ['notices are left out', stateNotice('session', 'notices', 'too-many')],
    ['the answer was cut', stateNotice('workspace', '.', 'cut')]]) {
    it(`should say that not every session was read when ${what}`, async (page) => {
      only(page, [], { notices: [notice] });
      await onActivity(page);
      const text = textOf(tab(page));
      assert(text.includes(SESSIONS_UNREAD) && !text.includes(NO_SESSIONS), text);
    });
  }

  it('should say that none is connected beside notices about other files', async (page) => {
    const others = [stateNotice('workspace', '.agents/addons/x.conf', 'invalid'), fileNotice(session('a-1'))];
    only(page, [], { notices: others });
    await onActivity(page);
    const text = textOf(tab(page));
    assert(text.includes(NO_SESSIONS) && !text.includes(SESSIONS_UNREAD), text);
  });

  it('should say nothing of unread sessions when sessions are listed', async (page) => {
    only(page, [session('claude-1')], { notices: [refused] });
    await onActivity(page);
    assert(!textOf(tab(page)).includes(SESSIONS_UNREAD), textOf(tab(page)));
  });

  for (const [source, file] of [['session', 'cards'], ['workspace', '.']]) {
    it(`should say that the state was cut when only the marker of "${file}" is left`, async (page) => {
      only(page, [session('claude-1')], { notices: [stateNotice(source, file, 'cut')] });
      await onActivity(page);
      assert(textOf(tab(page)).includes(STATE_CUT), textOf(tab(page)));
    });
  }

  it('should not say that the state was cut for a unit over its own limit', async (page) => {
    only(page, [session('claude-1')], {
      notices: [stateNotice('workspace', 'docs', 'cut'), stateNotice('workspace', '.agents/addons', 'cut'),
        stateNotice('workspace', '.', 'unreadable')]
    });
    await onActivity(page);
    assert(!textOf(tab(page)).includes(STATE_CUT), textOf(tab(page)));
  });

  it('should count the notices of a session and open them', async (page) => {
    await onActivity(page);
    assert(textOf(codex(page)).includes('Notices shown about files of this session: 2.'), textOf(codex(page)));
    assert(!textOf(claude(page)).includes('about files'), textOf(claude(page)));
    await page.click(page.button(codex(page), 'Show in Add-ons'));
    assert(page.tab('addons').isShown());
    assert.strictEqual(page.document.activeElement.textContent, 'Notices');
  });

  it('should count the notices of a quiet session and of a lost one', async (page) => {
    const quiet = session('claude-1');
    const lost = session('claude-2', { connected: false });
    only(page, [quiet, lost], { cards: [cardEntry(lost, 1)], notices: [fileNotice(quiet), fileNotice(lost)] });
    await onActivity(page);
    for (const node of [tab(page).querySelector('.quiet'), blocks(page)[0]]) {
      assert(textOf(node).includes('Notices shown about files of this session: 1.'), textOf(node));
    }
  });

  it('should show three closed cards, newest first, and no title without one', async (page) => {
    const owner = session('claude-1');
    const other = session('claude-2');
    const bare = session('claude-3');
    only(page, [owner, other, bare], {
      cards: [cardEntry(owner, 1), cardEntry(other, 2), cardEntry(bare, 3)],
      recent: [closedNote(owner, 9, 'withdrawn'), closedNote(other, 8), closedNote(owner, 7, 'answered-in-chat'),
        closedNote(owner, 6), closedNote(owner, 5)]
    });
    await onActivity(page);
    const shown = lines(claude(page), CLOSED).map(textOf);
    assert.strictEqual(shown.length, 3, shown.join('\n'));
    // The state holds only the latest closing notes, so a count of the others would be false.
    assert(!/and \d+ more/.test(textOf(claude(page))), textOf(claude(page)));
    for (const [index, [number, reason]] of [[9, 'withdrawn'], [7, 'answered in the chat'],
      [6, 'taken by the session']].entries()) {
      const note = closedNote(owner, number);
      assert(shown[index].includes(`${reason} · ${note.id}`), shown[index]);
      assertTime(shown[index], '', note.closed);
    }
    assert(!listOf(block(page, 'Claude · claude-3'), CLOSED), 'a title without a closed card');
  });

  it('should show five lines of a list and count the rest, and exactly five without a rest', async (page) => {
    const owner = session('claude-1');
    const lost = session('claude-2', { connected: false });
    const cards = (first, count, who) => Array.from({ length: count }, (_, index) => cardEntry(who, first + index));
    only(page, [owner, lost], { cards: [...cards(1, 7, owner), ...cards(11, 6, lost)] });
    await onActivity(page);
    assert.strictEqual(lines(claude(page), WAITING).length, 5);
    assert(textOf(claude(page)).includes('and 2 more'), textOf(claude(page)));
    const lostBlock = block(page, 'Claude · claude-2');
    assert.strictEqual(lostBlock.querySelectorAll('li').length, 5);
    assert(textOf(lostBlock).includes('and 1 more'), textOf(lostBlock));
    only(page, [owner], { cards: cards(1, 5, owner) });
    await page.poll();
    assert.strictEqual(lines(claude(page), WAITING).length, 5);
    assert(!textOf(claude(page)).includes('more'), textOf(claude(page)));
  });

  it('should show zero sessions without a group', async (page) => {
    only(page, []);
    await onActivity(page);
    const shown = tab(page).querySelectorAll('p').filter((node) => node.isShown()).map(textOf);
    assert.strictEqual(shown.length, 3, shown.join('\n'));
    assert(shown[0].startsWith('This tab shows what the sessions sent and what you answered.'), shown[0]);
    assert.strictEqual(shown[2], NO_SESSIONS);
    assert.deepStrictEqual(groupTitles(page), []);
  });

  it('should show fifty quiet sessions in one line each', async (page) => {
    only(page, Array.from({ length: 50 }, (_, index) => session(`claude-${index + 1}`)));
    await onActivity(page);
    const quiet = tab(page).querySelectorAll('.quiet');
    assert.strictEqual(quiet.length, 50);
    assert.deepStrictEqual(quiet.map((node) => node.childNodes.length), Array(50).fill(1));
    assert.strictEqual(blocks(page).length, 0);
  });

  it('should give the last closed card of a quiet session in its line', async (page) => {
    const owner = session('claude-2', { role: 'write the docs' });
    only(page, [owner], { recent: [closedNote(owner, 9, 'withdrawn'), closedNote(owner, 8)] });
    await onActivity(page);
    const text = textOf(tab(page).querySelector('.quiet'));
    assert(text.startsWith('Claude · claude-2 · write the docs · since '), text);
    assertTime(text, 'since ', owner.started);
    assert(text.includes(`${CLOSED}: `) && text.includes(`withdrawn · ${closedNote(owner, 9).id}`), text);
    assert(!text.includes(closedNote(owner, 8).id), text);
  });

  it('should show the agent, name, role, start and connection of a session in its head', async (page) => {
    await onActivity(page);
    const head = textOf(codex(page).querySelector('.head'));
    assert(head.startsWith('Codex · codex-1 · review checkout · ● connected · since '), head);
    assertTime(head, 'since ', '2026-12-24T12:10:05Z');
    assert(head.endsWith(' · open cards read: 3'), head);
  });

  it('should show the ticket, the urgency and the waiting time of a card', async (page) => {
    await onActivity(page);
    const first = line(page, 'How to keep the old click prices');
    assert(textOf(first).includes('T-12 · ■ blocking · waits 24 min'), textOf(first));
    assert(first.querySelector('.mark-blocking'), 'the blocking mark has no colour');
    assert(textOf(line(page, 'Seed the test database')).includes('□ can wait · waits 3 min'));
  });

  it('should say when the state was read', async (page) => {
    await onActivity(page);
    assertTime(textOf(tab(page)), 'As of ', page.state.now);
    page.state.now = '2026-12-24T13:45:00Z';
    await page.poll();
    assertTime(textOf(tab(page)), 'As of ', page.state.now);
  });

  it('should keep the groups in their order and the sessions in the order of the state', async (page) => {
    const lost = session('claude-1', { connected: false });
    const quiet = session('claude-2');
    const second = session('claude-4');
    const first = session('claude-3');
    only(page, [lost, quiet, second, first], {
      cards: [cardEntry(first, 1, { blocking: true, waiting: 900 }), cardEntry(second, 2), cardEntry(lost, 3)]
    });
    await onActivity(page);
    assert.deepStrictEqual(groupTitles(page), [WITH_CARDS, UNKNOWN, LOST]);
    const heads = blocks(page).map((node) => textOf(node.querySelector('.head')).split(' · ')[1]);
    assert.deepStrictEqual(heads, ['claude-4', 'claude-3', 'claude-1']);
  });

  it('should mute what asks for nothing and warn of what is missing', async (page) => {
    const lost = session('claude-3', { connected: false });
    page.state.sessions.push(session('claude-2', { open_cards: 0 }), lost);
    page.state.cards.push(cardEntry(lost, 1));
    for (const entry of page.state.cards) delete entry.run;
    page.state.sessions[0].open_cards = 9;
    page.state.notices.push(stateNotice('session', 'sessions', 'cut'), stateNotice('workspace', '.', 'cut'));
    await onActivity(page);
    const withText = (start) => {
      const found = tab(page).querySelectorAll('p').find((node) => node.textContent.startsWith(start));
      assert(found, `no line "${start}": ${textOf(tab(page))}`);
      return found.className;
    };
    assert.deepStrictEqual(['This tab', 'As of', 'Connected, and', 'Asked only', 'Notices shown'].map(withText),
      Array(5).fill('note'));
    assert.deepStrictEqual(['The panel reached', 'The answer of the panel', 'Cards left out'].map(withText),
      Array(3).fill('warn'));
    assert.strictEqual(line(page, 'Remove the temporary collection in the test database').className, 'note');
    assert.strictEqual(line(page, 'Run the integration tests').className, '');
    assert(listOf(claude(page), CLOSED).querySelector('ul.note'), 'the closed cards are not muted');
    assert(block(page, 'Claude · claude-3').matches('.note'), 'the lost session is not muted');
    // In plain ink: green would say that all is well.
    const connected = claude(page).querySelectorAll('span').find((node) => node.textContent === '● connected');
    for (let node = connected; node !== tab(page); node = node.parentElement) {
      assert(!node.matches('.ok, .note'), node.className);
    }
  });

  it('should show two paths that differ only at the end in full', async (page) => {
    const owner = session('claude-1');
    const paths = ['a', 'b'].map((end) => `docs/T-12/${'long-'.repeat(57)}${end}.sh`);
    only(page, [owner], { cards: paths.map((script, index) => cardEntry(owner, index, { kind: 'host-run', script })) });
    await onActivity(page);
    assert.deepStrictEqual(tab(page).querySelectorAll('code').map(textOf), paths);
  });

  it('should show markup of a session and its card on the Activity tab as text', async (page) => {
    const names = { name: `name ${MARKUP}`, agent: `agent ${MARKUP}`, role: `role ${MARKUP}` };
    const owner = session('claude-1', names);
    const texts = { title: `title ${MARKUP}`, ticket: `ticket ${MARKUP}`, script: `script ${MARKUP}` };
    only(page, [owner], { cards: [cardEntry(owner, 1, { kind: 'host-run', ...texts })] });
    await onActivity(page);
    for (const value of [...Object.values(names), ...Object.values(texts)]) {
      assert(textOf(tab(page)).includes(value), `not as text: ${value}`);
    }
    assert.deepStrictEqual(['img', 'b'].map((name) => page.document.querySelectorAll(name).length), [0, 0]);
  });

  it('should change the texts of the open Activity tab with the language at once', async (page) => {
    page.state.sessions.push(session('claude-2'));
    await onActivity(page);
    const { reads } = page;
    await page.chooseLanguage('ru');
    assert(textOf(tab(page)).includes('Активность неизвестна'), textOf(tab(page)));
    assert(!textOf(tab(page)).includes(UNKNOWN), textOf(tab(page)));
    assert.strictEqual(textOf(page.byId('tab-activity')).trim(), 'Активность');
    assert.strictEqual(page.reads, reads);
  });

  it('should say in Russian that a host run of an older panel was only asked for', async (page) => {
    for (const entry of page.state.cards) delete entry.run;
    await onActivity(page);
    await page.chooseLanguage('ru');
    const list = listOf(codex(page), 'Просят запустить на хосте');
    assert(list, textOf(codex(page)));
    assert.strictEqual(textOf(list.querySelector('p')),
      'Это только просьба. Запущен ли скрипт и завершился ли он, пульт не знает.');
  });

  it('should say in Russian that a sent card is still open and that sessions may be missing', async (page) => {
    page.state.notices.push(stateNotice('session', 'sessions', 'too-many'));
    await onActivity(page);
    await page.chooseLanguage('ru');
    assert(listOf(claude(page), 'Ответ отправлен, карточка ещё открыта'), textOf(claude(page)));
    assert(textOf(tab(page)).includes('Пульт достиг предела числа сессий. Часть сессий может отсутствовать.'));
  });

  it('should open Questions from a block', async (page) => {
    await onActivity(page);
    await page.click(page.button(codex(page), 'Open Questions'));
    assert(page.tab('inbox').isShown());
    assert(page.document.activeElement === page.byId('tab-inbox'), 'the focus is not on the tab');
  });

  for (const label of ['Open Questions', 'Show in Add-ons']) {
    it(`should keep the focus on "${label}" after a new state`, async (page) => {
      page.state.notices.push(fileNotice(page.state.sessions[0]));
      await onActivity(page);
      const before = page.button(codex(page), label);
      before.focus();
      page.state.cards[0].card.title = 'A new title';
      await page.poll();
      const after = page.button(codex(page), label);
      assert(after !== before, 'the tab was not built again');
      assert(page.document.activeElement === after, `the focus is on "${page.document.activeElement.textContent}"`);
    });
  }

  it('should build nothing again for a new state with the same texts', async (page) => {
    await onActivity(page);
    const before = claude(page);
    page.state.now = '2026-12-24T12:30:01Z';
    page.state.cards[0].waiting_seconds += 1;
    await page.poll();
    assert(claude(page) === before, 'the block was built again');
  });

  it('should take a closed card off after the next state', async (page) => {
    await onActivity(page);
    const [closed] = page.state.cards.splice(0, 1);
    page.state.sessions[0].open_cards -= 1;
    const note = { ...page.state.recent[0], id: closed.id, closed: '2026-12-24T12:29:00Z' };
    page.state.recent.unshift(note);
    await page.poll();
    assert(!textOf(tab(page)).includes(closed.card.title), textOf(tab(page)));
    assert(textOf(listOf(claude(page), CLOSED)).includes(closed.id), textOf(claude(page)));
  });

  for (const [what, entry] of [['with', { data: null, read_at: null, problem: null }], ['without', undefined]]) {
    it(`should draw the Activity tab ${what} an entry for it in the units`, async (page) => {
      if (entry) page.state.units.activity = entry;
      await onActivity(page);
      assert(titles(claude(page), WAITING).length > 0);
      assert(!textOf(tab(page)).includes(FAILED), textOf(tab(page)));
    });
  }

  it('should give the Activity tab no count', async (page) => {
    await onActivity(page);
    assert.strictEqual(page.byId('tab-activity').textContent.trim(), 'Activity');
    assert(!page.byId('tab-activity').querySelector('.badge'), 'the tab has a badge');
  });

  it('should show the loading line on the Activity tab before the first state', async (page) => {
    const answer = page.answer.bind(page);
    page.answer = async (...request) => ({ ...await answer(...request), ok: false, status: 500 });
    await onActivity(page);
    assert(page.byId('loading').isShown());
    assert.strictEqual(tab(page).isShown(), false);
  });

  it('should leave Questions working when the Activity tab throws', async (page) => {
    // Only this tab reads `now`, and no time can be made of this value.
    page.state.now = { toString: null, valueOf: null };
    await onActivity(page);
    assert(textOf(tab(page)).includes(FAILED), textOf(tab(page)));
    assert.strictEqual(page.consoleErrors.length, 1, page.consoleErrors.join('\n'));
    page.consoleErrors.length = 0;
    await page.openTab('inbox');
    page.state.cards[0].card.title = 'A new title';
    await page.poll();
    assert(textOf(page.byId('card-details')).includes('A new title'));
    await page.click(page.byId('card-details').querySelector('[data-number="2"]'));
    await page.click(page.byId('card-details').querySelector('.send'));
    assert.strictEqual(page.writes.length, 1);
  });

  /* What was recorded of a run */

  const RUNS = [
    ['has no record', null,
      ['No start is recorded. A run with another command is not seen here.', ''],
      'Начало запуска не записано. Запуск другой командой здесь не виден.'],
    ['has started', record('started'),
      [`start recorded at <${STARTED}>, no end yet`, ''],
      `начало записано в <${STARTED}>, конца ещё нет`],
    ['has no recorded end', record('no-end'),
      [`start recorded at <${STARTED}>, the end was not recorded. The panel cannot tell whether the command still runs.`,
        'warn'],
      `начало записано в <${STARTED}>, конец не записан. Выполняется ли команда ещё, пульт не знает.`],
    ['has ended with 0', record('ended'),
      [`start recorded at <${STARTED}>, end recorded at <${ENDED}> with exit code 0`, ''],
      `начало записано в <${STARTED}>, конец записан в <${ENDED}> с кодом выхода 0`],
    ['has ended with 3', record('ended', { exit: 3 }),
      [`start recorded at <${STARTED}>, end recorded at <${ENDED}> with exit code 3`, 'warn'],
      `начало записано в <${STARTED}>, конец записан в <${ENDED}> с кодом выхода 3`],
    ['has a record that cannot be read', record('unusable'),
      ['The record of the run cannot be read.', 'warn'],
      'Запись о запуске не читается.'],
    ['has a record that the panel did not look for', record('not-read'),
      ['The panel did not look for a record of this run: there are too many cards for one read.', ''],
      'Пульт не искал запись об этом запуске: карточек слишком много для одного чтения.']
  ];
  for (const [what, run, [english, tone], russian] of RUNS) {
    it(`should say of a host run that it ${what}, in both languages`, async (page) => {
      const owner = session('claude-1');
      only(page, [owner], { cards: [hostRunEntry(owner, 1, run)] });
      await onActivity(page);
      const parts = runParts(line(page, 'card 1'));
      assert.strictEqual(parts.length, 1, textOf(line(page, 'card 1')));
      assertLine(textOf(parts[0]), english);
      assert.strictEqual(parts[0].className, tone);
      assert.strictEqual(hostRunNote(page, HOST_RUNS), HOST_RUN_WHAT);
      await page.chooseLanguage('ru');
      assertLine(runTexts(page, 'card 1').join('|'), russian, 'ru');
      assert.strictEqual(hostRunNote(page, 'Просят запустить на хосте'), HOST_RUN_WHAT_RU);
    });
  }

  const NO_RECORDS = [
    ['no template is set', false, { host_command: null, host_command_recorded: false },
      'No start is recorded. The card shows no command: no command template is set.',
      'Начало запуска не записано. Команды на карточке нет: шаблон команды не задан.'],
    ['its command has no recorder', true, { host_command_recorded: false },
      'No start is recorded. The command of this card has no recorder.',
      'Начало запуска не записано. В команде этой карточки нет программы записи.']
  ];
  for (const [what, isConfigured, changes, english, russian] of NO_RECORDS) {
    it(`should say why no start is recorded when ${what}`, async (page) => {
      const owner = session('claude-1');
      only(page, [owner], { cards: [{ ...hostRunEntry(owner, 1), ...changes }] });
      page.state.host_run_configured = isConfigured;
      await onActivity(page);
      assert.deepStrictEqual(runTexts(page, 'card 1'), [english]);
      assert.strictEqual(runParts(line(page, 'card 1'))[0].className, '');
      await page.chooseLanguage('ru');
      assert.deepStrictEqual(runTexts(page, 'card 1'), [russian]);
    });
  }

  it('should show a record also after the template was taken away', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], { cards: [{ ...hostRunEntry(owner, 1, record('started')), host_command: null }] });
    page.state.host_run_configured = false;
    await onActivity(page);
    assertLine(runTexts(page, 'card 1').join('|'), `start recorded at <${STARTED}>, no end yet`);
  });

  it('should give the number of a run from the second one on', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], {
      cards: [hostRunEntry(owner, 1, record('started', { run: 1 })), hostRunEntry(owner, 2, record('started', { run: 2 }))]
    });
    await onActivity(page);
    const start = `start recorded at <${STARTED}>, no end yet`;
    assertLine(runTexts(page, 'card 1').join('|'), start);
    assertLine(runTexts(page, 'card 2').join('|'), `run 2 · ${start}`);
    await page.chooseLanguage('ru');
    assertLine(runTexts(page, 'card 2').join('|'), `запуск 2 · начало записано в <${STARTED}>, конца ещё нет`, 'ru');
  });

  it('should say that the command of a run was copied from another version of the card', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], {
      cards: [hostRunEntry(owner, 1, record('ended', { same_card: false })), hostRunEntry(owner, 2, record('ended'))]
    });
    await onActivity(page);
    assert.strictEqual(runTexts(page, 'card 1')[1],
      'The command of this run was copied from another version of the card.');
    assert.strictEqual(runTexts(page, 'card 2').length, 1, runTexts(page, 'card 2').join('|'));
    await page.chooseLanguage('ru');
    assert.strictEqual(runTexts(page, 'card 1')[1], 'Команда этого запуска была скопирована с другой версии карточки.');
  });

  it('should show the run line on a sent and on a changed host-run card', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], {
      cards: [hostRunEntry(owner, 1, record('started'), { state: 'sent' }),
        hostRunEntry(owner, 2, record('started'), { state: 'changed' })]
    });
    await onActivity(page);
    for (const title of ['card 1', 'card 2']) assert.strictEqual(runTexts(page, title).length, 1, title);
  });

  it('should give a card of another kind no run line', async (page) => {
    const owner = session('claude-1');
    const lost = session('claude-2', { connected: false });
    only(page, [owner, lost], {
      cards: [{ ...cardEntry(owner, 1), run: record('started') }, { ...cardEntry(lost, 2), run: null }]
    });
    await onActivity(page);
    assert.strictEqual(tab(page).querySelectorAll('.run').length, 0, textOf(tab(page)));
  });

  it('should give a host run of an older panel no run line, in a list or under a lost session', async (page) => {
    const owner = session('claude-1');
    const lost = session('claude-2', { connected: false });
    only(page, [owner, lost], {
      cards: [cardEntry(owner, 1, { kind: 'host-run' }), cardEntry(lost, 2, { kind: 'host-run' })]
    });
    await onActivity(page);
    assert.strictEqual(tab(page).querySelectorAll('.run').length, 0, textOf(tab(page)));
    assert.strictEqual(hostRunNote(page, HOST_RUNS), HOST_RUN_OLD);
  });

  it('should show under a lost session the title and the run of a host-run card', async (page) => {
    const lost = session('claude-1', { connected: false });
    only(page, [lost], { cards: [hostRunEntry(lost, 1, record('ended', { exit: 3 })), cardEntry(lost, 2)] });
    await onActivity(page);
    const ran = line(page, 'card 1');
    assertLine(runTexts(page, 'card 1').join('|'),
      `start recorded at <${STARTED}>, end recorded at <${ENDED}> with exit code 3`);
    assert.strictEqual(runParts(ran)[0].className, 'warn');
    assert.strictEqual(textOf(ran), `card 1${runTexts(page, 'card 1')[0]}`);
    assert.strictEqual(textOf(line(page, 'card 2')), 'card 2');
    assert.strictEqual(block(page, 'Claude · claude-1').querySelectorAll('h3, p').length, 0, textOf(tab(page)));
  });

  it('should keep the warning of a run plain on a put-off card', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], { cards: [hostRunEntry(owner, 1, record('ended', { exit: 3 }), { later: true })] });
    await onActivity(page);
    assert.strictEqual(runParts(line(page, 'card 1'))[0].className, '');
  });

  it('should say nothing of success at exit code 0', async (page) => {
    const owner = session('claude-1');
    const other = session('claude-2');
    only(page, [owner, other], {
      cards: [hostRunEntry(owner, 1, record('ended'))],
      recent: [ranNote(owner, 9, record('ended')), ranNote(other, 8, record('ended'))]
    });
    await onActivity(page);
    for (const language of ['en', 'ru']) {
      await page.chooseLanguage(language);
      const shown = textOf(tab(page));
      assert(!/succe|\bok\b|passed|\bfine\b|✓|успе|удачн|готово/i.test(shown), shown);
      // The frame of the tab has lines of its own for a problem, which are hidden.
      assert.strictEqual(tab(page).querySelectorAll('.ok, .warn, .bad').filter((node) => node.isShown()).length, 0,
        shown);
      const runs = tab(page).querySelectorAll('.run');
      assert.strictEqual(runs.length, 3, shown);
      for (const part of runs.flatMap((node) => node.elements)) assert.strictEqual(part.className, '', textOf(part));
    }
  });

  it('should show the end of a run with the next state', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], { cards: [hostRunEntry(owner, 1, record('started'))] });
    await onActivity(page);
    page.state.cards[0].run = record('ended', { exit: 3 });
    await page.poll();
    assert(runTexts(page, 'card 1')[0].includes('with exit code 3'), runTexts(page, 'card 1')[0]);
  });

  it('should show under a closed card the last recorded run of its id, with title and script', async (page) => {
    const owner = session('claude-1');
    const note = ranNote(owner, 9, record('ended', { run: 2, exit: 3 }));
    only(page, [owner], { cards: [cardEntry(owner, 1)], recent: [note] });
    await onActivity(page);
    const closed = closedLine(page, note.id);
    const [texts, status] = runParts(closed);
    assert.strictEqual(textOf(texts), `Check the totals · ${SCRIPT}`);
    assert.strictEqual(texts.querySelector('code').textContent, SCRIPT);
    assertLine(textOf(status), 'last recorded run of this card id · run 2 · ' +
      `start recorded at <${STARTED}>, end recorded at <${ENDED}> with exit code 3`);
    assert.deepStrictEqual([status.className, runParts(closed).length], ['warn', 2]);
    await page.chooseLanguage('ru');
    assertLine(textOf(runParts(closedLine(page, note.id))[1]), 'последний записанный запуск с этим id карточки · ' +
      `запуск 2 · начало записано в <${STARTED}>, конец записан в <${ENDED}> с кодом выхода 3`, 'ru');
  });

  it('should show the run of a closed card without a title', async (page) => {
    const owner = session('claude-1');
    const note = ranNote(owner, 9, record('no-end'), {});
    only(page, [owner], { cards: [cardEntry(owner, 1)], recent: [note] });
    await onActivity(page);
    const parts = runParts(closedLine(page, note.id));
    assert.strictEqual(parts.length, 1, parts.map(textOf).join('|'));
    assert(textOf(parts[0]).startsWith('last recorded run of this card id · start recorded at '), textOf(parts[0]));
    assert.strictEqual(parts[0].className, 'warn');
  });

  for (const [state, text] of [['unusable', 'The record of the run cannot be read.'],
    ['not-read', 'The panel did not look for a record of this run: there are too many cards for one read.']]) {
    it(`should say of a closed card that its record is ${state}`, async (page) => {
      const owner = session('claude-1');
      const note = { ...closedNote(owner, 9), run: record(state) };
      only(page, [owner], { cards: [cardEntry(owner, 1)], recent: [note] });
      await onActivity(page);
      assert.deepStrictEqual(runParts(closedLine(page, note.id)).map(textOf),
        [`last recorded run of this card id · ${text}`]);
    });
  }

  it('should leave the line of a closed card without a record as it was', async (page) => {
    const owner = session('claude-1');
    const quiet = session('claude-2');
    only(page, [owner, quiet], { cards: [cardEntry(owner, 1)], recent: [closedNote(owner, 9), closedNote(quiet, 8)] });
    await onActivity(page);
    assert.strictEqual(tab(page).querySelectorAll('.run').length, 0, textOf(tab(page)));
    assert.strictEqual(closedLine(page, closedNote(owner, 9).id).elements.length, 1);
  });

  it('should show the run of the last closed card of a quiet session', async (page) => {
    const owner = session('claude-1');
    only(page, [owner], { recent: [ranNote(owner, 9, record('ended'))] });
    await onActivity(page);
    const quiet = tab(page).querySelector('.quiet');
    assert.deepStrictEqual(runParts(quiet).map(textOf).map((text) => text.split(' · ')[0]),
      ['Check the totals', 'last recorded run of this card id']);
  });

  it('should show markup in the title and the script of a record as text', async (page) => {
    const owner = session('claude-1');
    const texts = { title: `title ${MARKUP}`, script: `script ${MARKUP}` };
    only(page, [owner], { cards: [cardEntry(owner, 1)], recent: [ranNote(owner, 9, record('ended'), texts)] });
    await onActivity(page);
    for (const value of Object.values(texts)) assert(textOf(tab(page)).includes(value), `not as text: ${value}`);
    assert.deepStrictEqual(['img', 'b'].map((name) => page.document.querySelectorAll(name).length), [0, 0]);
  });

  // The words of the tab that the Help quotes.
  const QUOTED = {
    en: ['No start is recorded', 'no end yet', 'the end was not recorded', 'end recorded at', 'with exit code',
      'The command of this run was copied from another version of the card', 'The record of the run cannot be read',
      'The panel did not look for a record of this run', 'the card shows no command', 'no command template is set',
      'the command of the card has no recorder', 'last recorded run', 'run 2'],
    ru: ['Начало запуска не записано', 'конца ещё нет', 'конец не записан', 'конец записан в', 'с кодом выхода',
      'Команда этого запуска была скопирована с другой версии карточки', 'Запись о запуске не читается',
      'Пульт не искал запись об этом запуске', 'на карточке нет команды', 'шаблон команды не задан',
      'в команде карточки нет программы записи', 'последний записанный запуск', 'запуск 2']
  };
  for (const [language, phrases] of Object.entries(QUOTED)) {
    it(`should explain the lines of a run in the Help, in "${language}"`, async (page) => {
      await page.start();
      await page.chooseLanguage(language);
      await page.openTab('help');
      const help = textOf(page.tab('help'));
      for (const phrase of phrases) assert(help.includes(phrase), `the Help does not say "${phrase}"`);
      // What a record does not prove, and what the codes are.
      for (const claim of language === 'en'
        ? ['A record does not prove what the script did', 'is not seen', 'Exit code 125', 'not a guarantee',
          '126 or 127', '128 plus the number of the signal', 'Ctrl-C before the command began',
          'still shows the last run that was recorded']
        : ['Запись не доказывает, что сделал скрипт', 'не виден', 'Код выхода 125', 'ничего не гарантирует',
          '126 или 127', '128 плюс номер сигнала', 'Ctrl-C до начала команды',
          'по-прежнему показывает последний записанный запуск']) {
        assert(help.includes(claim), `the Help does not say "${claim}"`);
      }
      assert(!help.includes('devenv-host-run'), 'the name can also stand in the path of a script');
    });
  }
};
