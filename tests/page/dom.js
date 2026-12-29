'use strict';

// A small stand-in for the DOM: only what the panel's page uses. It is strict where a wrong page could else pass: a
// hidden or disabled node takes no focus, `innerHTML` makes elements as in a browser, and a selector or a markup that
// it does not know is an error.

const VOID_TAGS = new Set(['br', 'hr', 'img', 'input', 'link', 'meta']);
const LINE_HEIGHT = 20; // of a <textarea>
const FOCUSABLE_TAGS = new Set(['BUTTON', 'INPUT', 'SELECT', 'SUMMARY', 'TEXTAREA']);
const MARKUP = new RegExp([
  /<!--[\s\S]*?-->|<![^>]*>/.source, // a comment or the doctype
  /<\/([a-z][\w-]*)\s*>/.source, // an end tag
  /<([a-z][\w-]*)((?:\s+[^\s"'=<>/]+(?:\s*=\s*(?:"[^"]*"|'[^']*'|[^\s"'<>]+))?)*)\s*\/?>/.source, // a start tag
  /[^<]+|</.source // a text
].join('|'), 'gi');
const ATTRIBUTE = /([^\s"'=<>/]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'<>]+)))?/g;
const SELECTOR = /^([a-z][\w-]*)?((?:\.[\w-]+)*)((?:\[[\w-]+(?:="[^"]*")?\])*)$/i;

const dashed = (name) => name.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`);

class Node {
  constructor(ownerDocument) {
    this.ownerDocument = ownerDocument;
    this.parentElement = null;
  }
}

class Text extends Node {
  constructor(ownerDocument, data) {
    super(ownerDocument);
    this.data = String(data);
  }

  get textContent() {
    return this.data;
  }
}

class Element extends Node {
  constructor(ownerDocument, tag) {
    super(ownerDocument);
    this.tagName = tag.toUpperCase();
    this.childNodes = [];
    this.attributes = new Map();
    this.listeners = new Map();
    this.text = '';
    this.selectionStart = 0;
    this.selectionEnd = 0;
    this.scrolled = 0;
    const { attributes } = this;
    this.dataset = new Proxy({}, {
      get: (_, name) => attributes.get(`data-${dashed(String(name))}`),
      set: (_, name, value) => Boolean(attributes.set(`data-${dashed(name)}`, String(value))),
      deleteProperty: (_, name) => attributes.delete(`data-${dashed(name)}`) || true
    });
    this.classList = {
      toggle: (name, isOn) => {
        const names = new Set(this.className.split(/\s+/).filter(Boolean));
        if (isOn) names.add(name);
        else names.delete(name);
        this.className = [...names].join(' ');
      }
    };
  }

  getAttribute(name) {
    return this.attributes.has(name) ? this.attributes.get(name) : null;
  }

  setAttribute(name, value) {
    this.attributes.set(name, String(value));
  }

  removeAttribute(name) {
    this.attributes.delete(name);
  }

  get id() { return this.getAttribute('id') || ''; }
  set id(value) { this.setAttribute('id', value); }
  get className() { return this.getAttribute('class') || ''; }
  set className(value) { this.setAttribute('class', value); }
  get type() { return this.getAttribute('type') || ''; }
  set type(value) { this.setAttribute('type', value); }
  get lang() { return this.getAttribute('lang') || ''; }
  set lang(value) { this.setAttribute('lang', value); }
  get tabIndex() { return Number(this.getAttribute('tabindex') || 0); }
  set tabIndex(value) { this.setAttribute('tabindex', value); }
  get hidden() { return this.attributes.has('hidden'); }
  set hidden(value) { this.toggleBoolean('hidden', value); }
  get disabled() { return this.attributes.has('disabled'); }

  set disabled(value) {
    this.toggleBoolean('disabled', value);
    if (value && this.ownerDocument.activeElement === this) this.ownerDocument.activeElement = this.ownerDocument.body;
  }

  // Of a field. A new value puts the caret at its end, as in a browser.
  get value() { return this.text; }

  set value(value) {
    if (this.text === String(value)) return;
    this.text = String(value);
    this.setSelectionRange(this.text.length, this.text.length);
  }

  // Of a <textarea> that wraps no line.
  get clientHeight() { return Number(this.rows || 2) * LINE_HEIGHT; }
  get scrollHeight() { return Math.max(this.clientHeight, this.text.split('\n').length * LINE_HEIGHT); }
  get scrollTop() { return this.scrolled; }
  set scrollTop(value) { this.scrolled = Math.min(Math.max(0, value), this.scrollHeight - this.clientHeight); }

  // Whether the line with this number, from 1, is in view.
  isLineInView(number) {
    const top = (number - 1) * LINE_HEIGHT;
    return top >= this.scrollTop && top + LINE_HEIGHT <= this.scrollTop + this.clientHeight;
  }

  get open() { return this.attributes.has('open'); }

  // Of a <dialog>. The nodes outside an open one still take clicks here: in a browser they do not.
  showModal() {
    if (this.tagName !== 'DIALOG' || this.open || !this.isConnected()) throw new Error('no dialog to show');
    this.toggleBoolean('open', true);
  }

  close() {
    if (!this.open) return;
    this.toggleBoolean('open', false);
    if (this.contains(this.ownerDocument.activeElement)) this.ownerDocument.activeElement = this.ownerDocument.body;
    setImmediate(() => this.ownerDocument.dispatch(this, 'close'));
  }

  // In the document or not, with or without a hidden node on the way.
  isConnected() {
    return this.ownerDocument.documentElement.contains(this);
  }

  // Without a look at the nodes above it.
  isVisible() {
    return !this.hidden && (this.tagName !== 'DIALOG' || this.open);
  }

  toggleBoolean(name, isOn) {
    if (isOn) this.setAttribute(name, '');
    else this.removeAttribute(name);
  }

  append(...children) {
    for (const child of children) {
      const node = child instanceof Node ? child : new Text(this.ownerDocument, child);
      node.parentElement?.removeChild(node);
      node.parentElement = this;
      this.childNodes.push(node);
    }
  }

  // A removed node takes the focus with it.
  removeChild(node) {
    const document = this.ownerDocument;
    if (node instanceof Element && node.contains(document.activeElement)) document.activeElement = document.body;
    this.childNodes.splice(this.childNodes.indexOf(node), 1);
    node.parentElement = null;
  }

  replaceChildren(...children) {
    for (const node of [...this.childNodes]) this.removeChild(node);
    this.append(...children);
  }

  get textContent() {
    return this.childNodes.map((node) => node.textContent).join('');
  }

  set textContent(value) {
    this.replaceChildren(...(String(value) === '' ? [] : [String(value)]));
  }

  set innerHTML(markup) {
    this.replaceChildren();
    parseInto(this, String(markup));
  }

  insertAdjacentHTML(position, markup) {
    parseInto(this, String(markup));
  }

  get elements() {
    return this.childNodes.filter((node) => node instanceof Element);
  }

  descendants() {
    return this.elements.flatMap((element) => [element, ...element.descendants()]);
  }

  contains(node) {
    for (let at = node; at; at = at.parentElement) if (at === this) return true;
    return false;
  }

  matches(selector) {
    return selector.split(',').some((part) => {
      const match = SELECTOR.exec(part.trim());
      if (!match) throw new Error(`the DOM stand-in does not know the selector ${selector}`);
      const [, tag, classes, attributes] = match;
      const names = this.className.split(/\s+/);
      return (!tag || this.tagName === tag.toUpperCase()) &&
        classes.split('.').filter(Boolean).every((name) => names.includes(name)) &&
        [...attributes.matchAll(/\[([\w-]+)(?:="([^"]*)")?\]/g)].every(([, name, value]) =>
          this.attributes.has(name) && (value === undefined || this.attributes.get(name) === value));
    });
  }

  querySelectorAll(selector) {
    return this.descendants().filter((element) => element.matches(selector));
  }

  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }

  // Connected to the document, with no hidden node and no closed dialog on the way.
  isShown() {
    let at = this;
    while (at && at.isVisible()) {
      if (at === this.ownerDocument.documentElement) return true;
      at = at.parentElement;
    }
    return false;
  }

  // The focus alone scrolls a field to its caret.
  focus({ preventScroll = false } = {}) {
    const canFocus = FOCUSABLE_TAGS.has(this.tagName) || this.attributes.has('tabindex');
    if (!canFocus || this.disabled || !this.isShown()) return;
    this.ownerDocument.activeElement = this;
    if (this.tagName !== 'TEXTAREA' || preventScroll) return;
    const caretLine = this.text.slice(0, this.selectionEnd).split('\n').length;
    if (!this.isLineInView(caretLine)) this.scrollTop = (caretLine - 1) * LINE_HEIGHT;
  }

  click() {
    if (this.disabled) return;
    this.focus();
    this.ownerDocument.dispatch(this, 'click');
  }

  addEventListener(type, listener) {
    if (!this.listeners.has(type)) this.listeners.set(type, []);
    this.listeners.get(type).push(listener);
  }

  scrollIntoView() {}

  setSelectionRange(start, end) {
    this.selectionStart = start;
    this.selectionEnd = end;
  }
}

class Document {
  constructor(page) {
    this.listeners = new Map();
    this.uncaught = []; // what a browser would only write into its console
    this.title = '';
    this.visibilityState = 'visible';
    const holder = new Element(this, 'holder');
    parseInto(holder, page);
    this.documentElement = holder.elements[0];
    this.documentElement.parentElement = null;
    this.body = this.documentElement.querySelector('body');
    this.activeElement = this.body;
  }

  createElement(tag) {
    return new Element(this, tag);
  }

  getElementById(id) {
    return this.documentElement.descendants().find((element) => element.id === id) || null;
  }

  querySelectorAll(selector) {
    return this.documentElement.querySelectorAll(selector);
  }

  querySelector(selector) {
    return this.documentElement.querySelector(selector);
  }

  addEventListener(type, listener) {
    Element.prototype.addEventListener.call(this, type, listener);
  }

  // The event goes from `target` up to the document.
  dispatch(target, type, properties = {}) {
    const event = { type, target, preventDefault() {}, ...properties };
    const path = [];
    for (let at = target; at && at !== this; at = at.parentElement) path.push(at);
    for (const node of [...path, this]) {
      for (const listener of node.listeners.get(type) || []) {
        try {
          listener(event);
        } catch (error) {
          this.uncaught.push(error);
        }
      }
    }
  }
}

function parseInto(parent, markup) {
  let at = parent;
  for (const [token, endTag, startTag, attributes] of markup.matchAll(MARKUP)) {
    if (endTag) {
      if (at !== parent && at.tagName === endTag.toUpperCase()) at = at.parentElement;
      else throw new Error(`the DOM stand-in cannot read the markup at ${token}`);
    } else if (startTag) {
      const element = new Element(parent.ownerDocument, startTag);
      for (const [, name, double, single, bare] of attributes.matchAll(ATTRIBUTE)) {
        element.setAttribute(name.toLowerCase(), double ?? single ?? bare ?? '');
      }
      at.append(element);
      if (!VOID_TAGS.has(startTag.toLowerCase())) at = element;
    } else if (!token.startsWith('<!')) {
      at.append(token);
    }
  }
}

module.exports = { Document, Element };
