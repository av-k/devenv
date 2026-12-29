/* global PANEL_STRINGS, devenvPanel */
/* global FORCED_THEMES, SYSTEM_THEME, storedTheme, chooseTheme, readStored, writeStored */
'use strict';

const {
  agentName, button, clockTime, copyRow, duration, el, fill, goTo, lookUp, nodeByFocusKey, renderWhenChanged, setText,
  shortName, showStatus, switchButton
} = devenvPanel.ui;

const POLL_INTERVAL_MS = 2000;
const REQUEST_TIMEOUT_MS = 10000;
// A limit of cards.py.
const MAX_ANSWER_TEXT_CHARS = 2000;
const TEXT_PREVIEW_CHARS = 30;
const NARROW_SCREEN = '(max-width: 760px)';
const TOKEN_HEADER = 'X-Devenv-Panel-Token';
const TOKEN_STORAGE_KEY = 'devenv-panel-token';
const FALLBACK_LANGUAGE = 'en';
const LANGUAGE_STORAGE_KEY = 'devenv-panel-lang';
const NOTIFY_STORAGE_KEY = 'devenv-panel-notify';
const NOTIFY_ON = 'on';
const ICON = '/static/icon.svg';
const WAITING_ICON = '/static/icon-waiting.svg';
const INBOX = 'inbox';
const ANSWERABLE_KINDS = ['choice', 'confirm', 'text', 'note'];
const LIST_GROUPS = ['waiting', 'sent', 'later', 'lost'];
const GROUP_TITLES = { waiting: 'groupWaiting', sent: 'groupSent', later: 'groupLater', lost: 'groupLost' };
// Control characters and direction marks: the panel refuses an answer text that holds one.
const FORBIDDEN_TEXT_CHARS = /[\u0000-\u001f\u007f-\u009f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069]/g;

const view = {
  token: null,
  data: null, // the last object of /api/state
  generation: 0, // grows with every write, so that an older read is dropped
  // {key, place, card, hadFocus} of the pressed button while its write runs. `place` is the node that holds the
  // button, and `card` is null when the write belongs to no card.
  sending: null,
  isOffline: false,
  tab: INBOX,
  theme: storedTheme(),
  language: firstLanguage(),
  selected: null, // cardKey of the card in the details pane
  drafts: new Map(), // cardVersion -> {choice, text}
  droppedDrafts: new Set(), // cardKey of the cards whose dropped draft the owner has not been told about
  status: null, // {card, key} with the key of a text, or {card, code} with an error code
  isNotifyOn: readStored(NOTIFY_STORAGE_KEY) === NOTIFY_ON,
  isNotifyRefused: false
};

devenvPanel.texts = { t, language: () => view.language };

/* Texts */

// The owner's choice on this page, then the language that the server wrote into the page.
function firstLanguage() {
  const wanted = [readStored(LANGUAGE_STORAGE_KEY), document.documentElement.lang];
  return wanted.find((language) => Object.hasOwn(PANEL_STRINGS, language)) || FALLBACK_LANGUAGE;
}

function t(key, values = {}) {
  return fill(PANEL_STRINGS[view.language][key], values);
}

// One of the tables of the language.
function table(name) {
  return PANEL_STRINGS[view.language][name];
}

// The name on the card comes first: the launcher knows only what it started, and that can be a shell.
function askerName(entry) {
  return entry.card.agent || agentName(entry.agent);
}

function byId(id) {
  return document.getElementById(id);
}

/* Cards */

function cardKey(entry) {
  return `${entry.start}\n${entry.id}`;
}

function cardVersion(entry) {
  return `${cardKey(entry)}\n${entry.sha256}`;
}

function cards() {
  return view.data ? view.data.cards : [];
}

function selectedCard() {
  return cards().find((entry) => cardKey(entry) === view.selected);
}

function groupOf(entry) {
  if (entry.state === 'not-connected') return 'lost';
  if (entry.state === 'sent') return 'sent';
  return entry.later ? 'later' : 'waiting';
}

function byUrgency(a, b) {
  return Number(b.card.blocking) - Number(a.card.blocking) ||
    b.waiting_seconds - a.waiting_seconds ||
    a.id.localeCompare(b.id);
}

function cardsOfGroup(group) {
  return cards().filter((entry) => groupOf(entry) === group).sort(byUrgency);
}

function listedCards() {
  return LIST_GROUPS.flatMap(cardsOfGroup);
}

function isAnswerable(entry) {
  return entry.state === 'open' && ANSWERABLE_KINDS.includes(entry.card.kind);
}

function canBePutOff(entry) {
  return (entry.state === 'open' || entry.state === 'changed') && entry.card.kind !== 'stop';
}

function draftOf(entry) {
  return view.drafts.get(cardVersion(entry)) || { choice: null, text: '' };
}

function changeDraft(entry, change) {
  view.drafts.set(cardVersion(entry), { ...draftOf(entry), ...change });
  showDraft(entry);
  renderCardList();
}

function hasContent(draft) {
  return Boolean(draft.choice || cleanText(draft.text));
}

function hasUnsentDraft(entry) {
  return isAnswerable(entry) && hasContent(draftOf(entry));
}

// A draft ends when its card is answered, is gone or has another text. The owner is told about the last one.
function dropStaleDrafts() {
  for (const [version, draft] of view.drafts) {
    const entry = cards().find((candidate) => version.startsWith(`${cardKey(candidate)}\n`));
    const isSameCard = Boolean(entry) && cardVersion(entry) === version;
    if (isSameCard && entry.state !== 'sent') continue;
    view.drafts.delete(version);
    if (entry && !isSameCard && hasContent(draft)) view.droppedDrafts.add(cardKey(entry));
  }
  const keys = new Set(cards().map(cardKey));
  for (const key of view.droppedDrafts) if (!keys.has(key)) view.droppedDrafts.delete(key);
  tellDroppedDraft();
}

// Once for each card, and only while the owner can see its details.
function tellDroppedDraft() {
  if (view.tab !== INBOX || document.visibilityState === 'hidden') return;
  if (!view.droppedDrafts.delete(view.selected)) return;
  view.status = { card: view.selected, code: 'draft-dropped' };
  renderStatus();
}

function cleanText(text) {
  return text.replace(FORBIDDEN_TEXT_CHARS, ' ').trim();
}

// The part of the POST body that says what the owner answers, or null when there is nothing to send.
function answerContent(entry) {
  if (!isAnswerable(entry)) return null;
  if (entry.card.kind === 'note') return { seen: true };
  const draft = draftOf(entry);
  const text = cleanText(draft.text);
  const content = {};
  if (draft.choice) content.choice = draft.choice;
  if (text) content.text = text;
  return Object.keys(content).length ? content : null;
}

/* Inbox: list */

function renderInbox() {
  if (view.selected === null && listedCards().length) view.selected = cardKey(listedCards()[0]);
  byId('switch-off').hidden = view.data.switches.inbox !== false;
  renderNextAction();
  renderSessionNotices();
  renderCardList();
  renderDetails();
  renderStatus();
  renderSessions();
  renderRecent();
}

function renderNextAction() {
  const first = cardsOfGroup('waiting')[0];
  const note = first ? `${urgencyWord(first)} · ${t('waits', { time: duration(first.waiting_seconds) })}` : '';
  renderWhenChanged(byId('next-action'), [first && cardKey(first), first && first.card.title, note], () => {
    if (!first) return [el('span', '', t('nothingNext'))];
    return [
      button('next-button', 'next', () => openCard(cardKey(first)), first.card.title),
      el('span', 'note', note)
    ];
  });
}

function renderSessionNotices() {
  const count = view.data.notices.filter((notice) => notice.source === 'session').length;
  const line = byId('session-notices');
  line.hidden = !count;
  renderWhenChanged(line, count, () => [
    t('sessionNotices', { n: count }), ' ',
    button('link', 'show-notices', () => openTab('addons', 'notices'), t('showNotices'))
  ]);
}

function urgencyWord(entry) {
  return t(entry.card.blocking ? 'blocking' : 'canWait');
}

function stateMarks(entry) {
  const marks = [];
  if (entry.state === 'changed') marks.push(t('markChanged'));
  if (entry.state === 'sent') marks.push(t('markSent'));
  if (entry.state === 'not-connected') marks.push(t('markLost'));
  if (entry.later) marks.push(t('markLater'));
  if (hasUnsentDraft(entry)) marks.push(t('markDraft'));
  return marks;
}

function timeWord(entry) {
  if (entry.state === 'sent') return t('sentAt', { time: clockTime(entry.answer.answered) });
  return t('waits', { time: duration(entry.waiting_seconds) });
}

function whoAsks(entry) {
  return `${askerName(entry)}, ${shortName(entry.session)}`;
}

function rowTexts(entry) {
  return {
    key: cardKey(entry),
    title: entry.card.title,
    origin: [entry.card.ticket, whoAsks(entry), timeWord(entry)].filter(Boolean).join(' · '),
    urgency: urgencyWord(entry),
    isBlocking: entry.card.blocking,
    marks: stateMarks(entry).join(' · '),
    isSelected: cardKey(entry) === view.selected
  };
}

function renderCardList() {
  const groups = LIST_GROUPS.map((group) => ({ group, rows: cardsOfGroup(group).map(rowTexts) }));
  renderWhenChanged(byId('card-list'), groups, () => {
    const filled = groups.filter(({ rows }) => rows.length);
    if (!filled.length) return [el('p', 'note', t('emptyList'), ' ', helpLink('help-list'))];
    return filled.flatMap(({ group, rows }) => [
      el('h2', 'section', t(GROUP_TITLES[group])),
      ...rows.map(cardRow)
    ]);
  });
}

function cardRow(texts) {
  const row = button('row', `row:${texts.key}`, () => openCard(texts.key),
    el('strong', '', texts.title),
    el('span', 'note', texts.origin),
    el('span', 'row-marks',
      urgencyMark(texts.isBlocking, texts.urgency),
      texts.marks ? el('span', 'note', ` · ${texts.marks}`) : null));
  row.setAttribute('aria-current', String(texts.isSelected));
  return row;
}

function selectCard(key) {
  if (key !== view.selected) view.status = null;
  view.selected = key;
  tellDroppedDraft();
  render();
}

// On a narrow screen the details stand below the whole list.
function openCard(key) {
  selectCard(key);
  if (window.matchMedia(NARROW_SCREEN).matches) byId('back-to-list').scrollIntoView({ block: 'start' });
}

function selectedRow() {
  return byId('card-list').querySelector('.row[aria-current="true"]');
}

function backToList() {
  const row = selectedRow();
  if (row) goTo(row, 'center');
  else byId('card-list').scrollIntoView({ block: 'start' });
}

function moveSelection(step) {
  const list = listedCards();
  if (!list.length) return;
  const index = list.findIndex((entry) => cardKey(entry) === view.selected);
  const next = index < 0 ? list[0] : list[Math.min(Math.max(index + step, 0), list.length - 1)];
  selectCard(cardKey(next));
  goTo(selectedRow(), 'nearest');
}

/* Inbox: details of one card */

function renderDetails() {
  const entry = selectedCard();
  const box = byId('card-details');
  // The waiting time changes all the time: it is written in place, so that it rebuilds nothing. The record of a run is
  // not shown here, and a new build would take back "Copied" right when the owner runs the command.
  const signature = entry
    ? { ...entry, waiting_seconds: undefined, run: undefined }
    : { gone: view.selected, hasCards: cards().length > 0 };
  renderWhenChanged(box, signature, () => entry ? detailParts(entry) : [emptyDetails()]);
  if (!entry) return;
  setText(box.querySelector('.origin-text'), originText(entry));
  showDraft(entry);
}

function emptyDetails() {
  if (cards().length) return el('p', 'note', t('cardGone'));
  return el('p', 'note', t('noCards'), ' ', helpLink('help-details'));
}

function originText(entry) {
  const asks = t('asks', { agent: askerName(entry), session: shortName(entry.session) });
  return [entry.card.ticket, asks, entry.role, timeWord(entry)].filter(Boolean).join(' · ');
}

function urgencyMark(isBlocking, word) {
  return el('span', isBlocking ? 'mark-blocking' : 'note', word);
}

function detailParts(entry) {
  const { card } = entry;
  return [
    el('h2', '', card.title),
    el('p', 'note', el('span', 'origin-text'), ' · ', urgencyMark(card.blocking, urgencyWord(entry))),
    el('p', 'question', card.question),
    ...stateNotices(entry),
    card.options ? optionList(entry) : null,
    card.kind === 'host-run' ? hostRun(entry) : null,
    fact('undo', card.undo),
    fact('whyNow', card.why_now),
    card.details ? fact('details', el('code', '', card.details)) : null,
    showsWakeNote(entry) ? el('p', 'note', t('nextMessage')) : null,
    actions(entry),
    isAnswerable(entry) ? el('p', 'note', keysLine(entry.card)) : null,
    el('p', 'card-id', t('cardId', { id: entry.id }))
  ];
}

function keysLine(card) {
  if (card.options) return t('keysOptions', { n: card.options.length });
  return t(card.kind === 'note' ? 'keysNote' : 'keysText');
}

function fact(label, value) {
  return value ? el('p', '', el('span', 'note', t(label)), ' ', value) : null;
}

function showsWakeNote(entry) {
  const isLive = entry.state === 'open' || entry.state === 'sent';
  return isLive && entry.card.wake === 'next-message' && entry.card.kind !== 'stop';
}

function stateNotices(entry) {
  if (entry.state === 'not-connected') return [el('p', 'callout bad', t('lost'))];
  if (entry.state === 'changed') return [el('p', 'callout bad', t('changed')), sentAnswer(entry)];
  if (entry.state === 'sent') return [el('p', 'callout ok', t('notTaken')), sentAnswer(entry)];
  if (entry.card.kind === 'stop') return [el('p', 'callout bad', t('stop'))];
  return [];
}

function sentAnswer(entry) {
  const { answer } = entry;
  if (!answer) return null;
  return el('div', 'sent-answer',
    el('p', 'note', t('youSent', { time: clockTime(answer.answered) })),
    answer.choice ? el('p', '', `${answer.choice}. ${answer.choice_label}`) : null,
    answer.text ? el('p', '', t('sentText', { text: answer.text })) : null,
    answer.seen ? el('p', '', t('sentSeen')) : null);
}

// The options keep the order and the numbers of the card.
function optionList(entry) {
  return el('ol', 'options', ...entry.card.options.map((option, index) => optionRow(entry, option, index + 1)));
}

function optionRow(entry, option, number) {
  const label = `${number}. ${option.label}`;
  const isSent = entry.state === 'sent' && entry.answer && entry.answer.choice === number;
  const choice = isAnswerable(entry)
    ? button('option-button', `option:${number}`, () => toggleChoice(entry, number), label)
    : el('strong', 'option-label', label);
  if (isAnswerable(entry)) choice.dataset.number = String(number);
  return el('li', 'option', choice, el('div', 'option-text',
    entry.card.recommended === number ? el('span', 'badge recommended', t('recommended')) : null,
    el('span', '', option.leads_to),
    isAnswerable(entry) ? el('span', 'chosen-mark', t('chosen')) : null,
    isSent ? el('span', 'sent-mark', t('sentChoice')) : null));
}

function toggleChoice(entry, number) {
  changeDraft(entry, { choice: draftOf(entry).choice === number ? null : number });
}

function hostRun(entry) {
  if (entry.host_command !== null) return el('div', 'host-run', copyRow(entry.host_command), recordLine(entry));
  const reason = view.data.host_run_configured ? 'noCommand' : 'noTemplate';
  return el('div', 'host-run', copyRow(entry.card.script), el('p', '', t(reason)));
}

// An older panel gives no mark, and then nothing is said of a record.
function recordLine({ host_command_recorded: isRecorded }) {
  if (isRecorded === undefined) return null;
  return el('p', 'note', t(isRecorded ? 'recordNote' : 'recordOff'));
}

function actions(entry) {
  const parts = [];
  if (isAnswerable(entry)) parts.push(...answerControls(entry));
  if (canBePutOff(entry)) {
    parts.push(button('', 'later', () => putOff(entry), t(entry.later ? 'notLater' : 'later')));
  }
  return parts.length ? el('div', 'actions', ...parts) : null;
}

function answerControls(entry) {
  if (entry.card.kind === 'note') return [button('primary', 'seen', () => sendAnswer(entry), t('seen'))];
  const field = el('input', 'answer-field');
  field.type = 'text';
  field.maxLength = MAX_ANSWER_TEXT_CHARS;
  field.autocomplete = 'off';
  field.value = draftOf(entry).text;
  field.placeholder = t('ownAnswer');
  field.setAttribute('aria-label', t('ownAnswer'));
  field.dataset.focusKey = 'field';
  field.addEventListener('input', () => changeDraft(entry, { text: field.value }));
  const send = button('primary send', 'send', () => sendAnswer(entry));
  return [field, send, entry.card.options ? el('span', 'note send-hint', t('chooseFirst')) : null];
}

// Marks the chosen option and names on the button what it will send.
function showDraft(entry) {
  const box = byId('card-details');
  const { choice } = draftOf(entry);
  for (const option of box.querySelectorAll('.option-button')) {
    const isChosen = Number(option.dataset.number) === choice;
    option.setAttribute('aria-pressed', String(isChosen));
    option.parentElement.classList.toggle('is-chosen', isChosen);
  }
  const send = box.querySelector('.send');
  if (!send) return;
  const what = describeDraft(entry);
  setText(send, what ? t('sendNamed', { what }) : t('send'));
  send.disabled = !what || send === sendingButton();
  const hint = box.querySelector('.send-hint');
  if (hint) hint.hidden = Boolean(what);
}

function describeDraft(entry) {
  const content = answerContent(entry);
  if (!content) return '';
  if (!content.choice) return t('yourText', { text: preview(content.text) });
  const choice = `${content.choice}. ${entry.card.options[content.choice - 1].label}`;
  return content.text ? t('plusText', { choice }) : choice;
}

function preview(text) {
  return text.length > TEXT_PREVIEW_CHARS ? `${text.slice(0, TEXT_PREVIEW_CHARS)}…` : text;
}

function renderStatus() {
  const status = view.status && view.status.card === view.selected ? view.status : null;
  showStatus(byId('card-status'), status ? statusText(status) : '', Boolean(status && status.code));
}

function statusText({ key, code }) {
  return code ? lookUp(table('errors'), code, t('failed', { code })) : t(key);
}

function helpLink(focusKey) {
  return button('link', focusKey, () => openTab('help'), t('openHelp'));
}

/* Inbox: sessions and recent cards */

function renderSessions() {
  const rows = view.data.sessions.map((session) => ({
    name: [agentName(session.agent), shortName(session.name), session.role].filter(Boolean).join(' · '),
    since: t('sessionSince', { time: clockTime(session.started), n: session.open_cards }),
    isConnected: session.connected
  }));
  renderWhenChanged(byId('session-list'), rows, () => {
    if (!rows.length) return [el('li', 'note', t('noSessions'))];
    return rows.map((row) => el('li', 'session',
      el('div', '', el('div', '', row.name), el('div', 'note', row.since)),
      el('span', row.isConnected ? 'ok' : 'bad', t(row.isConnected ? 'connected' : 'markLost'))));
  });
}

function renderRecent() {
  const { recent } = view.data;
  setText(byId('recent-title'), t('recent', { n: recent.length }));
  renderWhenChanged(byId('recent-list'), recent, () => recent.map((note) => el('li', 'recent',
    el('div', '', `${clockTime(note.closed)} · ${agentName(note.agent)}, ${shortName(note.session)}`),
    el('div', 'note', lookUp(table('closing'), note.reason)),
    el('code', '', note.id))));
}

/* Notifications of the browser */

function isNotifying() {
  return view.isNotifyOn && 'Notification' in window && Notification.permission === 'granted';
}

function notifyProblem() {
  if (!('Notification' in window)) return 'notifyMissing';
  return Notification.permission === 'denied' || view.isNotifyRefused ? 'notifyRefused' : '';
}

// One node for the whole life of the page: the core keeps it up to date, wherever a unit has put it.
const notifyBox = el('div', 'notify');

function renderNotifyControl() {
  const isOn = isNotifying();
  const problem = notifyProblem();
  renderWhenChanged(notifyBox, [isOn, problem], () => [
    switchButton('notify', isOn, flipNotify, t('notify')),
    el('p', 'note', t('notifyWhat')),
    problem ? el('p', 'bad', t(problem)) : null
  ]);
  return notifyBox;
}

async function flipNotify() {
  const isOn = !isNotifying() && await askToNotify();
  view.isNotifyOn = isOn;
  writeStored(NOTIFY_STORAGE_KEY, isOn ? NOTIFY_ON : null);
  renderNotifyControl();
}

async function askToNotify() {
  if (!('Notification' in window)) return false;
  const isAllowed = await Notification.requestPermission() === 'granted';
  view.isNotifyRefused = !isAllowed;
  return isAllowed;
}

function notifyAboutNewCards(knownKeys) {
  if (!isNotifying() || document.visibilityState !== 'hidden') return;
  cardsOfGroup('waiting')
    .filter((entry) => !knownKeys.has(cardKey(entry)))
    .forEach(notifyAbout);
}

function notifyAbout(entry) {
  const key = cardKey(entry);
  const body = `${whoAsks(entry)} · ${urgencyWord(entry)}`;
  try {
    // With the tag, two open pages of one panel show one notification.
    const notification = new Notification(entry.card.title, { body, tag: key });
    notification.addEventListener('click', () => {
      window.focus();
      notification.close();
      // The tab of an open dialog must stay: without it the dialog is not in view and still holds the whole page.
      if (hasOpenDialog()) return;
      // Selected first: the card that was open before must not count as seen when the tab shows.
      selectCard(key);
      showTab(INBOX);
      openCard(key);
    });
  } catch {
    // Some browsers have the name and refuse to make one. The page must go on reading the state.
  }
}

/* Units: the parts of the panel that have a script of their own in units/ */

const registeredUnits = [];
const unitTabs = new Map(); // id of a unit -> what addUnitTab() keeps for it
let hasStarted = false;

// A control that belongs to the core and stands in the content of a unit.
const CONTROLS = { notify: renderNotifyControl };

devenvPanel.registerTab = (unit) => {
  const reason = whyRefused(unit);
  if (reason) console.error(`The part "${unit.id}" is not on the panel: ${reason}.`);
  else registeredUnits.push(unit);
};

function whyRefused({ id, strings, render: renderContent }) {
  if (id === INBOX || registeredUnits.some((unit) => unit.id === id)) return 'its id is taken';
  if (typeof renderContent !== 'function') return 'it has no render()';
  if (!Object.keys(PANEL_STRINGS).every((language) => strings?.[language]?.tab)) return 'its tab has no name';
  return hasStarted ? 'the page has already started' : '';
}

// The tab button and the tab panel. The core writes its own lines above `root`; the unit owns all that is in `root`.
function addUnitTab(unit) {
  const { id } = unit;
  const name = el('span');
  const count = unit.count ? el('span', 'badge') : null;
  const tabButton = el('button', '', name, ' ', count);
  tabButton.type = 'button';
  tabButton.id = `tab-${id}`;
  tabButton.dataset.tab = id;
  tabButton.setAttribute('role', 'tab');
  tabButton.setAttribute('aria-controls', `panel-${id}`);
  byId('tabs').append(tabButton);

  const problemLine = unitLine('callout warn');
  const failureLine = unitLine('callout bad');
  const root = el('div');
  const tabPanel = el('section', '', failureLine, problemLine, root);
  tabPanel.id = `panel-${id}`;
  tabPanel.hidden = true;
  tabPanel.dataset.unit = id;
  tabPanel.setAttribute('role', 'tabpanel');
  tabPanel.setAttribute('aria-labelledby', tabButton.id);
  byId('panels').append(tabPanel);

  // failedCalls: names of the unit's functions that threw at their last call; reported: errors that the console has.
  const tab = { unit, name, count, problemLine, failureLine, root, failedCalls: new Set(), reported: new Set() };
  tab.panel = panelFor(tab);
  unitTabs.set(id, tab);
}

function unitLine(className) {
  const line = el('p', className);
  line.hidden = true;
  line.setAttribute('role', 'status');
  return line;
}

// All that a unit gets from the page.
function panelFor(tab) {
  const textOrTable = (key) => lookUp(tab.unit.strings[view.language], key, table(key));
  return Object.freeze({
    ui: devenvPanel.ui,
    t: (key, values = {}) => fill(textOrTable(key), values),
    table: textOrTable,
    language: () => view.language,
    state: () => view.data,
    openTab,
    // Also after a dialog was closed: only then a page without a valid key can hide what it shows.
    redraw: () => {
      renderUnit(tab);
      showAccess();
    },
    hasAccess: () => Boolean(view.token),
    control: (name) => lookUp(CONTROLS, name, () => null)(),
    read: (path, onDone) => read(path, (...result) => attempt(tab, 'onDone', () => onDone(...result))),
    write: (focusKey, path, body, onDone) => {
      if (view.sending) return false;
      write({ focusKey, place: tab.root }, path, body, (...result) => attempt(tab, 'onDone', () => onDone(...result)));
      render();
      return true;
    }
  });
}

// An error in a unit must not stop the page: its tab says so, and the console gets each error once.
function attempt(tab, call, action) {
  try {
    action();
    tab.failedCalls.delete(call);
  } catch (error) {
    tab.failedCalls.add(call);
    reportOnce(tab, call, error);
  }
  const hasFailed = tab.failedCalls.size > 0;
  tab.failureLine.hidden = !hasFailed;
  setText(tab.failureLine, hasFailed ? t('unitFailed') : '');
  tab.root.hidden = tab.failedCalls.has('render');
  return !tab.failedCalls.has(call);
}

function reportOnce(tab, call, error) {
  const text = `${call}: ${errorText(error)}`;
  if (tab.reported.has(text)) return;
  tab.reported.add(text);
  console.error(`The part "${tab.unit.id}" failed in ${call}():`, error);
}

// A script can throw anything, also an object that cannot become a text.
function errorText(error) {
  try {
    return String(error);
  } catch {
    return 'an error without a text';
  }
}

// The entry of the state object, or null for a unit without data.
function entryOf({ unit }) {
  return view.data ? lookUp(view.data.units, unit.id, null) : null;
}

function canRender({ unit }) {
  return Boolean(view.data || unit.showsBeforeState);
}

function renderUnits() {
  unitTabs.forEach(renderCount);
  if (view.tab !== INBOX) renderUnit(unitTabs.get(view.tab));
}

function renderCount(tab) {
  if (!tab.count || !view.data) return;
  let count = '';
  attempt(tab, 'count', () => { count = String(tab.unit.count(entryOf(tab), tab.panel) ?? ''); });
  setText(tab.count, count);
  tab.count.hidden = !count;
}

function renderUnit(tab) {
  if (!canRender(tab)) return;
  const entry = entryOf(tab);
  const problem = entry && entry.problem;
  tab.problemLine.hidden = !problem;
  setText(tab.problemLine, problem ? lookUp(table('unitProblems'), problem) : '');
  attempt(tab, 'render', () => tab.unit.render(tab.root, entry, tab.panel));
  showSending();
}

// Only the tab in view is rendered at every state, so a tab is rendered when it is opened.
function openUnit(id) {
  const tab = unitTabs.get(id);
  if (!tab) return;
  // What failed after an earlier click is over. A failed render or count goes away when that call works again.
  tab.failedCalls.delete('open');
  tab.failedCalls.delete('onDone');
  renderUnit(tab);
}

// Whether the unit could show that part of its content.
function openPart(id, part) {
  const tab = unitTabs.get(id);
  if (!tab || !tab.unit.open || !canRender(tab) || tab.failedCalls.has('render')) return false;
  return attempt(tab, 'open', () => tab.unit.open(part, tab.panel));
}

/* Header and tabs */

function renderHeader() {
  const { workspace } = view.data;
  setText(byId('workspace-name'), workspace.name);
  setText(byId('workspace-path'), t('workspacePath', { path: workspace.path }));
  setText(byId('count-inbox'), String(cardsOfGroup('waiting').length));
}

// The title and the icon of the browser tab say how many cards wait.
function showWaitingSignal() {
  const waiting = view.token ? cardsOfGroup('waiting').length : 0;
  const title = waiting ? `(${waiting}) ${t('title')}` : t('title');
  if (document.title !== title) document.title = title;
  const icon = waiting ? WAITING_ICON : ICON;
  if (byId('page-icon').getAttribute('href') !== icon) byId('page-icon').setAttribute('href', icon);
}

function tabButtons() {
  return [...byId('tabs').querySelectorAll('[role="tab"]')];
}

function showTab(name) {
  view.tab = name;
  for (const tab of tabButtons()) {
    const isSelected = tab.dataset.tab === name;
    tab.setAttribute('aria-selected', String(isSelected));
    tab.tabIndex = isSelected ? 0 : -1;
  }
  showPanel();
  openUnit(name);
  tellDroppedDraft();
}

// Shows one part of a tab, or only the tab: then the focus goes to its button.
function openTab(id, part = null) {
  if (id !== INBOX && !unitTabs.has(id)) return;
  showTab(id);
  if (part === null || !openPart(id, part)) goTo(byId(`tab-${id}`), 'nearest');
}

function showPanel() {
  const isLoading = view.tab === INBOX ? !view.data : !canRender(unitTabs.get(view.tab));
  byId('loading').hidden = !isLoading;
  for (const { dataset } of tabButtons()) byId(`panel-${dataset.tab}`).hidden = isLoading || dataset.tab !== view.tab;
}

function handleTabKeys(event) {
  const tabs = tabButtons();
  const index = tabs.indexOf(event.target);
  const targets = { ArrowLeft: index - 1, ArrowRight: index + 1, Home: 0, End: tabs.length - 1 };
  if (index < 0 || !Object.hasOwn(targets, event.key)) return;
  event.preventDefault();
  const next = tabs[(targets[event.key] + tabs.length) % tabs.length];
  showTab(next.dataset.tab);
  next.focus();
}

function showThemeChoice() {
  for (const choice of byId('themes').querySelectorAll('button')) {
    choice.setAttribute('aria-pressed', String(choice.dataset.themeChoice === view.theme));
  }
}

function handleThemeClick(event) {
  const theme = event.target.dataset.themeChoice;
  if (![SYSTEM_THEME, ...FORCED_THEMES].includes(theme)) return;
  view.theme = theme;
  chooseTheme(theme);
  showThemeChoice();
}

function showLanguageChoice() {
  for (const choice of byId('languages').querySelectorAll('button')) {
    choice.setAttribute('aria-pressed', String(choice.dataset.language === view.language));
  }
}

function handleLanguageClick(event) {
  const { language } = event.target.dataset;
  if (!Object.hasOwn(PANEL_STRINGS, language)) return;
  view.language = language;
  writeStored(LANGUAGE_STORAGE_KEY, language);
  fillPageTexts();
  showLanguageChoice();
  render();
}

/* Keys */

// A dialog of a unit takes all keys itself.
function hasOpenDialog() {
  return document.querySelector('dialog[open]') !== null;
}

function handleKeys(event) {
  if (!view.token || hasOpenDialog() || event.ctrlKey || event.altKey || event.metaKey) return;
  if (event.key === '?' && event.target.tagName !== 'INPUT') {
    event.preventDefault();
    openTab('help');
  } else if (view.tab === INBOX && view.data) {
    handleInboxKeys(event);
  }
}

function handleInboxKeys(event) {
  const entry = selectedCard();
  if (event.target.tagName === 'INPUT') {
    if (event.key === 'Enter' && !event.isComposing) sendOnce(event, entry);
    return;
  }
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    moveSelection(event.key === 'ArrowDown' ? 1 : -1);
  } else if (event.key === 'Enter' && enterSends(event.target)) {
    sendOnce(event, entry);
  } else if (entry && isAnswerable(entry) && /^[1-9]$/.test(event.key)) {
    const number = Number(event.key);
    if (entry.card.options && number <= entry.card.options.length) toggleChoice(entry, number);
  }
}

// On every other button Enter keeps its own meaning: it presses that button.
function enterSends(target) {
  return target === document.body || target.matches('.row[aria-current="true"], .option-button[aria-pressed="true"]');
}

// A note has no choose step, so no key sends it from outside its button.
function sendOnce(event, entry) {
  event.preventDefault();
  if (!event.repeat && entry && entry.card.kind !== 'note') sendAnswer(entry);
}

/* Server */

function takeToken() {
  const fromAddress = new URLSearchParams(window.location.hash.slice(1)).get('t');
  if (!fromAddress) return readStored(TOKEN_STORAGE_KEY, 'sessionStorage');
  window.history.replaceState(null, '', window.location.pathname);
  writeStored(TOKEN_STORAGE_KEY, fromAddress, 'sessionStorage');
  return fromAddress;
}

// The fetch mode stays the default. The page is served with "Referrer-Policy: no-referrer", and with that policy
// the Fetch standard sends "Origin: null" on a write in every mode but "cors": the server would refuse it.
function request(path, options = {}) {
  return fetch(path, {
    ...options,
    headers: { ...options.headers, [TOKEN_HEADER]: view.token },
    signal: AbortSignal.timeout(REQUEST_TIMEOUT_MS)
  });
}

let pollTimer = null;
let isPolling = false;

async function poll() {
  if (isPolling || !view.token) return;
  isPolling = true;
  clearTimeout(pollTimer);
  const { generation } = view;
  const data = await fetchState();
  isPolling = false;
  if (!view.token) return;
  const isOutdated = generation !== view.generation;
  try {
    if (data && !isOutdated) takeState(data);
  } finally {
    // Also after an error: the page must go on reading the state.
    pollTimer = setTimeout(poll, isOutdated ? 0 : POLL_INTERVAL_MS);
  }
}

function takeState(data) {
  const isFirst = view.data === null;
  const knownKeys = new Set(cards().map(cardKey));
  view.data = data;
  dropStaleDrafts();
  render();
  if (!isFirst) notifyAboutNewCards(knownKeys);
}

async function fetchState() {
  const { token } = view;
  try {
    const response = await request('/api/state');
    if (response.status === 403) {
      // A new address may have arrived while this request with the old token ran.
      if (token === view.token) showTokenLine();
      return null;
    }
    if (!response.ok) throw new Error(`status ${response.status}`);
    const data = await response.json();
    showOffline(false);
    return data;
  } catch {
    showOffline(true);
    return null;
  }
}

function showOffline(isOffline) {
  view.isOffline = isOffline;
  setText(byId('offline'), isOffline ? t('offline') : '');
}

// Returns [code, answer]: '' and the object of the answer when all is done, else the error code and null.
async function ask(path, options) {
  try {
    const response = await request(path, options);
    if (response.ok) return ['', await response.json()];
    const answer = await response.json().catch(() => ({}));
    return [String(answer.error || response.status), null];
  } catch {
    return ['no-answer', null];
  }
}

function post(path, body) {
  return ask(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
}

// For what is too long for the state. `onDone` is as in write().
async function read(path, onDone) {
  const { token } = view;
  const [code, answer] = await ask(path);
  onDone(code, answer);
  if (code === 'forbidden' && token === view.token) {
    showTokenLine();
    return;
  }
  render();
}

// One write at a time; the state is read again after it. `focusKey` names the pressed button in the node `place`, and
// `card` is the cardKey of a write that belongs to a card. `onDone` gets what ask() returns.
async function write({ focusKey, place, card = null }, path, body, onDone) {
  const { token } = view;
  startSending(focusKey, place, card);
  const [code, answer] = await post(path, body);
  endSending();
  view.generation += 1;
  onDone(code, answer);
  // As in fetchState(): the refusal of an old key says nothing about the new one.
  if (code === 'forbidden' && token === view.token) {
    showTokenLine();
    return;
  }
  render();
  poll();
}

function startSending(focusKey, place, card) {
  view.sending = { key: focusKey, place, card, hadFocus: false };
  view.sending.hadFocus = document.activeElement === sendingButton();
}

// The pressed button of the running write. A render can put a new node in its place, so it is found by its key. The
// buttons of all cards have the same keys: when another card is open, the pressed button is not on the page.
function sendingButton() {
  if (!view.sending) return null;
  const { key, place, card } = view.sending;
  return card === null || card === view.selected ? nodeByFocusKey(place, key) : null;
}

function showSending() {
  const pressed = sendingButton();
  if (!pressed) return;
  pressed.disabled = true;
  pressed.setAttribute('aria-busy', 'true');
}

// A button loses the focus when it is disabled: it gets it back, unless the owner has moved on.
function endSending() {
  const pressed = sendingButton();
  const { hadFocus } = view.sending;
  view.sending = null;
  if (!pressed) return;
  pressed.disabled = false;
  pressed.removeAttribute('aria-busy');
  if (hadFocus && document.activeElement === document.body) pressed.focus({ preventScroll: true });
}

function writeForCard(entry, focusKey, path, body, doneKey) {
  const card = cardKey(entry);
  if (view.sending) {
    // A second press of the button whose write runs asks for nothing new.
    if (view.sending.card === card && view.sending.key === focusKey) return;
    view.status = { card, code: 'busy' };
    render();
    return;
  }
  view.status = null;
  write({ focusKey, place: byId('card-details'), card }, path, body, (code) => {
    // The line about the address takes the place of the page then.
    if (code === 'forbidden') return;
    // A later press on this card was not sent, and that must stay in view.
    if (view.status && view.status.card === card && view.status.code === 'busy') return;
    if (view.selected === card) view.status = code ? { card, code } : { card, key: doneKey };
  });
  render();
}

function sendAnswer(entry) {
  const content = answerContent(entry);
  if (!content) return;
  const body = { start: entry.start, card: entry.id, card_sha256: entry.sha256, ...content };
  writeForCard(entry, entry.card.kind === 'note' ? 'seen' : 'send', '/api/answer', body, 'sent');
}

function putOff(entry) {
  writeForCard(entry, 'later', '/api/later', { start: entry.start, card: entry.id, later: !entry.later }, 'saved');
}

/* Start */

function render() {
  showWaitingSignal();
  showPanel();
  renderNotifyControl();
  if (view.data) {
    renderHeader();
    renderInbox();
  }
  renderUnits();
  showSending();
}

function showTokenLine() {
  view.token = null;
  clearTimeout(pollTimer);
  writeStored(TOKEN_STORAGE_KEY, null, 'sessionStorage');
  showAccess();
  showOffline(false);
  showWaitingSignal();
  if (hasOpenDialog()) render();
}

// Without a valid key the page shows only the line about the address. An open dialog stays: hidden, it would still hold
// the whole page, and the text that the owner has typed there would be out of reach. The dialog itself says what to do.
function showAccess() {
  byId('app').hidden = !view.token && !hasOpenDialog();
  byId('no-token').hidden = Boolean(view.token);
}

function connect() {
  view.token = takeToken();
  if (!view.token) {
    showTokenLine();
    return;
  }
  showAccess();
  view.generation += 1;
  poll();
}

// The texts that stand in index.html.
function fillPageTexts() {
  document.documentElement.lang = view.language;
  for (const node of document.querySelectorAll('[data-text]')) node.textContent = t(node.dataset.text);
  for (const node of document.querySelectorAll('[data-label]')) node.setAttribute('aria-label', t(node.dataset.label));
  for (const node of document.querySelectorAll('[data-language]')) {
    node.textContent = PANEL_STRINGS[node.dataset.language].languageName;
  }
  for (const { name, panel } of unitTabs.values()) name.textContent = panel.t('tab');
  showOffline(view.isOffline);
}

function start() {
  hasStarted = true;
  registeredUnits.forEach(addUnitTab);
  fillPageTexts();
  showTab(view.tab);
  showThemeChoice();
  showLanguageChoice();
  render();
  for (const tab of tabButtons()) tab.addEventListener('click', () => showTab(tab.dataset.tab));
  byId('tabs').addEventListener('keydown', handleTabKeys);
  byId('themes').addEventListener('click', handleThemeClick);
  byId('languages').addEventListener('click', handleLanguageClick);
  byId('back-to-list').addEventListener('click', backToList);
  document.addEventListener('keydown', handleKeys);
  document.addEventListener('visibilitychange', tellDroppedDraft);
  // A new address from the terminal in the same tab changes the fragment only: no reload happens.
  window.addEventListener('hashchange', connect);
  connect();
}

// By then every deferred script has run, so every unit has registered itself.
document.addEventListener('DOMContentLoaded', start);
