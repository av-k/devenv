/* global devenvPanel */
'use strict';

(() => {
  const STRINGS = {
    en: {
      tab: 'Activity',

      limits: 'This tab shows what the sessions sent and what you answered. The panel does not see what a session does in between.',
      asOf: 'As of {time}.',
      groupOpen: 'With open cards',
      groupUnknown: 'Activity unknown',
      unknownWhat: 'Connected, and the panel knows of no open card. It cannot tell whether the session works.',
      hostRuns: 'Asked host runs',
      hostRunWhat: 'Asked only. The panel cannot tell whether the script was started or has ended.',
      askedAt: 'asked at {time}',
      notTakenYet: 'Answer sent, card still open',
      lastClosed: 'Last closed cards',
      more: 'and {n} more',
      since: 'since {time}',
      openRead: 'open cards read: {n}',
      cardsMissing: 'Cards left out of this answer of the panel: {n}.',
      filesOfSession: 'Notices shown about files of this session: {n}.',
      sessionsCut: 'The panel reached its session limit. Some sessions may be missing.',
      sessionsUnread: 'The panel could not read every session.',
      stateCut: 'The answer of the panel was too large: cards or closed cards are left out.',
      openQuestions: 'Open Questions'
    },
    ru: {
      tab: 'Активность',

      limits: 'Здесь видно, что прислали сессии и что вы ответили. Что сессия делает между этим, пульт не видит.',
      asOf: 'Состояние на {time}.',
      groupOpen: 'С открытыми карточками',
      groupUnknown: 'Активность неизвестна',
      unknownWhat: 'Связь есть, об открытых карточках пульт не знает. Работает ли сессия, он сказать не может.',
      hostRuns: 'Просят запустить на хосте',
      hostRunWhat: 'Это только просьба. Запущен ли скрипт и завершился ли он, пульт не знает.',
      askedAt: 'запрошено в {time}',
      notTakenYet: 'Ответ отправлен, карточка ещё открыта',
      lastClosed: 'Последние закрытые карточки',
      more: 'и ещё {n}',
      since: 'с {time}',
      openRead: 'прочитано открытых карточек: {n}',
      cardsMissing: 'Карточек, не вошедших в этот ответ пульта: {n}.',
      filesOfSession: 'Показано замечаний о файлах этой сессии: {n}.',
      sessionsCut: 'Пульт достиг предела числа сессий. Часть сессий может отсутствовать.',
      sessionsUnread: 'Пульт смог прочитать не все сессии.',
      stateCut: 'Ответ пульта оказался слишком большим: часть открытых или закрытых карточек не показана.',
      openQuestions: 'Открыть вопросы'
    }
  };

  const MOST_CARD_LINES = 5; // in each list of cards of one session
  const MOST_CLOSED_LINES = 3; // of one session with open cards
  const HOST_RUN = 'host-run';
  const { agentName, button, clockTime, duration, el, lookUp, renderWhenChanged, shortName } = devenvPanel.ui;

  let panel = null; // set by every render

  function t(key, values) {
    return panel.t(key, values);
  }

  // The tab has no data of its own: all comes from the state that the page already has.
  function render(root, entry, givenPanel) {
    panel = givenPanel;
    const texts = pageTexts(panel.state());
    // The texts are also the signature: a new state with the same texts builds nothing.
    renderWhenChanged(root, texts, () => [
      ...texts.lines.map(({ tone, text }) => el('p', tone, text)),
      groupNode(t('groupOpen'), texts.open.map(blockNode)),
      groupNode(t('groupUnknown'), texts.quiet.map(quietNode), t('unknownWhat')),
      groupNode(t('groupLost'), texts.lost.map(blockNode))
    ]);
  }

  /* What to show, as texts */

  // Each group keeps the order of the state, so that no block jumps. A session with open cards is chosen by its
  // `open_cards`: the answer of the panel can have left its cards out.
  function pageTexts(state) {
    const connected = state.sessions.filter((session) => session.connected);
    const lost = state.sessions.filter((session) => !session.connected);
    return {
      lines: headLines(state),
      open: connected.filter((session) => session.open_cards > 0).map((session) => openTexts(state, session)),
      quiet: connected.filter((session) => !session.open_cards).map((session) => quietTexts(state, session)),
      lost: lost.map((session) => lostTexts(state, session))
    };
  }

  function headLines({ now, sessions, notices }) {
    const isSessionsCut = notices.some(saysSessionsCut);
    const isStateCut = notices.some(saysStateCut);
    return [
      { tone: 'note', text: t('limits') },
      { tone: 'note', text: t('asOf', { time: clockTime(now) }) },
      isSessionsCut ? { tone: 'warn', text: t('sessionsCut') } : null,
      // With sessions cut, "no session is connected" could be false.
      !isSessionsCut && !sessions.length ? emptyLine(isStateCut || notices.some(saysSessionUnread)) : null,
      isStateCut ? { tone: 'warn', text: t('stateCut') } : null
    ].filter(Boolean);
  }

  // For a state without a session. When one may have gone unread, "no session is connected" could be false.
  function emptyLine(isUnsure) {
    return isUnsure ? { tone: 'warn', text: t('sessionsUnread') } : { tone: 'note', text: t('noSessions') };
  }

  function openTexts(state, session) {
    const cards = cardsOf(state, session);
    // Put-off cards go last. The sort keeps the order of the others.
    const asked = cards.filter((entry) => entry.state !== 'sent').sort((a, b) => Number(a.later) - Number(b.later));
    const texts = (entry) => cardTexts(entry, state.now);
    const lists = [
      cardList(t('groupWaiting'), asked.filter((entry) => entry.card.kind !== HOST_RUN).map(texts)),
      cardList(t('hostRuns'), asked.filter((entry) => entry.card.kind === HOST_RUN).map(texts), t('hostRunWhat')),
      cardList(t('notTakenYet'), cards.filter((entry) => entry.state === 'sent').map(texts)),
      closedList(state, session)
    ];
    return { ...blockTexts(state, session, cards), lists: lists.filter(Boolean) };
  }

  // A lost session takes no answer and shows none: only the titles of its cards.
  function lostTexts(state, session) {
    const cards = cardsOf(state, session);
    const titles = cardList('', cards.map((entry) => ({ title: entry.card.title })));
    return { ...blockTexts(state, session, cards), isLost: true, lists: [titles].filter(Boolean) };
  }

  function quietTexts(state, session) {
    const [last] = closedCards(state, session);
    const closed = last ? closedTexts(last) : null;
    return { ...sessionTexts(state, session), closed, files: fileTexts(state, session) };
  }

  function blockTexts(state, session, cards) {
    const missing = session.open_cards - cards.length;
    return {
      ...sessionTexts(state, session),
      link: t(session.connected ? 'connected' : 'markLost'),
      missing: missing > 0 ? t('cardsMissing', { n: missing }) : '',
      files: fileTexts(state, session)
    };
  }

  function sessionTexts({ sessions }, session) {
    const { start, agent, name, role, started, open_cards: openCards } = session;
    // Two starts can have one name, role and minute: the end of the start then tells them apart.
    const isTwin = sessions.some((other) => other !== session && headKey(other) === headKey(session));
    const suffix = isTwin ? start.split('.').pop() : '';
    const since = started ? t('since', { time: clockTime(started) }) : '';
    return {
      start,
      who: [agentName(agent), shortName(name), role, suffix].filter(Boolean).join(' · '),
      since: [since, t('openRead', { n: openCards })].filter(Boolean).join(' · ')
    };
  }

  // What a head says of a session, without its count. The page shows the start to the minute.
  function headKey({ agent, name, role, started }) {
    return JSON.stringify([agent, shortName(name), role, started.slice(0, 16)]);
  }

  // Null for a list without a line.
  function cardList(title, lines, note = '') {
    if (!lines.length) return null;
    const rest = lines.length - MOST_CARD_LINES;
    return { title, note, lines: lines.slice(0, MOST_CARD_LINES), more: rest > 0 ? t('more', { n: rest }) : '' };
  }

  function cardTexts(entry, now) {
    const { card, state } = entry;
    // A sent card waits for its session and not for the owner.
    const isSent = state === 'sent';
    const isHostRun = card.kind === HOST_RUN;
    return {
      title: card.title,
      ticket: card.ticket,
      urgency: isSent ? '' : t(card.blocking ? 'blocking' : 'canWait'),
      isBlocking: card.blocking,
      time: timeText(entry, now),
      asked: isHostRun ? t('askedAt', { time: clockTime(card.created) }) : '',
      later: !isSent && entry.later ? t('markLater') : '',
      script: isHostRun ? card.script : '',
      warning: warningOf(entry)
    };
  }

  // A card that is dated after the state has no wait to show: the session wrote the date.
  function timeText({ state, answer, card, waiting_seconds: waitingSeconds }, now) {
    if (state === 'sent') return t('sentAt', { time: clockTime(answer.answered) });
    return Date.parse(card.created) > Date.parse(now) ? '' : t('waits', { time: duration(waitingSeconds) });
  }

  function warningOf({ state, card }) {
    if (state === 'changed') return t('changed');
    return state === 'open' && card.kind === 'stop' ? t('stop') : '';
  }

  // The latest that the state holds: it can hold none of a session that has closed cards.
  function closedList(state, session) {
    const lines = closedCards(state, session).slice(0, MOST_CLOSED_LINES).map(closedTexts);
    return lines.length ? { title: t('lastClosed'), lines, isClosed: true } : null;
  }

  function closedTexts({ closed, reason, id }) {
    return { time: clockTime(closed), reason: lookUp(panel.table('closing'), reason), id };
  }

  function fileTexts({ notices }, { start }) {
    const count = notices.filter((notice) => notice.start === start).length;
    return count ? { start, text: t('filesOfSession', { n: count }) } : null;
  }

  /* What the state holds */

  // Two starts can have one name, so cards, closed cards and notices are joined to a session by its start.
  function cardsOf({ cards }, { start }) {
    return cards.filter((entry) => entry.start === start).sort(byUrgency);
  }

  // The order of the Questions tab.
  function byUrgency(a, b) {
    return Number(b.card.blocking) - Number(a.card.blocking) ||
      b.waiting_seconds - a.waiting_seconds ||
      a.id.localeCompare(b.id);
  }

  // Newest first, as in the state.
  function closedCards({ recent }, { start }) {
    return recent.filter((note) => note.start === start);
  }

  function saysSessionsCut({ start, file, problem }) {
    return start === '' && file === 'sessions' && (problem === 'too-many' || problem === 'cut');
  }

  // A `session` file that the panel refused, or the mark of notices that are left out: one of those could be such.
  function saysSessionUnread({ source, start, file }) {
    return source === 'session' && (start ? file === 'session' : file === 'notices');
  }

  // The answer of the panel had no room for cards or closed cards. It marks that with a notice of the source
  // `session`, or with the file `.`. Sessions are cut only after those, and their mark can be the one that is left. A
  // unit over its own size limit also says `cut`, with its folder as the file: no card is left out then.
  function saysStateCut({ source, start, file, problem }) {
    return start === '' && problem === 'cut' && (source === 'session' || file === '.');
  }

  /* The nodes */

  // A group without a session has no title.
  function groupNode(title, parts, note = '') {
    if (!parts.length) return null;
    return el('div', 'group', el('h2', 'section', title), note ? el('p', 'note', note) : null, ...parts);
  }

  function blockNode({ start, who, link, since, isLost, lists, missing, files }) {
    const head = joined([el('strong', '', who), el('span', '', link), el('span', 'note', since)]);
    const questions = () => panel.openTab('inbox');
    return el('div', isLost ? 'box block note' : 'box block',
      el('div', 'head', ...head),
      ...lists.map(listNode),
      missing ? el('p', 'warn', missing) : null,
      files ? filesNode(files) : null,
      isLost ? null : button('', `questions:${start}`, questions, t('openQuestions')));
  }

  function listNode({ title, note, lines, more, isClosed }) {
    return el('div', 'list',
      title ? el('h3', '', title) : null,
      note ? el('p', 'note', note) : null,
      el('ul', isClosed ? 'plain-list note' : 'plain-list', ...lines.map(isClosed ? closedNode : cardNode)),
      more ? el('div', 'note', more) : null);
  }

  // A put-off card is muted as a whole, so its marks have no colour of their own.
  function cardNode({ title, ticket, urgency, isBlocking, time, asked, later, script, warning }) {
    const mark = urgency ? el('span', isBlocking && !later ? 'mark-blocking' : '', urgency) : null;
    const facts = joined([ticket, mark, time, asked, later]);
    return el('li', later ? 'note' : '',
      el('strong', '', title),
      facts.length ? el('div', 'note', ...facts) : null,
      script ? el('div', '', el('code', '', script)) : null,
      warning ? el('div', later ? '' : 'bad', warning) : null);
  }

  function closedNode(line) {
    return el('li', '', ...closedParts(line));
  }

  function closedParts({ time, reason, id }) {
    return joined([time, reason, el('code', '', id)]);
  }

  function quietNode({ who, since, closed, files }) {
    const last = closed ? el('span', 'note', `${t('lastClosed')}: `, ...closedParts(closed)) : null;
    return el('div', 'quiet',
      el('div', '', ...joined([el('strong', '', who), el('span', 'note', since), last])),
      files ? filesNode(files) : null);
  }

  function filesNode({ start, text }) {
    const show = () => panel.openTab('addons', 'notices');
    return el('p', 'note', text, ' ', button('link', `notices:${start}`, show, t('showNotices')));
  }

  function joined(parts) {
    return parts.filter(Boolean).flatMap((part, index) => index ? [' · ', part] : [part]);
  }

  devenvPanel.registerTab({ id: 'activity', strings: STRINGS, render });
})();
