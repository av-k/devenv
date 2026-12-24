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
      on: 'on',
      off: 'off',
      switchesOnHost: 'The switches are kept on the host: agents can read them but cannot change them.',
      notices: 'Notices',
      noNotices: 'No notices.',
      startFolder: 'Start folder:',

      sources: {
        session: 'Session',
        workspace: 'Workspace'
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
      on: 'вкл',
      off: 'выкл',
      switchesOnHost: 'Переключатели хранятся на хосте: агенты их читают, но изменить не могут.',
      notices: 'Замечания',
      noNotices: 'Замечаний нет.',
      startFolder: 'Папка запуска:',

      sources: {
        session: 'Сессия',
        workspace: 'Рабочая папка'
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
  const {
    agentName, el, goTo, lookUp, renderWhenChanged, setText, shortName, showStatus, switchButton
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
    const known = (entry && entry.data) || [inboxAddon()];
    const addons = known.map(withCurrentSwitch).sort((a, b) => a.order - b.order || a.id.localeCompare(b.id));
    renderWhenChanged(nodes.rows, addons, () => addons.map(addonRow));
    showStatus(nodes.status, writeResultText(), Boolean(writeResult));
    showNotices();
  }

  // The owner can turn the inbox off also when the descriptions of the workspace could not be read.
  function inboxAddon() {
    const { inbox } = panel.state().switches;
    return { id: 'inbox', source: 'panel', agents: [], order: 0, switch: { id: 'inbox', on: inbox }, warnings: [] };
  }

  // The data of this tab can be one read older than the switches of the state.
  function withCurrentSwitch(addon) {
    if (!addon.switch) return addon;
    const { id, on } = addon.switch;
    return { ...addon, switch: { id, on: lookUp(panel.state().switches, id, on) } };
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

  function addonRow(addon) {
    const isBuiltIn = addon.source === 'panel';
    const ownTexts = lookUp(panel.table('builtIn'), addon.id, { title: addon.id, what: addon.id });
    const title = isBuiltIn ? ownTexts.title : addonText(addon.title, addon.id);
    const what = isBuiltIn ? ownTexts.what : addonText(addon.what, addon.id);
    const configured = isBuiltIn ? addonSwitch(addon, title) : addonText(addon.configured, addon.id);
    const agents = addon.agents.map((agent) => el('span', 'badge', agentName(agent)));
    return el('tr', '',
      el('td', 'addon-name',
        el('strong', '', title),
        isBuiltIn ? null : el('span', 'badge', t('byWorkspace')),
        ...addon.warnings.map((warning) => el('span', 'warn small', `! ${warning}`))),
      labelledCell('addonWhat', what),
      labelledCell('addonAgents', el('span', 'chips', ...agents)),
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
    const control = switchButton(switchKey(id), on, () => flipSwitch(id, !on), t(on ? 'on' : 'off'));
    control.setAttribute('aria-label', title);
    return control;
  }

  function switchKey(id) {
    return `switch:${id}`;
  }

  function flipSwitch(id, on) {
    writeResult = null;
    panel.write(switchKey(id), '/api/switch', { id, on }, (code) => { writeResult = code; });
  }

  /* Notices */

  function showNotices() {
    const { notices } = panel.state();
    renderWhenChanged(nodes.notices, notices, () => {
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
