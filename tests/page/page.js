'use strict';

// The panel's page in node: the real scripts, unchanged, on the DOM stand-in of dom.js. The server is a state object
// in memory, and time stands still until a case runs the page's timer.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { Document, Element } = require('./dom');

const STATIC = path.resolve(__dirname, '../../panel/devenv_panel/static');
const EXAMPLE_STATE = path.resolve(__dirname, '../fixtures/panel/state-example.json');
const STATIC_PREFIX = '/static/';
// The page reads the state at least this often.
const MOST_POLL_MS = 2000;
// How often the waiting timers run before a page counts as quiet: a timer can start another one.
const QUIET_ROUNDS = 3;
const TOKEN = 'token-of-this-run';
const NEXT_TOKEN = 'token-of-the-next-run';
// What server.py asks of a request.
const API_METHODS = {
  '/api/state': 'GET',
  '/api/answer': 'POST',
  '/api/later': 'POST',
  '/api/switch': 'POST',
  '/api/gh-auto': 'POST',
  '/api/clear': 'POST',
  '/api/allowlist': 'GET',
  '/api/allowlist/check': 'POST',
  '/api/allowlist/save': 'POST',
  '/api/allowlist/apply': 'POST'
};
const TOKEN_HEADER = 'x-devenv-panel-token';
const MOST_BODY_BYTES = 16 * 1024;
const MOST_CLEAR_BODY_BYTES = 32 * 1024;
const MOST_ALLOWLIST_BODY_BYTES = 512 * 1024;
const REFUSAL_STATUS = { 'bad-request': 400, forbidden: 403, 'not-found': 404, 'method-not-allowed': 405 };

// A unit of the tests, registered as the real ones are. A case sets what its three functions do, mostly to throw.
const PROBE = `
devenvPanel.registerTab({
  id: 'probe',
  strings: { en: { tab: 'Probe' }, ru: { tab: 'Проба' } },
  count(entry, panel) { probe.panel = panel; probe.count(); return 'counted'; },
  render(root) { probe.root = root; probe.render(); root.textContent = 'probe drawn'; },
  open(part) { probe.open(part); probe.root.textContent = 'probe shows ' + part; }
});`;

function memoryStorage() {
  const items = new Map();
  return {
    getItem: (key) => items.has(key) ? items.get(key) : null,
    setItem: (key, value) => items.set(key, String(value)),
    removeItem: (key) => items.delete(key)
  };
}

async function settle() {
  for (let turn = 0; turn < 3; turn += 1) await new Promise((resolve) => setImmediate(resolve));
}

const fileTexts = new Map();

// Each file is read once for all cases: on a slow disk the reads alone can take most of the time of the run.
function fileText(file) {
  if (!fileTexts.has(file)) fileTexts.set(file, fs.readFileSync(file, 'utf8'));
  return fileTexts.get(file);
}

function exampleState() {
  return JSON.parse(fileText(EXAMPLE_STATE));
}

// The text that the owner can see in `node`.
function textOf(node) {
  if (!node.isShown()) return '';
  const read = (at) => {
    if (!(at instanceof Element)) return at.textContent;
    return !at.isVisible() ? '' : at.childNodes.map(read).join('');
  };
  return read(node);
}

function isJsonObject(text) {
  try {
    const value = JSON.parse(text);
    return value !== null && typeof value === 'object' && !Array.isArray(value);
  } catch {
    return false;
  }
}

function mostBodyBytes(address) {
  if (['/api/allowlist/check', '/api/allowlist/save'].includes(address)) return MOST_ALLOWLIST_BODY_BYTES;
  return address === '/api/clear' ? MOST_CLEAR_BODY_BYTES : MOST_BODY_BYTES;
}

// The code with which server.py refuses a request of fetch(), or null.
function refusalOf(address, method, { headers = {}, body, mode }, token) {
  // The browser joins two spellings of one header name into one value.
  const sent = new Map();
  for (const [name, value] of Object.entries(headers)) {
    const key = name.toLowerCase();
    sent.set(key, sent.has(key) ? `${sent.get(key)}, ${value}` : String(value));
  }
  const allowed = API_METHODS[address];
  if (!['GET', 'POST'].includes(method) || (allowed && allowed !== method)) return 'method-not-allowed';
  if (sent.get(TOKEN_HEADER) !== token) return 'forbidden';
  if (method === 'POST') {
    // The page has "Referrer-Policy: no-referrer", so in every other mode the browser sends "Origin: null".
    if (![undefined, 'cors'].includes(mode)) return 'forbidden';
    const type = (sent.get('content-type') || '').split(';')[0].trim().toLowerCase();
    if (type !== 'application/json') return 'bad-request';
    const mostBytes = mostBodyBytes(address);
    if (!isJsonObject(body) || Buffer.byteLength(body) > mostBytes) return 'bad-request';
  }
  return allowed ? null : 'not-found';
}

class Page {
  // `markup` is index.html as the server sends it.
  constructor(markup) {
    this.state = exampleState(); // what the server answers; a case changes it before the next read
    this.reads = 0;
    this.writes = []; // [path, body]
    this.token = TOKEN; // what the server takes
    this.refusal = null; // the error code of the next write
    this.isAnswerLost = false; // whether the next write is done and its answer gets lost
    this.isOffline = false; // whether the reads of the state fail
    this.answers = new Map(); // path -> the object that it answers, for a path other than /api/state
    this.gate = null; // a promise that every answer but the state waits for
    this.refusalGate = null; // the same for a request that the server refuses
    this.consoleErrors = [];
    this.timers = new Map();
    this.windowListeners = new Map();
    this.probe = { count() {}, render() {}, open() {}, panel: null };
    this.document = new Document(markup);
    this.window = this.makeWindow();
  }

  get uncaught() {
    return this.document.uncaught;
  }

  makeWindow() {
    let lastTimer = 0;
    const window = {
      document: this.document,
      location: { hash: `#t=${TOKEN}`, pathname: '/' },
      history: { replaceState() {} },
      localStorage: memoryStorage(),
      sessionStorage: memoryStorage(),
      navigator: {},
      matchMedia: () => ({ matches: false }),
      addEventListener: (type, listener) => {
        this.windowListeners.set(type, [...(this.windowListeners.get(type) || []), listener]);
      },
      focus() {},
      setTimeout: (action, delay) => {
        this.timers.set(++lastTimer, { action, delay });
        return lastTimer;
      },
      clearTimeout: (timer) => this.timers.delete(timer),
      fetch: (address, options = {}) => this.answer(address, options),
      console: { error: (...parts) => this.consoleErrors.push(parts.map((part) => {
        try {
          return String(part);
        } catch {
          return 'a value without a text';
        }
      }).join(' ')) },
      AbortSignal: { timeout() {} },
      URLSearchParams,
      probe: this.probe
    };
    window.window = window;
    vm.createContext(window);
    this.parseJson = vm.runInContext('JSON.parse', window);
    return window;
  }

  async answer(address, options) {
    const reply = (status, value) => ({
      ok: status === 200,
      status,
      json: async () => this.parseJson(JSON.stringify(value))
    });
    const method = (options.method || 'GET').toUpperCase();
    const refused = refusalOf(address, method, options, this.token);
    if (refused) {
      if (address !== '/api/state') await this.refusalGate;
      return reply(REFUSAL_STATUS[refused], { error: refused });
    }
    if (address === '/api/state') {
      this.reads += 1;
      if (this.isOffline) throw new TypeError('the connection was refused');
      return reply(200, this.state);
    }
    if (method === 'POST') this.writes.push([address, JSON.parse(options.body)]);
    const code = this.refusal;
    this.refusal = null;
    const isLost = method === 'POST' && this.isAnswerLost;
    if (isLost) this.isAnswerLost = false;
    await this.gate;
    if (isLost) throw new TypeError('the connection was closed');
    const answer = { ok: true, ...this.answers.get(address) };
    return code ? reply(409, { error: code }) : reply(200, answer);
  }

  // Makes the next refusals wait, all but that of the state.
  holdRefusals() {
    let release;
    this.refusalGate = new Promise((resolve) => { release = resolve; });
    return async () => {
      release();
      this.refusalGate = null;
      await settle();
    };
  }

  // The panel is started again on the same port: it takes another token.
  restartPanel() {
    this.token = NEXT_TOKEN;
  }

  // The owner opens the new address in the tab of the page: the same path, so the page is not loaded again.
  async openNewAddress() {
    this.window.location.hash = `#t=${this.token}`;
    for (const listener of this.windowListeners.get('hashchange') || []) listener();
    await settle();
  }

  // Makes the next answers wait, all but the state. The function that it returns lets them go.
  holdAnswers() {
    let release;
    const gate = new Promise((resolve) => { release = resolve; });
    this.gate = gate;
    return async () => {
      release();
      if (this.gate === gate) this.gate = null;
      await settle();
    };
  }

  // Runs the scripts of the page in the order of the page, then the probe unit if the case wants it.
  async start({ withProbe = false } = {}) {
    for (const script of this.document.querySelectorAll('script')) {
      const source = script.getAttribute('src');
      assert(source.startsWith(STATIC_PREFIX), `a script from outside the page: ${source}`);
      const name = source.slice(STATIC_PREFIX.length);
      vm.runInContext(fileText(path.join(STATIC, name)), this.window, { filename: name });
    }
    if (withProbe) {
      this.state.units.probe = { data: null, read_at: null, problem: null };
      vm.runInContext(PROBE, this.window, { filename: 'probe.js' });
    }
    this.document.dispatch(this.document, 'DOMContentLoaded');
    await settle();
    assert.strictEqual(this.reads, 1, 'the page did not read the state at its start');
  }

  // The next read of the state, as when its time has come.
  async poll() {
    assert.strictEqual(this.timers.size, 1, 'the page must have one timer for the next read of the state');
    const [[timer, { delay }]] = this.timers;
    assert(delay <= MOST_POLL_MS, `the next read of the state is ${delay} ms away`);
    const readsBefore = this.reads;
    this.runTimer(timer);
    await settle();
    assert.strictEqual(this.reads, readsBefore + 1, 'the timer of the page did not read the state');
  }

  // A timer that another one has cleared does not run.
  runTimer(timer) {
    const waiting = this.timers.get(timer);
    if (!waiting) return;
    this.timers.delete(timer);
    try {
      waiting.action();
    } catch (error) {
      this.uncaught.push(error);
    }
  }

  // Lets the page do all that it still has to do, so that an error of it shows now: every waiting timer runs, also the
  // one for the next read of the state.
  async quiet() {
    for (let round = 0; round < QUIET_ROUNDS; round += 1) {
      await settle();
      for (const timer of [...this.timers.keys()]) this.runTimer(timer);
    }
    await settle();
  }

  byId(id) {
    const element = this.document.getElementById(id);
    assert(element, `no element with the id ${id}`);
    return element;
  }

  // The section of a tab.
  tab(id) {
    return this.byId(`panel-${id}`);
  }

  // The button, the only one in `container`, whose whole text is `label`.
  button(container, label) {
    const found = container.querySelectorAll('button').filter((button) => button.textContent === label);
    assert.strictEqual(found.length, 1, `not one button "${label}" but ${found.length}`);
    return found[0];
  }

  // The owner's click: only on what is in view. A disabled button takes it and does nothing.
  async click(element) {
    assert(element, 'nothing to click');
    assert(element.isShown(), `"${element.textContent}" is not in view`);
    element.click();
    await settle();
  }

  async press(key) {
    this.document.dispatch(this.document.activeElement, 'keydown', { key });
    await settle();
  }

  // The owner types into a field: the whole new text at once.
  async type(field, text) {
    assert(field.isShown() && !field.readOnly, 'the field takes no text');
    field.focus();
    field.value = text;
    this.document.dispatch(field, 'input');
    await settle();
  }

  // What a browser does with Escape when a dialog is open. With `isForced` it closes it whatever the page says, as
  // Chrome does for a second Escape without another action of the owner.
  async escape(isForced = false) {
    const dialog = this.document.querySelector('dialog[open]');
    assert(dialog, 'no dialog is open');
    let isPrevented = false;
    this.document.dispatch(dialog, 'cancel', { preventDefault() { isPrevented = true; } });
    if (isForced || !isPrevented) dialog.close();
    await settle();
  }

  async openTab(id) {
    await this.click(this.byId(`tab-${id}`));
  }

  async chooseLanguage(code) {
    await this.click(this.byId('languages').querySelector(`[data-language="${code}"]`));
  }

  // What a unit does to show a part of another tab, or of its own.
  async openPart(id, part) {
    this.probe.panel.openTab(id, part);
    await settle();
  }
}

module.exports = { Page, textOf };
