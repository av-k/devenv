/* global devenvPanel */
'use strict';

(() => {
  const STRINGS = {
    en: {
      tab: 'Conveyor',
      countOwner: 'waiting for you: {n}',

      ticketCounts: 'Ticket files: {total}. Without a State field, not shown: {hidden}. Read at {time}.',
      why: 'Why?',
      leftOut: '{n} items are not shown: the board is over its size limit',
      stationEmpty: 'nothing here',
      doneItems: '{ticket}: {n}',
      state: 'State',
      waitingFor: 'Waiting for',
      nextStep: 'Next step',
      evidence: 'Evidence',
      file: 'File',
      station: 'Column',

      stations: {
        plan: 'Plan and build',
        review: 'Review',
        checks: 'Checks',
        owner: 'Owner',
        'pr-ci': 'PR and CI',
        done: 'Done'
      },
      states: {
        ready: 'ready',
        working: 'working',
        verifying: 'verifying',
        review: 'in review',
        done: 'done',
        blocked: '■ blocked'
      },
      waiting: {
        owner: '● waits for: you',
        agent: '▶ waits for: an agent',
        host: '⧗ waits for: the host',
        ci: '⚙ waits for: CI',
        dependency: '⛓ waits for: another task',
        none: '– waits for nobody'
      },
      waitingOther: 'waits for: {who}'
    },
    ru: {
      tab: 'Конвейер',
      countOwner: 'ждут вас: {n}',

      ticketCounts: 'Файлов задач: {total}. Без поля State, не показаны: {hidden}. Прочитано в {time}.',
      why: 'Почему?',
      leftOut: 'Не показано элементов: {n}, доска превысила предел размера',
      stationEmpty: 'здесь пусто',
      doneItems: '{ticket}: {n}',
      state: 'Состояние',
      waitingFor: 'Кого ждут',
      nextStep: 'Следующий шаг',
      evidence: 'Доказательства',
      file: 'Файл',
      station: 'Этап',

      stations: {
        plan: 'План и сборка',
        review: 'Ревью',
        checks: 'Проверки',
        owner: 'Владелец',
        'pr-ci': 'PR и CI',
        done: 'Готово'
      },
      states: {
        ready: 'готово к работе',
        working: 'в работе',
        verifying: 'проверяется',
        review: 'на ревью',
        done: 'сделано',
        blocked: '■ заблокировано'
      },
      waiting: {
        owner: '● ждут: вас',
        agent: '▶ ждут: агента',
        host: '⧗ ждут: хост',
        ci: '⚙ ждут: CI',
        dependency: '⛓ ждут: другую задачу',
        none: '– никого не ждут'
      },
      waitingOther: 'ждут: {who}'
    }
  };

  const { button, clockTime, el, lookUp, renderWhenChanged, setText } = devenvPanel.ui;

  let panel = null; // set by every render
  let nodes = null; // the nodes that stay, made by the first render
  let openedWork = null; // workKey of the item in the details pane
  const openGroups = new Set(); // done groups that show their items

  function t(key, values) {
    return panel.t(key, values);
  }

  function workKey(stationId, item) {
    return [stationId, item.file, item.kind, item.title].join('\n');
  }

  function stationName(id) {
    return lookUp(panel.table('stations'), id);
  }

  function stateWord(state) {
    return lookUp(panel.table('states'), state);
  }

  function waitingWord(waiting) {
    return waiting ? lookUp(panel.table('waiting'), waiting, t('waitingOther', { who: waiting })) : '';
  }

  function itemsOfStation(station) {
    return station.groups ? station.groups.flatMap((group) => group.items) : station.items;
  }

  function countForOwner(entry, { t: text }) {
    if (!entry || !entry.data) return null;
    const owner = entry.data.stations.find((station) => station.id === 'owner');
    return text('countOwner', { n: owner ? owner.items.length : 0 });
  }

  function render(root, entry, givenPanel) {
    panel = givenPanel;
    if (!nodes) nodes = addNodes(root);
    const board = entry && entry.data;
    nodes.content.hidden = !board;
    if (board) showBoard(board);
  }

  function addNodes(root) {
    const counts = el('span');
    const why = button('link', 'why', () => panel.openTab('help', 'conveyor'));
    const leftOut = el('p', 'warn');
    const columns = el('div', 'board');
    const details = el('div', 'box');
    const content = el('div', '', el('p', '', counts, ' ', why), leftOut, columns, details);
    root.append(content);
    return { content, counts, why, leftOut, columns, details };
  }

  function showBoard(board) {
    setText(nodes.counts, t('ticketCounts', {
      total: board.tickets_total,
      hidden: board.tickets_without_state,
      time: clockTime(board.read_at)
    }));
    setText(nodes.why, t('why'));
    nodes.why.hidden = !board.tickets_without_state;
    nodes.leftOut.hidden = !board.left_out;
    setText(nodes.leftOut, board.left_out ? t('leftOut', { n: board.left_out }) : '');
    const signature = [board.stations, openedWork, [...openGroups]];
    renderWhenChanged(nodes.columns, signature, () => board.stations.map(stationColumn));
    showWorkDetails(board);
  }

  function stationColumn(station) {
    const parts = station.groups
      ? station.groups.flatMap((group) => doneGroup(station.id, group))
      : station.items.map((item) => workCard(station.id, item));
    const count = el('span', 'badge', String(itemsOfStation(station).length));
    return el('section', 'column',
      el('h2', 'section', stationName(station.id), ' ', count),
      ...(parts.length ? parts : [el('p', 'note', t('stationEmpty'))]));
  }

  function doneGroup(stationId, group) {
    const key = `${group.ticket}\n${group.file}`;
    const isOpen = openGroups.has(key);
    const toggle = button('work group', `group:${key}`, () => toggleGroup(key),
      el('span', '', `${isOpen ? '▾' : '▸'} ${t('doneItems', { ticket: group.ticket, n: group.count })}`));
    toggle.setAttribute('aria-expanded', String(isOpen));
    return [toggle, ...(isOpen ? group.items.map((item) => workCard(stationId, item)) : [])];
  }

  function toggleGroup(key) {
    if (!openGroups.delete(key)) openGroups.add(key);
    panel.redraw();
  }

  function workCard(stationId, item) {
    const key = workKey(stationId, item);
    const card = button('work', `work:${key}`, () => selectWork(key),
      el('strong', '', item.title),
      item.ticket === item.title ? null : el('span', 'note', item.ticket),
      el('span', 'note', stateWord(item.state)),
      item.waiting ? el('span', 'work-waiting', waitingWord(item.waiting)) : null);
    card.setAttribute('aria-current', String(key === openedWork));
    return card;
  }

  function selectWork(key) {
    openedWork = openedWork === key ? null : key;
    panel.redraw();
    if (openedWork) nodes.details.scrollIntoView({ block: 'nearest' });
  }

  function findOpenedWork(board) {
    for (const station of board.stations) {
      const item = itemsOfStation(station).find((candidate) => workKey(station.id, candidate) === openedWork);
      if (item) return { stationId: station.id, item };
    }
    return null;
  }

  function showWorkDetails(board) {
    const work = findOpenedWork(board);
    nodes.details.hidden = !work;
    renderWhenChanged(nodes.details, work, () => work ? workParts(work) : []);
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
      el('dl', 'work-facts',
        ...rows.flatMap(([label, value]) => [el('dt', 'note', t(label)), el('dd', '', value || '—')]))
    ];
  }

  devenvPanel.registerTab({ id: 'conveyor', strings: STRINGS, count: countForOwner, render });
})();
