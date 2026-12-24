/* global devenvPanel */
'use strict';

(() => {
  const STRINGS = {
    en: {
      tab: 'Add-ons',
      countNotices: 'notices: {n}',

      addonName: 'Name',
      addonWhat: 'What it does',
      addonAgents: 'Agents',
      addonConfigured: 'Configured',
      byWorkspace: 'described by the workspace',
      noDescription: 'no description',
      goneWhat: 'The description of this add-on is gone, but a switch is still stored for it and its tool can still read it. Choose “By default” to remove it.',
      on: 'on',
      off: 'off',
      positionDefault: 'By default',
      positionOn: 'On',
      positionOff: 'Off',
      notRead: 'not read',
      unreadWhat: 'The add-ons could not be read now. A switch is stored for this id, and its tool can still read it. “By default” removes it.',
      descriptionChanged: 'The description changed after you set this. Choose the position again to confirm it.',
      switchGone: 'The description offers no switch now. “By default” removes the stored value.',
      reportedBy: 'Reported by the sessions',
      noReports: 'No session has reported yet.',
      reportsLeftOut: 'Not all reports could be read: there are too many sessions or reports.',
      notReported: 'No report from: {names}',
      andMore: 'and {n} more',
      switchesOnHost: 'The switches are kept on the host: agents can read them but cannot change them.',
      notices: 'Notices',
      noNotices: 'No notices.',
      startFolder: 'Start folder:',

      sources: {
        session: 'Session',
        workspace: 'Workspace'
      },
      reportStates: {
        ok: '✓ ok',
        warn: '! warning',
        fail: '✗ failed',
        running: '… running'
      },
      problems: {
        'symbolic-link': 'It is a symbolic link: not read.',
        'not-a-regular-file': 'It is not a regular file: not read.',
        'more-than-one-link': 'The file has more than one hard link: not read.',
        'too-large': 'The file is too large: not read.',
        'bad-json': 'The file is not valid JSON.',
        invalid: 'The file does not pass the checks.',
        'bad-name': 'The file name is not allowed.',
        'too-many': 'There are too many files: the rest is not read.',
        unreadable: 'The file cannot be read.',
        'reserved-id': 'This id belongs to the panel: the description is not used.',
        'newer-format': 'The file has a newer format than this panel knows: not used.',
        cut: 'The answer of the panel was too large: some cards are left out.'
      },
      builtIn: {
        inbox: {
          title: 'Questions on the panel',
          what: 'Agents send their questions here as cards. When it is off, they ask in the terminal.'
        }
      }
    },
    ru: {
      tab: 'Надстройки',
      countNotices: 'замечаний: {n}',

      addonName: 'Название',
      addonWhat: 'Что делает',
      addonAgents: 'Агенты',
      addonConfigured: 'Настроено',
      byWorkspace: 'описано рабочей папкой',
      noDescription: 'нет описания',
      goneWhat: 'Описания этой надстройки больше нет, но переключатель для неё ещё сохранён, и её инструмент по-прежнему может его читать. Чтобы убрать его, выберите «По умолчанию».',
      on: 'вкл',
      off: 'выкл',
      positionDefault: 'По умолчанию',
      positionOn: 'Вкл',
      positionOff: 'Выкл',
      notRead: 'не прочитано',
      unreadWhat: 'Надстройки сейчас не прочитаны. Для этого идентификатора сохранён переключатель, и инструмент по-прежнему может его читать. «По умолчанию» убирает его.',
      descriptionChanged: 'Описание изменилось после того, как вы это задали. Выберите положение ещё раз, чтобы подтвердить.',
      switchGone: 'Переключателя в описании сейчас нет. «По умолчанию» убирает сохранённое значение.',
      reportedBy: 'Сообщают сессии',
      noReports: 'Ни одна сессия ещё не сообщала.',
      reportsLeftOut: 'Не все сообщения удалось прочитать: слишком много сессий или сообщений.',
      notReported: 'Нет отчёта: {names}',
      andMore: 'и ещё {n}',
      switchesOnHost: 'Переключатели хранятся на хосте: агенты их читают, но изменить не могут.',
      notices: 'Замечания',
      noNotices: 'Замечаний нет.',
      startFolder: 'Папка запуска:',

      sources: {
        session: 'Сессия',
        workspace: 'Рабочая папка'
      },
      reportStates: {
        ok: '✓ в порядке',
        warn: '! предупреждение',
        fail: '✗ ошибка',
        running: '… выполняется'
      },
      problems: {
        'symbolic-link': 'Это символическая ссылка: не читается.',
        'not-a-regular-file': 'Это не обычный файл: не читается.',
        'more-than-one-link': 'У файла больше одной жёсткой ссылки: не читается.',
        'too-large': 'Файл слишком большой: не читается.',
        'bad-json': 'Файл — не правильный JSON.',
        invalid: 'Файл не проходит проверки.',
        'bad-name': 'Такое имя файла не разрешено.',
        'too-many': 'Файлов слишком много: остальные не читаются.',
        unreadable: 'Файл не удаётся прочитать.',
        'reserved-id': 'Этот идентификатор занят пультом: описание не используется.',
        'newer-format': 'Формат файла новее, чем знает этот пульт: файл не используется.',
        cut: 'Ответ пульта оказался слишком большим: часть карточек не показана.'
      },
      builtIn: {
        inbox: {
          title: 'Вопросы на пульт',
          what: 'Агенты присылают сюда вопросы карточками. Когда выключено, спрашивают в терминале.'
        }
      }
    }
  };

  const FALLBACK_LANGUAGE = 'en';
  // A state without a colour here, `running`, is told by its sign and word alone.
  const REPORT_CLASSES = { ok: 'ok', warn: 'warn', fail: 'bad' };
  // The rows of a stored switch without a description here, by their source: `unread` is made by this page.
  const BARE_ROWS = {
    stored: { badge: 'noDescription', what: 'goneWhat' },
    unread: { badge: 'notRead', what: 'unreadWhat' }
  };
  const LAST_ORDER = 9999;
  const MOST_NAMED_SESSIONS = 10;
  const {
    agentName, button, clockTime, el, goTo, lookUp, renderWhenChanged, setText, shortName, showStatus, switchButton
  } = devenvPanel.ui;

  let panel = null; // set by every render
  let nodes = null; // the nodes that stay, made by the first render
  let writeResult = null; // the error code of the last click on a switch, '' when it was saved

  function t(key, values) {
    return panel.t(key, values);
  }

  function countNotices(entry, { t: text, state }) {
    return text('countNotices', { n: state().notices.length });
  }

  function render(root, entry, givenPanel) {
    panel = givenPanel;
    if (!nodes) nodes = addNodes(root);
    showStaticTexts();
    const known = (entry && entry.data) || addonsFromSwitches();
    const addons = known.map(withCurrentSwitch).map(withConnections)
      .sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
    // The rows are built from `addons` alone, so it is also their signature: switches and reports included.
    renderWhenChanged(nodes.rows, addons, () => addons.map(addonRow));
    showStatus(nodes.status, writeResultText(), Boolean(writeResult));
    showNotices();
  }

  // Without the data of the tab, the owner can still turn the inbox off and remove every other stored value.
  function addonsFromSwitches() {
    const { switches } = panel.state();
    const others = Object.keys(switches).filter((id) => id !== 'inbox');
    const inbox = bareAddon('inbox', 'panel', 0, switches.inbox);
    return [inbox, ...others.map((id) => bareAddon(id, 'unread', LAST_ORDER, switches[id]))];
  }

  function bareAddon(id, source, order, on) {
    const stored = { id, on, changed: false, digest: null };
    return { id, source, title: {}, what: {}, configured: {}, agents: [], order, switch: stored, warnings: [] };
  }

  // The data of this tab can be one read older than the switches of the state. A switch of the workspace that has no
  // value there is "by default", null; only the panel's own row falls back to the value of its entry.
  function withCurrentSwitch(addon) {
    if (!addon.switch) return addon;
    const fallback = addon.source === 'panel' ? addon.switch.on : null;
    const on = lookUp(panel.state().switches, addon.switch.id, fallback);
    return { ...addon, switch: { ...addon.switch, on } };
  }

  function withConnections(addon) {
    if (!addon.status) return addon;
    const connected = new Set(panel.state().sessions.filter((session) => session.connected).map(({ start }) => start));
    return { ...addon, status: addon.status.map((report) => ({ ...report, isLost: !connected.has(report.start) })) };
  }

  function addNodes(root) {
    const head = el('thead');
    const rows = el('tbody');
    const table = el('table', 'addons', head, rows);
    const status = el('p', 'status');
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    const explanation = el('p', 'note');
    const noticesTitle = el('h2', 'section');
    noticesTitle.tabIndex = -1;
    const notices = el('ul', 'plain-list');
    root.append(table, status, explanation, noticesTitle, notices);
    return { head, rows, status, explanation, noticesTitle, notices };
  }

  function showStaticTexts() {
    renderWhenChanged(nodes.head, null, () => [el('tr', '',
      headerCell(t('addonName')), headerCell(t('addonWhat')),
      headerCell(t('addonAgents')), headerCell(t('addonConfigured')))]);
    setText(nodes.explanation, t('switchesOnHost'));
    setText(nodes.noticesTitle, t('notices'));
  }

  function headerCell(text) {
    const cell = el('th', '', text);
    cell.setAttribute('scope', 'col');
    return cell;
  }

  function writeResultText() {
    if (writeResult === null) return '';
    return writeResult ? lookUp(panel.table('errors'), writeResult, t('failed', { code: writeResult })) : t('saved');
  }

  // A text of a workspace description: the page's language, then English, then the id.
  function addonText(texts, id) {
    return lookUp(texts, panel.language(), lookUp(texts, FALLBACK_LANGUAGE, id));
  }

  // "<session name>.<time>.<8 hex digits>" -> the session name, short as in the inbox
  function sessionOfStart(start) {
    return shortName(start.split('.').slice(0, -2).join('.'));
  }

  function addonRow(addon) {
    const isBuiltIn = addon.source === 'panel';
    const bare = lookUp(BARE_ROWS, addon.source, null);
    const ownTexts = lookUp(panel.table('builtIn'), addon.id, { title: addon.id, what: addon.id });
    const title = isBuiltIn ? ownTexts.title : addonText(addon.title, addon.id);
    const configured = isBuiltIn ? [addonSwitch(addon, title)] : workspaceSetting(addon, title);
    const agents = addon.agents.map((agent) => el('span', 'badge', agentName(agent)));
    return el('tr', '',
      el('td', 'addon-name',
        el('strong', '', bare ? el('code', '', title) : title),
        isBuiltIn ? null : el('span', 'badge', t(bare ? bare.badge : 'byWorkspace')),
        ...addon.warnings.map((warning) => el('span', 'warn small', `! ${warning}`))),
      labelledCell('addonWhat', whatItDoes(addon, ownTexts), reportList(addon)),
      labelledCell('addonAgents', agents.length ? el('span', 'chips', ...agents) : null),
      labelledCell('addonConfigured', ...configured));
  }

  function whatItDoes(addon, ownTexts) {
    if (addon.source === 'panel') return ownTexts.what;
    const bare = lookUp(BARE_ROWS, addon.source, null);
    return bare ? t(bare.what) : addonText(addon.what, addon.id);
  }

  // The label shows on a narrow screen, where the table has no header row. An empty cell has none.
  function labelledCell(label, ...content) {
    const cell = el('td', '', ...content);
    if (content.some(Boolean)) cell.dataset.columnLabel = t(label);
    return cell;
  }

  function addonSwitch(addon, title) {
    if (!addon.switch) return '';
    const { id, on } = addon.switch;
    const flip = () => sendSwitch(switchKey(id), { id, on: !on });
    const control = switchButton(switchKey(id), on, flip, t(on ? 'on' : 'off'));
    control.setAttribute('aria-label', title);
    return control;
  }

  // The words of the description stay under a switch. Without words, the id stands in only where there is no switch.
  function workspaceSetting(addon, title) {
    if (!addon.switch) return [addonText(addon.configured, addon.id)];
    const hasWords = Object.keys(addon.configured).length > 0;
    return [
      positionChoice(addon.switch, title),
      switchWarning(addon),
      hasWords ? el('div', 'note', addonText(addon.configured, addon.id)) : null
    ];
  }

  // What the description has to say about a stored value. A bare row says it in its own text, and "by default"
  // stores nothing.
  function switchWarning({ source, switch: { on, changed, digest } }) {
    if (on === null || lookUp(BARE_ROWS, source, null)) return null;
    if (digest === null) return el('p', 'warn small', `! ${t('switchGone')}`);
    return changed ? el('p', 'warn small', `! ${t('descriptionChanged')}`) : null;
  }

  function positionChoice(stored, title) {
    const group = el('div', 'choice-group',
      positionButton(stored, null, t('positionDefault')),
      positionButton(stored, true, t('positionOn')),
      positionButton(stored, false, t('positionOff')));
    group.setAttribute('role', 'group');
    group.setAttribute('aria-label', title);
    return group;
  }

  // "On" and "Off" name the description that the owner saw (`digest`). Without one, only "By default" can be set.
  function positionButton({ id, on: chosen, changed, digest }, on, label) {
    const isLocked = on !== null && digest === null;
    const isChosen = on === chosen;
    // A click on the chosen position confirms a changed description, else it does nothing.
    const isSent = !isChosen || (changed && on !== null);
    const body = on === null ? { id, on } : { id, on, seen: digest };
    // A locked button has a key of its own: the end of a write that started on the open one must not enable it.
    const focusKey = `${switchKey(id)}:${on}${isLocked ? ':locked' : ''}`;
    const control = button('', focusKey, () => { if (isSent) sendSwitch(focusKey, body); }, label);
    control.disabled = isLocked;
    control.setAttribute('aria-pressed', String(isChosen));
    return control;
  }

  function switchKey(id) {
    return `switch:${id}`;
  }

  function sendSwitch(focusKey, body) {
    writeResult = null;
    panel.write(focusKey, '/api/switch', body, (code) => { writeResult = code; });
  }

  /* Reports of the sessions: what a session says about a tool. A summary is its own text. */

  // With reports left out, an empty list does not mean that no session has reported.
  function reportList({ status: reports, not_reported: silent, reports_left_out: isCut }) {
    if (!reports) return null;
    const none = isCut ? null : el('div', 'note', t('noReports'));
    return el('div', 'reports',
      el('h3', '', t('reportedBy')),
      reports.length ? el('ul', 'plain-list', ...reports.map(reportItem)) : none,
      isCut ? el('div', 'warn', `! ${t('reportsLeftOut')}`) : null,
      notReportedLine(silent));
  }

  // The panel names these sessions in the read that takes the reports: the session list of the page can be newer.
  // An older panel sends no list.
  function notReportedLine(starts) {
    if (!starts || !starts.length) return null;
    const names = starts.slice(0, MOST_NAMED_SESSIONS).map(sessionOfStart).join(', ');
    const more = starts.length - MOST_NAMED_SESSIONS;
    return el('div', 'note', t('notReported', { names }), more > 0 ? ` ${t('andMore', { n: more })}` : null);
  }

  // The marks of the panel stand in the first line. The text of the session stands apart, as a quote, so that it
  // cannot read as one of those marks.
  function reportItem({ start, state, summary, reported, isLost }) {
    const marks = [
      el('span', lookUp(REPORT_CLASSES, state, ''), lookUp(panel.table('reportStates'), state)),
      el('span', '', sessionOfStart(start)),
      el('span', 'note', clockTime(reported)),
      isLost ? el('span', 'bad', t('markLost')) : null
    ].filter(Boolean);
    return el('li', '',
      el('div', '', ...marks.flatMap((mark, index) => index ? [' · ', mark] : [mark])),
      summary ? el('blockquote', '', summary) : null);
  }

  /* Notices */

  function showNotices() {
    const { notices } = panel.state();
    renderWhenChanged(nodes.notices, notices, () => {
      if (!notices.length) return [el('li', 'note', t('noNotices'))];
      return notices.map(noticeRow);
    });
  }

  function noticeRow(notice) {
    return el('li', 'notice',
      el('div', '', el('strong', '', noticeSource(notice)), ' · ', el('code', '', notice.file)),
      notice.start ? el('div', 'note', t('startFolder'), ' ', el('code', '', notice.start)) : null,
      el('div', '', lookUp(panel.table('problems'), notice.problem)),
      notice.errors.length ? el('ul', 'note', ...notice.errors.map((error) => el('li', '', error))) : null);
  }

  function noticeSource({ source, start }) {
    const word = lookUp(panel.table('sources'), source);
    return start ? `${word} · ${sessionOfStart(start)}` : word;
  }

  // The only part that another part of the page asks for is 'notices'.
  function open() {
    goTo(nodes.noticesTitle);
  }

  devenvPanel.registerTab({ id: 'addons', strings: STRINGS, count: countNotices, render, open });
})();
