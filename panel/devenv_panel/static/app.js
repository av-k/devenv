/* global PANEL_STRINGS, FORCED_THEMES, SYSTEM_THEME, storedTheme, chooseTheme, readStored, writeStored */
'use strict';

const POLL_INTERVAL_MS = 2000;
const REQUEST_TIMEOUT_MS = 10000;
// These two are limits of cards.py.
const MAX_ANSWER_TEXT_CHARS = 2000;
const MAX_OPTIONS = 4;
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
const ANSWERABLE_KINDS = ['choice', 'confirm', 'text', 'note'];
const LIST_GROUPS = ['waiting', 'sent', 'later', 'lost'];
const GROUP_TITLES = { waiting: 'groupWaiting', sent: 'groupSent', later: 'groupLater', lost: 'groupLost' };
const AGENT_NAMES = { claude: 'Claude', codex: 'Codex', agy: 'agy' };
// Control characters and direction marks: the panel refuses an answer text that holds one.
const FORBIDDEN_TEXT_CHARS = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g;

const view = {
  token: null,
  data: null, // the last object of /api/state
  generation: 0, // grows with every write, so that an older read is dropped
  sending: null, // {key, card, hadFocus} of the pressed button while its write runs; a switch has no card
  isOffline: false,
  tab: 'inbox',
  theme: storedTheme(),
  language: firstLanguage(),
  selected: null, // cardKey of the card in the details pane
  drafts: new Map(), // cardVersion -> {choice, text}
  droppedDrafts: new Set(), // cardKey of the cards whose dropped draft the owner has not been told about
  status: null, // {card, key} with the key of a text, or {card, code} with an error code
  switchStatus: null, // {key} or {code}, like `status`
  isNotifyOn: readStored(NOTIFY_STORAGE_KEY) === NOTIFY_ON,
  isNotifyRefused: false,
  work: null, // workKey of the item in the Conveyor's details pane
  openGroups: new Set() // done groups that show their items
};

const renderedSignatures = new Map();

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

function fill(text, values) {
  return text.replace(/\{(\w+)\}/g, (field, name) => Object.hasOwn(values, name) ? values[name] : field);
}

// For a word that comes from the server: only an own key of the table counts.
function lookUp(words, word, fallback = word) {
  return Object.hasOwn(words, word) ? words[word] : fallback;
}

function duration(seconds) {
  const minutes = Math.floor(seconds / 60);
  if (minutes < 1) return t('underMinute');
  if (minutes < 60) return t('minutes', { m: minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return t('hours', { h: hours, m: minutes % 60 });
  return t('days', { d: Math.floor(hours / 24), h: hours % 24 });
}

function clockTime(isoTime) {
  const date = new Date(isoTime);
  if (Number.isNaN(date.getTime())) return String(isoTime);
  const isToday = date.toDateString() === new Date().toDateString();
  const day = isToday ? {} : { day: '2-digit', month: '2-digit' };
  return new Intl.DateTimeFormat(view.language, { ...day, hour: '2-digit', minute: '2-digit' }).format(date);
}

// "devenv-shop-1a2b3c4d-claude-1" -> "claude-1"
function shortName(sessionName) {
  const match = /-([a-z]+-[0-9]+)$/.exec(sessionName);
  return match ? match[1] : sessionName;
}

function agentName(agent) {
  return lookUp(AGENT_NAMES, agent);
}

// The name on the card comes first: the launcher knows only what it started, and that can be a shell.
function askerName(entry) {
  return entry.card.agent || agentName(entry.agent);
}

/* DOM helpers */

function byId(id) {
  return document.getElementById(id);
}

// Children that are strings become text nodes: no text is ever read as markup.
function el(tag, className, ...children) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  node.append(...children.filter((child) => child !== null && child !== undefined && child !== ''));
  return node;
}

function button(className, focusKey, onClick, ...children) {
  const node = el('button', className, ...children);
  node.type = 'button';
  node.dataset.focusKey = focusKey;
  node.addEventListener('click', onClick);
  return node;
}

function setText(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

// Rebuilds the children only when what they show or the language has changed, and keeps the focus and the caret.
function renderWhenChanged(container, signature, build) {
  const next = JSON.stringify([view.language, signature]);
  if (renderedSignatures.get(container) === next) return;
  renderedSignatures.set(container, next);
  const focus = rememberFocus(container);
  container.replaceChildren(...build().filter(Boolean));
  restoreFocus(container, focus);
}

function nodeByFocusKey(container, key) {
  return [...container.querySelectorAll('[data-focus-key]')].find((node) => node.dataset.focusKey === key);
}

function rememberFocus(container) {
  const node = document.activeElement;
  if (!node || !container.contains(node) || !node.dataset.focusKey) return null;
  return { key: node.dataset.focusKey, start: node.selectionStart, end: node.selectionEnd };
}

function restoreFocus(container, focus) {
  if (!focus) return;
  const node = nodeByFocusKey(container, focus.key);
  if (!node) return;
  node.focus({ preventScroll: true });
  if (node.tagName === 'INPUT') node.setSelectionRange(focus.start, focus.end);
}

// Brings a node on the page into view and moves the focus there.
function goTo(node, block = 'start') {
  node.focus({ preventScroll: true });
  node.scrollIntoView({ block });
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
  if (view.tab !== 'inbox' || document.visibilityState === 'hidden') return;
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
    t('sessionNotices', { n: count }), ' ', button('link', 'show-notices', openNotices, t('showNotices'))
  ]);
}

function openNotices() {
  showTab('addons');
  goTo(byId('notices-title'));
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
  // The waiting time changes all the time: it is written in place, so that it rebuilds nothing.
  const signature = entry
    ? { ...entry, waiting_seconds: undefined }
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
  if (entry.host_command !== null) return el('div', 'host-run', copyRow(entry.host_command));
  const reason = view.data.host_run_configured ? 'noCommand' : 'noTemplate';
  return el('div', 'host-run', copyRow(entry.card.script), el('p', '', t(reason)));
}

function copyRow(text) {
  const copy = button('copy', 'copy', () => copyText(text, copy), t('copy'));
  return el('div', 'copy-row', el('pre', '', text), copy);
}

async function copyText(text, copyButton) {
  try {
    await navigator.clipboard.writeText(text);
    copyButton.textContent = t('copied');
  } catch {
    copyButton.textContent = t('copyFailed');
  }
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
  showStatus(byId('card-status'), view.status && view.status.card === view.selected ? view.status : null);
}

function showStatus(node, status) {
  setText(node, status ? statusText(status) : '');
  node.classList.toggle('bad', Boolean(status && status.code));
}

function statusText({ key, code }) {
  return code ? lookUp(table('errors'), code, t('failed', { code })) : t(key);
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

/* Conveyor */

function workKey(stationId, item) {
  return [stationId, item.file, item.kind, item.title].join('\n');
}

function stationName(id) {
  return lookUp(table('stations'), id);
}

function stateWord(state) {
  return lookUp(table('states'), state);
}

function waitingWord(waiting) {
  return waiting ? lookUp(table('waiting'), waiting, t('waitingOther', { who: waiting })) : '';
}

function itemsOfStation(station) {
  return station.groups ? station.groups.flatMap((group) => group.items) : station.items;
}

function renderConveyor() {
  const { board } = view.data;
  setText(byId('ticket-counts'), t('ticketCounts', {
    total: board.tickets_total,
    hidden: board.tickets_without_state,
    time: clockTime(board.read_at)
  }));
  byId('why-hidden').hidden = !board.tickets_without_state;
  byId('left-out').hidden = !board.left_out;
  setText(byId('left-out'), board.left_out ? t('leftOut', { n: board.left_out }) : '');
  const signature = [board.stations, view.work, [...view.openGroups]];
  renderWhenChanged(byId('board'), signature, () => board.stations.map(stationColumn));
  renderWorkDetails();
}

function stationColumn(station) {
  const parts = station.groups
    ? station.groups.flatMap((group) => doneGroup(station.id, group))
    : station.items.map((item) => workCard(station.id, item));
  return el('section', 'column',
    el('h2', 'section', stationName(station.id), ' ', el('span', 'badge', String(itemsOfStation(station).length))),
    ...(parts.length ? parts : [el('p', 'note', t('stationEmpty'))]));
}

function doneGroup(stationId, group) {
  const key = `${group.ticket}\n${group.file}`;
  const isOpen = view.openGroups.has(key);
  const toggle = button('work group', `group:${key}`, () => toggleGroup(key),
    el('span', '', `${isOpen ? '▾' : '▸'} ${t('doneItems', { ticket: group.ticket, n: group.count })}`));
  toggle.setAttribute('aria-expanded', String(isOpen));
  return [toggle, ...(isOpen ? group.items.map((item) => workCard(stationId, item)) : [])];
}

function toggleGroup(key) {
  if (!view.openGroups.delete(key)) view.openGroups.add(key);
  render();
}

function workCard(stationId, item) {
  const key = workKey(stationId, item);
  const card = button('work', `work:${key}`, () => selectWork(key),
    el('strong', '', item.title),
    item.ticket === item.title ? null : el('span', 'note', item.ticket),
    el('span', 'note', stateWord(item.state)),
    item.waiting ? el('span', 'work-waiting', waitingWord(item.waiting)) : null);
  card.setAttribute('aria-current', String(key === view.work));
  return card;
}

function selectWork(key) {
  view.work = view.work === key ? null : key;
  render();
  if (view.work) byId('work-details').scrollIntoView({ block: 'nearest' });
}

function selectedWork() {
  for (const station of view.data.board.stations) {
    const item = itemsOfStation(station).find((candidate) => workKey(station.id, candidate) === view.work);
    if (item) return { stationId: station.id, item };
  }
  return null;
}

function renderWorkDetails() {
  const work = selectedWork();
  const box = byId('work-details');
  box.hidden = !work;
  renderWhenChanged(box, work, () => work ? workParts(work) : []);
}

function workParts({ stationId, item }) {
  const rows = [
    ['station', stationName(stationId)],
    ['state', stateWord(item.state)],
    ['waitingFor', waitingWord(item.waiting)],
    ['nextStep', item.next],
    ['evidence', item.evidence],
    ['file', el('code', '', item.file)]
  ];
  return [
    el('h2', '', item.title),
    el('p', 'note', item.ticket),
    el('dl', 'work-facts', ...rows.flatMap(([label, value]) => [el('dt', 'note', t(label)), el('dd', '', value || '—')]))
  ];
}

/* Add-ons */

// A text of a workspace description: the page's language, then English, then the id.
function addonText(texts, id) {
  return lookUp(texts, view.language, lookUp(texts, FALLBACK_LANGUAGE, id));
}

function renderAddons() {
  const addons = [...view.data.addons].sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
  renderWhenChanged(byId('addon-rows'), addons, () => addons.map(addonRow));
  showStatus(byId('switch-status'), view.switchStatus);
  renderNotices();
}

function addonRow(addon) {
  const isBuiltIn = addon.source === 'panel';
  const ownTexts = lookUp(table('builtIn'), addon.id, { title: addon.id, what: addon.id });
  const title = isBuiltIn ? ownTexts.title : addonText(addon.title, addon.id);
  const what = isBuiltIn ? ownTexts.what : addonText(addon.what, addon.id);
  const configured = isBuiltIn ? addonSwitch(addon, title) : addonText(addon.configured, addon.id);
  return el('tr', '',
    el('td', 'addon-name',
      el('strong', '', title),
      isBuiltIn ? null : el('span', 'badge', t('byWorkspace')),
      ...addon.warnings.map((warning) => el('span', 'warn small', `! ${warning}`))),
    labelledCell('addonWhat', what),
    labelledCell('addonAgents', el('span', 'chips', ...addon.agents.map((agent) => el('span', 'badge', agentName(agent))))),
    labelledCell('addonConfigured', configured));
}

// The label shows on a narrow screen, where the table has no header row.
function labelledCell(label, content) {
  const cell = el('td', '', content);
  cell.dataset.columnLabel = t(label);
  return cell;
}

function addonSwitch(addon, title) {
  if (!addon.switch) return '';
  const { id, on } = addon.switch;
  const control = switchButton(`switch:${id}`, on, () => flipSwitch(id, !on), t(on ? 'on' : 'off'));
  control.setAttribute('aria-label', title);
  return control;
}

function switchButton(focusKey, isOn, onClick, label) {
  const control = button('switch', focusKey, onClick, el('span', 'switch-track'), el('span', '', label));
  control.setAttribute('role', 'switch');
  control.setAttribute('aria-checked', String(isOn));
  return control;
}

function renderNotices() {
  const { notices } = view.data;
  renderWhenChanged(byId('notice-list'), notices, () => {
    if (!notices.length) return [el('li', 'note', t('noNotices'))];
    return notices.map(noticeRow);
  });
}

// "<session name>.<time>.<8 hex digits>" -> the session name, short as in the inbox
function sessionOfStart(start) {
  return shortName(start.split('.').slice(0, -2).join('.'));
}

function noticeRow(notice) {
  return el('li', 'notice',
    el('div', '', el('strong', '', noticeSource(notice)), ' · ', el('code', '', notice.file)),
    notice.start ? el('div', 'note', t('startFolder'), ' ', el('code', '', notice.start)) : null,
    el('div', '', lookUp(table('problems'), notice.problem)),
    notice.errors.length ? el('ul', 'note', ...notice.errors.map((error) => el('li', '', error))) : null);
}

function noticeSource({ source, start }) {
  const word = lookUp(table('sources'), source);
  return start ? `${word} · ${sessionOfStart(start)}` : word;
}

/* Help */

function renderHelp() {
  const notify = { isOn: isNotifying(), problem: notifyProblem() };
  renderWhenChanged(byId('panel-help'), notify, () => table('help').map(helpSection));
}

function helpSection({ id, title, parts }) {
  const heading = el('h2', '', helpText(title));
  heading.id = `help-${id}`;
  heading.tabIndex = -1;
  return el('section', 'box', heading, ...parts.map(helpPart));
}

function helpPart(part) {
  if (part.control === 'notify') return notifyControl();
  if (Array.isArray(part)) return el('ul', '', ...part.map((point) => el('li', '', ...helpNodes(point))));
  return el('p', '', ...helpNodes(part));
}

function helpText(text) {
  return fill(text, { ...PANEL_STRINGS[view.language], maxOptions: MAX_OPTIONS });
}

// `...` is code and [[...]] is a key of the keyboard.
function helpNodes(text) {
  return helpText(text).split(/(`[^`]+`|\[\[[^\]]+\]\])/).map((piece) => {
    if (piece.startsWith('`')) return el('code', '', piece.slice(1, -1));
    if (piece.startsWith('[[')) return el('kbd', '', piece.slice(2, -2));
    return piece;
  });
}

function helpLink(focusKey) {
  return button('link', focusKey, () => openHelp(), t('openHelp'));
}

// At a section, or at the start with the focus on the tab.
function openHelp(sectionId) {
  showTab('help');
  if (sectionId) goTo(byId(`help-${sectionId}`));
  else goTo(byId('tab-help'), 'nearest');
}

/* Notifications of the browser */

function isNotifying() {
  return view.isNotifyOn && 'Notification' in window && Notification.permission === 'granted';
}

function notifyProblem() {
  if (!('Notification' in window)) return 'notifyMissing';
  return Notification.permission === 'denied' || view.isNotifyRefused ? 'notifyRefused' : '';
}

function notifyControl() {
  const problem = notifyProblem();
  return el('div', 'notify',
    switchButton('notify', isNotifying(), flipNotify, t('notify')),
    el('p', 'note', t('notifyWhat')),
    problem ? el('p', 'bad', t(problem)) : null);
}

async function flipNotify() {
  const isOn = !isNotifying() && await askToNotify();
  view.isNotifyOn = isOn;
  writeStored(NOTIFY_STORAGE_KEY, isOn ? NOTIFY_ON : null);
  renderHelp();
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
      // Selected first: the card that was open before must not count as seen when the tab shows.
      selectCard(key);
      showTab('inbox');
      openCard(key);
    });
  } catch {
    // Some browsers have the name and refuse to make one. The page must go on reading the state.
  }
}

/* Header and tabs */

function renderHeader() {
  const { workspace, board, notices } = view.data;
  const owner = board.stations.find((station) => station.id === 'owner');
  setText(byId('workspace-name'), workspace.name);
  setText(byId('workspace-path'), t('workspacePath', { path: workspace.path }));
  setText(byId('count-inbox'), String(cardsOfGroup('waiting').length));
  setText(byId('count-conveyor'), t('countOwner', { n: owner ? owner.items.length : 0 }));
  setText(byId('count-addons'), t('countNotices', { n: notices.length }));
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
  tellDroppedDraft();
}

// Only the help has something to show before the first state.
function showPanel() {
  const isLoading = !view.data && view.tab !== 'help';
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

function handleKeys(event) {
  if (!view.token || event.ctrlKey || event.altKey || event.metaKey) return;
  if (event.key === '?' && event.target.tagName !== 'INPUT') {
    event.preventDefault();
    openHelp();
  } else if (view.tab === 'inbox' && view.data) {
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
  if (data && !isOutdated) takeState(data);
  pollTimer = setTimeout(poll, isOutdated ? 0 : POLL_INTERVAL_MS);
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

// Returns '' when the write is done, else the error code.
async function post(path, body) {
  try {
    const response = await request(path, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body)
    });
    if (response.ok) return '';
    const answer = await response.json().catch(() => ({}));
    return String(answer.error || response.status);
  } catch {
    return 'no-answer';
  }
}

// One write at a time; the state is read again after it. `focusKey` names the pressed button, and `onDone` gets
// {key} with `doneKey`, or {code} with an error code. `card` is the cardKey of a write that belongs to a card.
async function write({ focusKey, card = null }, path, body, doneKey, onDone) {
  startSending(focusKey, card);
  const code = await post(path, body);
  endSending();
  view.generation += 1;
  if (code === 'forbidden') {
    showTokenLine();
    return;
  }
  onDone(code ? { code } : { key: doneKey });
  render();
  poll();
}

function startSending(focusKey, card) {
  view.sending = { key: focusKey, card, hadFocus: false };
  view.sending.hadFocus = document.activeElement === sendingButton();
}

// The pressed button of the running write. A render can put a new node in its place, so it is found by its key. The
// buttons of all cards have the same keys: when another card is open, the pressed button is not on the page.
function sendingButton() {
  if (!view.sending) return null;
  const { key, card } = view.sending;
  return card === null || card === view.selected ? nodeByFocusKey(document, key) : null;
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
  if (view.sending) return;
  const card = cardKey(entry);
  view.status = null;
  write({ focusKey, card }, path, body, doneKey, (result) => {
    if (view.selected === card) view.status = { card, ...result };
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

function flipSwitch(id, on) {
  if (view.sending) return;
  view.switchStatus = null;
  write({ focusKey: `switch:${id}` }, '/api/switch', { id, on }, 'saved', (result) => { view.switchStatus = result; });
  render();
}

/* Start */

function render() {
  showWaitingSignal();
  showPanel();
  renderHelp();
  if (!view.data) return;
  renderHeader();
  renderInbox();
  renderConveyor();
  renderAddons();
  showSending();
}

function showTokenLine() {
  view.token = null;
  clearTimeout(pollTimer);
  writeStored(TOKEN_STORAGE_KEY, null, 'sessionStorage');
  byId('app').hidden = true;
  byId('no-token').hidden = false;
  showOffline(false);
  showWaitingSignal();
}

function connect() {
  view.token = takeToken();
  if (!view.token) {
    showTokenLine();
    return;
  }
  byId('app').hidden = false;
  byId('no-token').hidden = true;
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
  showOffline(view.isOffline);
}

function start() {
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
  byId('why-hidden').addEventListener('click', () => openHelp('conveyor'));
  document.addEventListener('keydown', handleKeys);
  document.addEventListener('visibilitychange', tellDroppedDraft);
  // A new address from the terminal in the same tab changes the fragment only: no reload happens.
  window.addEventListener('hashchange', connect);
  connect();
}

start();
