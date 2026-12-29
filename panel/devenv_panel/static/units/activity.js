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
      hostRunWhat: 'The panel knows only of a run that was started with the command of the card. The exit code is that of the command. It does not prove what the script did.',
      hostRunOld: 'Asked only. The panel cannot tell whether the script was started or has ended.',
      runNone: 'No start is recorded. A run with another command is not seen here.',
      runNoCommand: 'No start is recorded. The card shows no command: no command template is set.',
      runPlain: 'No start is recorded. The command of this card has no recorder.',
      runStarted: 'start recorded at {time}, no end yet',
      runNoEnd: 'start recorded at {time}, the end was not recorded. The panel cannot tell whether the command still runs.',
      runEnded: 'start recorded at {started}, end recorded at {ended} with exit code {code}',
      runUnusable: 'The record of the run cannot be read.',
      runNotRead: 'The panel did not look for a record of this run: there are too many cards for one read.',
      runNumber: 'run {n}',
      runOtherCard: 'The command of this run was copied from another version of the card.',
      runLast: 'last recorded run of this card id',
      askedAt: 'asked at {time}',
      notTakenYet: 'Answer sent, card still open',
      lastClosed: 'Last closed cards',
      more: 'and {n} more',
      openRead: 'open cards read: {n}',
      cardsMissing: 'Cards left out of this answer of the panel: {n}.',
      filesOfSession: 'Notices shown about files of this session: {n}.',
      stateCut: 'The answer of the panel was too large: cards or closed cards are left out.',
      openQuestions: 'Open Questions',

      ghLost: 'The permission is still there: the container can live on without its terminal. Turn it off here, or press “Remove”.',

      lostWhat: '“Remove” takes the cards of a session off the panel. The card files move to an archive on the host: nothing is deleted. An agent that still waits for an answer gets none.',
      clear: 'Remove',
      clearAll: 'Remove all'
    },
    ru: {
      tab: 'Активность',

      limits: 'Здесь видно, что прислали сессии и что вы ответили. Что сессия делает между этим, пульт не видит.',
      asOf: 'Состояние на {time}.',
      groupOpen: 'С открытыми карточками',
      groupUnknown: 'Активность неизвестна',
      unknownWhat: 'Связь есть, об открытых карточках пульт не знает. Работает ли сессия, он сказать не может.',
      hostRuns: 'Просят запустить на хосте',
      hostRunWhat: 'Пульт знает только о запуске командой с карточки. Код выхода — это код команды. Он не доказывает, что сделал скрипт.',
      hostRunOld: 'Это только просьба. Запущен ли скрипт и завершился ли он, пульт не знает.',
      runNone: 'Начало запуска не записано. Запуск другой командой здесь не виден.',
      runNoCommand: 'Начало запуска не записано. Команды на карточке нет: шаблон команды не задан.',
      runPlain: 'Начало запуска не записано. В команде этой карточки нет программы записи.',
      runStarted: 'начало записано в {time}, конца ещё нет',
      runNoEnd: 'начало записано в {time}, конец не записан. Выполняется ли команда ещё, пульт не знает.',
      runEnded: 'начало записано в {started}, конец записан в {ended} с кодом выхода {code}',
      runUnusable: 'Запись о запуске не читается.',
      runNotRead: 'Пульт не искал запись об этом запуске: карточек слишком много для одного чтения.',
      runNumber: 'запуск {n}',
      runOtherCard: 'Команда этого запуска была скопирована с другой версии карточки.',
      runLast: 'последний записанный запуск с этим id карточки',
      askedAt: 'запрошено в {time}',
      notTakenYet: 'Ответ отправлен, карточка ещё открыта',
      lastClosed: 'Последние закрытые карточки',
      more: 'и ещё {n}',
      openRead: 'прочитано открытых карточек: {n}',
      cardsMissing: 'Карточек, не вошедших в этот ответ пульта: {n}.',
      filesOfSession: 'Показано замечаний о файлах этой сессии: {n}.',
      stateCut: 'Ответ пульта оказался слишком большим: часть открытых или закрытых карточек не показана.',
      openQuestions: 'Открыть вопросы',

      ghLost: 'Разрешение ещё действует: контейнер может работать и без своего терминала. Отключите разрешение здесь или нажмите «Убрать».',

      lostWhat: '«Убрать» снимает карточки сессии с пульта. Файлы карточек переносятся в архив на хосте: ничего не удаляется. Агент, который ещё ждёт ответа, его не получит.',
      clear: 'Убрать',
      clearAll: 'Убрать все'
    }
  };

  const MOST_CARD_LINES = 5; // in each list of cards of one session
  const MOST_CLOSED_LINES = 3; // of one session with open cards
  const HOST_RUN = 'host-run';
  const CLEAR_ALL = 'clear-all';
  const {
    button, clockTime, duration, el, hasGhSwitch, lookUp, renderWhenChanged, resultNode, saysStateCut, sessionHead,
    sessionListLines, sessionWrites, switchButton
  } = devenvPanel.ui;
  const writes = sessionWrites();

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
      lostGroupNode(texts.lost, texts.clearAllResult)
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
      lost: lost.map((session) => lostTexts(state, session)),
      clearAllResult: writes.resultText(panel, CLEAR_ALL)
    };
  }

  function headLines({ now, sessions, notices }) {
    return [
      { tone: 'note', text: t('limits') },
      { tone: 'note', text: t('asOf', { time: clockTime(now) }) },
      ...sessionListLines(notices, !sessions.length),
      notices.some(saysStateCut) ? { tone: 'warn', text: t('stateCut') } : null
    ].filter(Boolean);
  }

  function openTexts(state, session) {
    const cards = cardsOf(state, session);
    // Put-off cards go last. The sort keeps the order of the others.
    const asked = cards.filter((entry) => entry.state !== 'sent').sort((a, b) => Number(a.later) - Number(b.later));
    const hostRuns = asked.filter((entry) => entry.card.kind === HOST_RUN);
    const hasNoRecords = hostRuns.every((entry) => entry.run === undefined);
    const texts = (entry) => cardTexts(state, entry);
    const lists = [
      cardList(t('groupWaiting'), asked.filter((entry) => entry.card.kind !== HOST_RUN).map(texts)),
      cardList(t('hostRuns'), hostRuns.map(texts), t(hasNoRecords ? 'hostRunOld' : 'hostRunWhat')),
      cardList(t('notTakenYet'), cards.filter((entry) => entry.state === 'sent').map(texts)),
      closedList(state, session)
    ];
    return { ...blockTexts(state, session, cards), lists: lists.filter(Boolean) };
  }

  // A lost session takes no answer and shows none: only the titles of its cards, and what was recorded of a run.
  function lostTexts(state, session) {
    const cards = cardsOf(state, session);
    const titles = cardList('', cards.map((entry) => ({ title: entry.card.title, run: runTexts(state, entry) })));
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
    const { start, open_cards: openCards } = session;
    const { who, since } = sessionHead(sessions, session);
    return {
      start,
      who,
      since: [since, t('openRead', { n: openCards })].filter(Boolean).join(' · '),
      gh: ghTexts(session),
      // Also of a session that was lost a moment ago, or is connected again.
      results: [ghKey(start), clearKey(start)].map((key) => writes.resultText(panel, key)).filter(Boolean)
    };
  }

  // Null for a session without the switch.
  function ghTexts(session) {
    const { connected, gh_auto: isOn } = session;
    if (!hasGhSwitch(session)) return null;
    return { isOn, isLost: !connected, what: t(connected ? 'ghWhat' : 'ghLost') };
  }

  function ghKey(start) {
    return `gh:${start}`;
  }

  function clearKey(start) {
    return `clear:${start}`;
  }

  // Null for a list without a line.
  function cardList(title, lines, note = '') {
    if (!lines.length) return null;
    const rest = lines.length - MOST_CARD_LINES;
    return { title, note, lines: lines.slice(0, MOST_CARD_LINES), more: rest > 0 ? t('more', { n: rest }) : '' };
  }

  function cardTexts(state, entry) {
    const { card, state: cardState } = entry;
    // A sent card waits for its session and not for the owner.
    const isSent = cardState === 'sent';
    const isHostRun = card.kind === HOST_RUN;
    return {
      title: card.title,
      ticket: card.ticket,
      urgency: isSent ? '' : t(card.blocking ? 'blocking' : 'canWait'),
      isBlocking: card.blocking,
      time: timeText(entry, state.now),
      asked: isHostRun ? t('askedAt', { time: clockTime(card.created) }) : '',
      later: !isSent && entry.later ? t('markLater') : '',
      script: isHostRun ? card.script : '',
      run: runTexts(state, entry),
      warning: warningOf(entry)
    };
  }

  // Null for a card of another kind, and from an older panel: it records no run and gives no `run`.
  function runTexts(state, entry) {
    if (entry.card.kind !== HOST_RUN || entry.run === undefined) return null;
    if (entry.run === null) return { text: noRunText(state, entry), tone: '' };
    const other = entry.run.same_card === false ? t('runOtherCard') : '';
    return { ...recordTexts(entry.run), other };
  }

  function noRunText({ host_run_configured: isConfigured }, { host_command_recorded: isRecorded }) {
    if (!isConfigured) return t('runNoCommand');
    return t(isRecorded ? 'runNone' : 'runPlain');
  }

  // No tone says that all is well: the exit code is only what the command returned.
  function recordTexts(record) {
    const { state, run: number, exit } = record;
    const isBad = state === 'ended' ? exit !== 0 : state !== 'started' && state !== 'not-read';
    const text = [number > 1 ? t('runNumber', { n: number }) : '', recordStatus(record)].filter(Boolean).join(' · ');
    return { text, tone: isBad ? 'warn' : '' };
  }

  function recordStatus({ state, started, ended, exit }) {
    if (state === 'started') return t('runStarted', { time: clockTime(started) });
    if (state === 'no-end') return t('runNoEnd', { time: clockTime(started) });
    if (state === 'ended') return t('runEnded', { started: clockTime(started), ended: clockTime(ended), code: exit });
    return t(state === 'not-read' ? 'runNotRead' : 'runUnusable');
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

  function closedTexts({ closed, reason, id, run }) {
    const texts = { time: clockTime(closed), reason: lookUp(panel.table('closing'), reason), id };
    return { ...texts, run: run ? closedRunTexts(run) : null };
  }

  // The card is gone, so the panel cannot tell for which version of it the run was.
  function closedRunTexts(record) {
    const { text, tone } = recordTexts(record);
    return { title: record.title, script: record.script, text: `${t('runLast')} · ${text}`, tone };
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

  /* What the owner changes */

  function sendGhSwitch(start, on) {
    writes.send(panel, ghKey(start), '/api/gh-auto', { start, on });
  }

  // Only the sessions that the owner sees: one that is lost a moment later is not taken along.
  function sendClear(key, starts) {
    writes.send(panel, key, '/api/clear', { starts }, ({ not_cleared: notCleared }) => {
      for (const { start, error } of notCleared) writes.set(clearKey(start), error);
    });
  }

  /* The nodes */

  // A group without a session has no title.
  function groupNode(title, parts, note = '') {
    if (!parts.length) return null;
    return el('div', 'group', el('h2', 'section', title), note ? el('p', 'note', note) : null, ...parts);
  }

  function lostGroupNode(sessions, result) {
    const starts = sessions.map(({ start }) => start);
    return groupNode(t('groupLost'), sessions.length ? [
      el('div', 'clear-all', button('', CLEAR_ALL, () => sendClear(CLEAR_ALL, starts), t('clearAll'))),
      result ? resultNode(result) : null,
      ...sessions.map(blockNode)
    ] : [], t('lostWhat'));
  }

  function ghNode(start, { isOn, isLost, what }) {
    const control = switchButton(ghKey(start), isOn, () => sendGhSwitch(start, !isOn), t('ghSwitch'));
    // At a lost session the switch goes away with the permission.
    if (isLost) control.dataset.focusNext = clearKey(start);
    return el('div', 'gh', control, el('p', 'note', what));
  }

  function blockNode({ start, who, link, since, isLost, lists, missing, files, gh, results }) {
    const head = joined([el('strong', '', who), el('span', '', link), el('span', 'note', since)]);
    const questions = () => panel.openTab('inbox');
    return el('div', isLost ? 'box block note' : 'box block',
      el('div', 'head', ...head),
      gh ? ghNode(start, gh) : null,
      ...lists.map(listNode),
      missing ? el('p', 'warn', missing) : null,
      files ? filesNode(files) : null,
      ...results.map(resultNode),
      isLost
        ? button('', clearKey(start), () => sendClear(clearKey(start), [start]), t('clear'))
        : button('', `questions:${start}`, questions, t('openQuestions')));
  }

  function listNode({ title, note, lines, more, isClosed }) {
    return el('div', 'list',
      title ? el('h3', '', title) : null,
      note ? el('p', 'note', note) : null,
      el('ul', isClosed ? 'plain-list note' : 'plain-list', ...lines.map(isClosed ? closedNode : cardNode)),
      more ? el('div', 'note', more) : null);
  }

  // A put-off card is muted as a whole, so its marks have no colour of their own.
  function cardNode({ title, ticket, urgency, isBlocking, time, asked, later, script, run, warning }) {
    const mark = urgency ? el('span', isBlocking && !later ? 'mark-blocking' : '', urgency) : null;
    const facts = joined([ticket, mark, time, asked, later]);
    return el('li', later ? 'note' : '',
      el('strong', '', title),
      facts.length ? el('div', 'note', ...facts) : null,
      script ? el('div', '', el('code', '', script)) : null,
      run ? runNode(run, later) : null,
      warning ? el('div', later ? '' : 'bad', warning) : null);
  }

  // A closed card has a title and a script here when its record holds them.
  function runNode({ title, script, text, tone, other }, isPutOff) {
    return el('div', 'run',
      title ? el('div', '', ...joined([title, el('code', '', script)])) : null,
      el('div', isPutOff ? '' : tone, text),
      other ? el('div', '', other) : null);
  }

  function closedNode(line) {
    return el('li', '', ...closedParts(line), line.run ? runNode(line.run) : null);
  }

  function closedParts({ time, reason, id }) {
    return joined([time, reason, el('code', '', id)]);
  }

  function quietNode({ start, who, since, closed, files, gh, results }) {
    const last = closed ? el('span', 'note', `${t('lastClosed')}: `, ...closedParts(closed)) : null;
    return el('div', 'quiet',
      el('div', '', ...joined([el('strong', '', who), el('span', 'note', since), last])),
      closed?.run ? el('div', 'note', runNode(closed.run)) : null,
      files ? filesNode(files) : null,
      gh ? ghNode(start, gh) : null,
      ...results.map(resultNode));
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
