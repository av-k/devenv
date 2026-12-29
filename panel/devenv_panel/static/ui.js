/* exported devenvPanel */
'use strict';

// The one global name that the page's scripts share. ui.js puts the helpers there, app.js the texts and
// registerTab(), and the scripts in units/ take both from it.
const devenvPanel = {};

devenvPanel.ui = (() => {
  const AGENT_NAMES = { claude: 'Claude', codex: 'Codex', agy: 'agy' };
  const NO_ANSWER = 'no-answer';
  const renderedSignatures = new WeakMap();

  /* Texts and words */

  // devenvPanel.texts is {t, language} of app.js, which owns the choice of the language.
  function t(key, values) {
    return devenvPanel.texts.t(key, values);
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
    const language = devenvPanel.texts.language();
    return new Intl.DateTimeFormat(language, { ...day, hour: '2-digit', minute: '2-digit' }).format(date);
  }

  // "devenv-shop-1a2b3c4d-claude-1" -> "claude-1"
  function shortName(sessionName) {
    const match = /-([a-z]+-[0-9]+)$/.exec(sessionName);
    return match ? match[1] : sessionName;
  }

  function agentName(agent) {
    return lookUp(AGENT_NAMES, agent);
  }

  /* Sessions, as more than one tab shows them */

  // Two starts can have one name, role and minute: the end of the start then tells them apart.
  function sessionHead(sessions, session) {
    const { start, agent, name, role, started } = session;
    const isTwin = sessions.some((other) => other !== session && headKey(other) === headKey(session));
    return {
      who: [agentName(agent), shortName(name), role, isTwin ? start.split('.').pop() : ''].filter(Boolean).join(' · '),
      since: started ? t('since', { time: clockTime(started) }) : ''
    };
  }

  // What a head says of a session. The page shows the start to the minute.
  function headKey({ agent, name, role, started }) {
    return JSON.stringify([agent, shortName(name), role, started.slice(0, 16)]);
  }

  // What to say beside a list of sessions: that some may be missing, or that there is none.
  function sessionListLines(notices, isEmpty) {
    // With sessions cut, "no session is connected" could be false.
    if (notices.some(saysSessionsCut)) return [{ tone: 'warn', text: t('sessionsCut') }];
    if (!isEmpty) return [];
    return [notices.some((notice) => saysStateCut(notice) || saysSessionUnread(notice))
      ? { tone: 'warn', text: t('sessionsUnread') }
      : { tone: 'note', text: t('noSessions') }];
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

  // Whether the switch for `gh` stands at a session. A lost one has it only while the permission is there, to take it
  // back.
  function hasGhSwitch({ connected, gh_auto: isOn }) {
    return connected ? typeof isOn === 'boolean' : Boolean(isOn);
  }

  // The results of the writes about sessions, by the key of the pressed button, where the page says them. Each tab has
  // its own, so none shows the result of a press on another one.
  function sessionWrites() {
    const results = new Map(); // key -> the error code of its last write
    let stateAtResult = null; // what the page showed when the last of them came

    // While another write runs, a press sends nothing, and its place says so until the next press that is sent.
    // Returns whether it was sent.
    function send(panel, key, path, body, onDone = () => {}) {
      const isSent = panel.write(key, path, body, (code, answer) => {
        stateAtResult = panel.state();
        if (code === '') onDone(answer);
        else if (code !== 'forbidden') results.set(key, code);
      });
      if (isSent) results.clear();
      else results.set(key, 'busy');
      panel.redraw();
      return isSent;
    }

    function resultText(panel, key) {
      const code = results.get(key);
      // A later state shows what became of a write without an answer.
      if (!code || (code === NO_ANSWER && panel.state() !== stateAtResult)) return '';
      return lookUp(panel.table('sessionErrors'), code, lookUp(panel.table('errors'), code, t('failed', { code })));
    }

    return { send, resultText, set: (key, code) => results.set(key, code), clear: () => results.clear() };
  }

  /* DOM helpers */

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

  // Rebuilds the children only when what they show or the language has changed, and keeps the focus and the caret. A
  // node can name in `data-focus-next` the key of the node that gets the focus when it is gone itself.
  // A build that throws counts as not done: the next call tries again.
  function renderWhenChanged(container, signature, build) {
    const next = JSON.stringify([devenvPanel.texts.language(), signature]);
    if (renderedSignatures.get(container) === next) return;
    const focus = rememberFocus(container);
    container.replaceChildren(...build().filter(Boolean));
    renderedSignatures.set(container, next);
    restoreFocus(container, focus);
  }

  function nodeByFocusKey(container, key) {
    return [...container.querySelectorAll('[data-focus-key]')].find((node) => node.dataset.focusKey === key);
  }

  function rememberFocus(container) {
    const node = document.activeElement;
    if (!node || !container.contains(node) || !node.dataset.focusKey) return null;
    const { focusKey: key, focusNext: next } = node.dataset;
    return { key, next, start: node.selectionStart, end: node.selectionEnd };
  }

  function restoreFocus(container, focus) {
    if (!focus) return;
    const node = nodeByFocusKey(container, focus.key) || nodeByFocusKey(container, focus.next);
    if (!node) return;
    node.focus({ preventScroll: true });
    if (node.tagName === 'INPUT') node.setSelectionRange(focus.start, focus.end);
  }

  // Brings a node on the page into view and moves the focus there.
  function goTo(node, block = 'start') {
    node.focus({ preventScroll: true });
    node.scrollIntoView({ block });
  }

  /* Controls that more than one part shows */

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

  function switchButton(focusKey, isOn, onClick, label) {
    const control = button('switch', focusKey, onClick, el('span', 'switch-track'), el('span', '', label));
    control.setAttribute('role', 'switch');
    control.setAttribute('aria-checked', String(isOn));
    return control;
  }

  // The line under a control that says why its write was not done.
  function resultNode(text) {
    const line = el('p', 'bad', text);
    line.setAttribute('role', 'status');
    return line;
  }

  // The line that says how a write went.
  function showStatus(node, text, isBad) {
    setText(node, text);
    node.classList.toggle('bad', isBad);
  }

  return {
    agentName,
    button,
    clockTime,
    copyRow,
    duration,
    el,
    fill,
    goTo,
    hasGhSwitch,
    lookUp,
    nodeByFocusKey,
    renderWhenChanged,
    resultNode,
    saysStateCut,
    sessionHead,
    sessionListLines,
    sessionWrites,
    setText,
    shortName,
    showStatus,
    switchButton
  };
})();
