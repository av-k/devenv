/* global PANEL_STRINGS, FORCED_THEMES, SYSTEM_THEME, storedTheme, chooseTheme */
'use strict';

const POLL_INTERVAL_MS = 2000;
const REQUEST_TIMEOUT_MS = 10000;
const MAX_ANSWER_TEXT_CHARS = 2000;
const TEXT_PREVIEW_CHARS = 30;
const NARROW_SCREEN = '(max-width: 760px)';
const TOKEN_HEADER = 'X-Devenv-Panel-Token';
const TOKEN_STORAGE_KEY = 'devenv-panel-token';
const FALLBACK_LANGUAGE = 'en';
const ANSWERABLE_KINDS = ['choice', 'confirm', 'text', 'note'];
const LIST_GROUPS = ['waiting', 'sent', 'later', 'lost'];
const GROUP_TITLES = { sent: 'groupSent', later: 'groupLater', lost: 'groupLost' };
const AGENT_NAMES = { claude: 'Claude', codex: 'Codex', agy: 'agy' };
// Control characters and direction marks: the panel refuses an answer text that holds one.
const FORBIDDEN_TEXT_CHARS = /[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]/g;

const pageLanguage = document.documentElement.lang;
const textLanguage = Object.hasOwn(PANEL_STRINGS, pageLanguage) ? pageLanguage : FALLBACK_LANGUAGE;
const strings = PANEL_STRINGS[textLanguage];

const view = {
  token: null,
  data: null, // the last object of /api/state
  generation: 0, // grows with every write, so that an older read is dropped
  isSending: false,
  tab: 'inbox',
  theme: storedTheme(),
  selected: null, // cardKey of the card in the details pane
  drafts: new Map(), // cardVersion -> {choice, text}
  status: null, // {card, text, isError}
  work: null, // workKey of the item in the Conveyor's details pane
  openGroups: new Set() // done groups that show their items
};

const renderedSignatures = new Map();

/* Texts */

function t(key, values = {}) {
  return strings[key].replace(/\{(\w+)\}/g, (_, name) => values[name]);
}

// For a word that comes from the server: only an own key of the table counts.
function lookUp(table, word, fallback = word) {
  return Object.hasOwn(table, word) ? table[word] : fallback;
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
  return new Intl.DateTimeFormat(textLanguage, { ...day, hour: '2-digit', minute: '2-digit' }).format(date);
}

// "devenv-shop-1a2b3c4d-claude-1" -> "claude-1"
function shortName(sessionName) {
  const match = /-([a-z]+-[0-9]+)$/.exec(sessionName);
  return match ? match[1] : sessionName;
}

function agentName(agent) {
  return lookUp(AGENT_NAMES, agent);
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

// Rebuilds the children only when what they show has changed, and keeps the focus and the caret.
function renderWhenChanged(container, signature, build) {
  const next = JSON.stringify(signature);
  if (renderedSignatures.get(container) === next) return;
  renderedSignatures.set(container, next);
  const focus = rememberFocus(container);
  container.replaceChildren(...build().filter(Boolean));
  restoreFocus(container, focus);
}

function rememberFocus(container) {
  const node = document.activeElement;
  if (!node || !container.contains(node) || !node.dataset.focusKey) return null;
  return { key: node.dataset.focusKey, start: node.selectionStart, end: node.selectionEnd };
}

function restoreFocus(container, focus) {
  if (!focus) return;
  const node = [...container.querySelectorAll('[data-focus-key]')].find((item) => item.dataset.focusKey === focus.key);
  if (!node) return;
  node.focus({ preventScroll: true });
  if (node.tagName === 'INPUT') node.setSelectionRange(focus.start, focus.end);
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
}

// A draft ends with its card, or with the text of its card. The owner is told when that was the card on the screen.
function dropStaleDrafts() {
  const versions = new Set(cards().map(cardVersion));
  const shown = selectedCard();
  for (const [version, draft] of view.drafts) {
    if (versions.has(version)) continue;
    view.drafts.delete(version);
    const isShownCardChanged = shown && version.startsWith(`${cardKey(shown)}\n`);
    if (isShownCardChanged && (draft.choice || draft.text)) {
      view.status = { card: cardKey(shown), text: errorText('card-changed'), isError: true };
    }
  }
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
      button('next-button', 'next', () => selectCard(cardKey(first)), first.card.title),
      el('span', 'note', note)
    ];
  });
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
  return marks;
}

function rowTexts(entry) {
  const who = `${agentName(entry.agent)}, ${shortName(entry.session)}`;
  const waits = t('waits', { time: duration(entry.waiting_seconds) });
  return {
    key: cardKey(entry),
    title: entry.card.title,
    origin: [entry.card.ticket, who, waits].filter(Boolean).join(' · '),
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
    if (!filled.length) return [el('p', 'note', t('emptyList'))];
    return filled.flatMap(({ group, rows }) => [
      GROUP_TITLES[group] ? el('h2', 'section', t(GROUP_TITLES[group])) : null,
      ...rows.map(cardRow)
    ]);
  });
}

function cardRow(texts) {
  const row = button('row', `row:${texts.key}`, () => selectCard(texts.key),
    el('strong', '', texts.title),
    el('span', 'note', texts.origin),
    el('span', 'row-marks',
      el('span', texts.isBlocking ? 'mark-blocking' : 'note', texts.urgency),
      texts.marks ? el('span', 'note', ` · ${texts.marks}`) : null));
  row.setAttribute('aria-current', String(texts.isSelected));
  return row;
}

function selectCard(key) {
  if (key !== view.selected) view.status = null;
  view.selected = key;
  render();
  if (window.matchMedia(NARROW_SCREEN).matches) byId('card-details').scrollIntoView({ block: 'nearest' });
}

function moveSelection(step) {
  const list = listedCards();
  if (!list.length) return;
  const index = list.findIndex((entry) => cardKey(entry) === view.selected);
  const next = index < 0 ? list[0] : list[Math.min(Math.max(index + step, 0), list.length - 1)];
  selectCard(cardKey(next));
  const row = byId('card-list').querySelector('.row[aria-current="true"]');
  row.focus({ preventScroll: true });
  row.scrollIntoView({ block: 'nearest' });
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
  setText(box.querySelector('.card-origin'), originLine(entry));
  showDraft(entry);
}

function emptyDetails() {
  return el('p', 'note', t(cards().length ? 'cardGone' : 'noCards'));
}

function originLine(entry) {
  const asks = t('asks', { agent: agentName(entry.agent), session: shortName(entry.session) });
  const waits = t('waits', { time: duration(entry.waiting_seconds) });
  return [entry.card.ticket, asks, entry.role, waits, urgencyWord(entry)].filter(Boolean).join(' · ');
}

function detailParts(entry) {
  const { card } = entry;
  return [
    el('h2', '', card.title),
    el('p', 'note card-origin'),
    el('p', 'question', card.question),
    ...stateNotices(entry),
    card.options ? optionList(entry) : null,
    card.kind === 'host-run' ? hostRun(entry) : null,
    fact('undo', card.undo),
    fact('whyNow', card.why_now),
    card.details ? fact('details', el('code', '', card.details)) : null,
    showsWakeNote(entry) ? el('p', 'note', t('nextMessage')) : null,
    actions(entry),
    el('p', 'card-id', t('cardId', { id: entry.id }))
  ];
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
  if (entry.host_command === null) {
    const reason = view.data.host_run_configured ? 'noCommand' : 'noTemplate';
    return el('div', 'host-run', el('pre', '', entry.card.script), el('p', '', t(reason)));
  }
  const copy = button('copy', 'copy', () => copyCommand(entry.host_command, copy), t('copy'));
  return el('div', 'host-run copy-row', el('pre', '', entry.host_command), copy);
}

async function copyCommand(command, copyButton) {
  try {
    await navigator.clipboard.writeText(command);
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
  return [field, button('primary send', 'send', () => sendAnswer(entry))];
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
  send.disabled = !what;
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
  const node = byId('card-status');
  const status = view.status && view.status.card === view.selected ? view.status : null;
  setText(node, status ? status.text : '');
  node.classList.toggle('bad', Boolean(status && status.isError));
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
    el('div', 'note', lookUp(strings.closing, note.reason)),
    el('code', '', note.id))));
}

/* Conveyor */

function workKey(stationId, item) {
  return [stationId, item.file, item.kind, item.title].join('\n');
}

function stationName(id) {
  return lookUp(strings.stations, id);
}

function stateWord(state) {
  return lookUp(strings.states, state);
}

function waitingWord(waiting) {
  return waiting ? lookUp(strings.waiting, waiting, t('waitingOther', { who: waiting })) : '';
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
    el('h2', 'section', stationName(station.id)),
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
  return lookUp(texts, pageLanguage, lookUp(texts, FALLBACK_LANGUAGE, id));
}

function renderAddons() {
  const addons = [...view.data.addons].sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
  renderWhenChanged(byId('addon-rows'), addons, () => addons.map(addonRow));
  renderNotices();
}

function addonRow(addon) {
  const isBuiltIn = addon.source === 'panel';
  const ownTexts = lookUp(strings.builtIn, addon.id, { title: addon.id, what: addon.id });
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
  cell.dataset.label = t(label);
  return cell;
}

function addonSwitch(addon, title) {
  if (!addon.switch) return '';
  const { id, on } = addon.switch;
  const control = button('switch', `switch:${id}`, () => flipSwitch(id, !on),
    el('span', 'switch-track'),
    el('span', '', t(on ? 'on' : 'off')));
  control.setAttribute('role', 'switch');
  control.setAttribute('aria-checked', String(on));
  control.setAttribute('aria-label', title);
  return control;
}

function renderNotices() {
  const { notices } = view.data;
  renderWhenChanged(byId('notice-list'), notices, () => {
    if (!notices.length) return [el('li', 'note', t('noNotices'))];
    return notices.map(noticeRow);
  });
}

function noticeRow(notice) {
  return el('li', 'notice',
    el('div', '', el('strong', '', lookUp(strings.sources, notice.source)), ' · ', el('code', '', notice.file)),
    notice.start ? el('div', 'note', t('startFolder'), ' ', el('code', '', notice.start)) : null,
    el('div', '', lookUp(strings.problems, notice.problem)),
    notice.errors.length ? el('ul', 'note', ...notice.errors.map((error) => el('li', '', error))) : null);
}

/* Header and tabs */

function renderHeader() {
  const { workspace, board, notices } = view.data;
  const waiting = cardsOfGroup('waiting').length;
  const owner = board.stations.find((station) => station.id === 'owner');
  setText(byId('workspace-name'), workspace.name);
  setText(byId('workspace-path'), t('workspacePath', { path: workspace.path }));
  setText(byId('count-inbox'), String(waiting));
  setText(byId('count-conveyor'), t('countOwner', { n: owner ? owner.items.length : 0 }));
  setText(byId('count-addons'), t('countNotices', { n: notices.length }));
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
    byId(`panel-${tab.dataset.tab}`).hidden = !isSelected;
  }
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

/* Keys of the Inbox */

function handleInboxKeys(event) {
  if (view.tab !== 'inbox' || !view.data || event.ctrlKey || event.altKey || event.metaKey) return;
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
  } else if (entry && isAnswerable(entry) && /^[1-4]$/.test(event.key)) {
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
  if (fromAddress) {
    window.history.replaceState(null, '', window.location.pathname);
    sessionStorage.setItem(TOKEN_STORAGE_KEY, fromAddress);
  }
  return sessionStorage.getItem(TOKEN_STORAGE_KEY);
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
  if (data && !isOutdated) {
    view.data = data;
    dropStaleDrafts();
    render();
  }
  pollTimer = setTimeout(poll, isOutdated ? 0 : POLL_INTERVAL_MS);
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
    setText(byId('offline'), '');
    return data;
  } catch {
    setText(byId('offline'), t('offline'));
    return null;
  }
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

// One write at a time; the state is read again after it.
async function write(path, body, onDone) {
  if (view.isSending) return;
  view.isSending = true;
  const code = await post(path, body);
  view.isSending = false;
  view.generation += 1;
  if (code === 'forbidden') {
    showTokenLine();
    return;
  }
  onDone(code);
  poll();
}

function errorText(code) {
  return lookUp(strings.errors, code, t('failed', { code }));
}

function writeForCard(entry, path, body, doneText) {
  if (view.isSending) return;
  const card = cardKey(entry);
  view.status = null;
  renderStatus();
  write(path, body, (code) => {
    view.status = { card, text: code ? errorText(code) : doneText, isError: Boolean(code) };
    renderStatus();
  });
}

function sendAnswer(entry) {
  const content = answerContent(entry);
  if (!content) return;
  const body = { start: entry.start, card: entry.id, card_sha256: entry.sha256, ...content };
  writeForCard(entry, '/api/answer', body, t('sent'));
}

function putOff(entry) {
  writeForCard(entry, '/api/later', { start: entry.start, card: entry.id, later: !entry.later }, t('saved'));
}

function flipSwitch(id, on) {
  if (view.isSending) return;
  const node = byId('switch-status');
  setText(node, '');
  write('/api/switch', { id, on }, (code) => {
    setText(node, code ? errorText(code) : t('saved'));
    node.classList.toggle('bad', Boolean(code));
  });
}

/* Start */

function render() {
  if (!view.data) return;
  renderHeader();
  renderInbox();
  renderConveyor();
  renderAddons();
}

function showTokenLine() {
  view.token = null;
  clearTimeout(pollTimer);
  sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  byId('app').hidden = true;
  byId('no-token').hidden = false;
  setText(byId('offline'), '');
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

function fillPageTexts() {
  document.documentElement.lang = textLanguage;
  document.title = t('title');
  for (const node of document.querySelectorAll('[data-text]')) node.textContent = t(node.dataset.text);
  for (const node of document.querySelectorAll('[data-label]')) node.setAttribute('aria-label', t(node.dataset.label));
}

function start() {
  fillPageTexts();
  showTab(view.tab);
  showThemeChoice();
  for (const tab of tabButtons()) tab.addEventListener('click', () => showTab(tab.dataset.tab));
  byId('tabs').addEventListener('keydown', handleTabKeys);
  byId('themes').addEventListener('click', handleThemeClick);
  document.addEventListener('keydown', handleInboxKeys);
  // A new address from the terminal in the same tab changes the fragment only: no reload happens.
  window.addEventListener('hashchange', connect);
  connect();
}

start();
