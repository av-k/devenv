'use strict';

// Texts: a value from the state is text and never markup, and the language of the open tab changes at once.

const assert = require('assert');
const { textOf } = require('./page');

const MARKUP = '<img src=x onerror=alert(1)><b>bold</b>';

// Each value stands as it is in `container`, and the page has no element made from one.
function assertText(page, container, ...values) {
  for (const value of values) assert(textOf(container).includes(value), `not as text: ${value}`);
  for (const tag of ['img', 'b']) assert.strictEqual(page.document.querySelectorAll(tag).length, 0, `a <${tag}>`);
}

// The texts of the open tab after a click on a language, with no new read of the state.
async function assertSwitches(page, tab, english, russian) {
  const has = (word) => textOf(page.tab(tab)).includes(word);
  assert(has(english) && !has(russian), `before: ${textOf(page.tab(tab))}`);
  const { reads } = page;
  await page.chooseLanguage('ru');
  assert(has(russian) && !has(english), `in Russian: ${textOf(page.tab(tab))}`);
  await page.chooseLanguage('en');
  assert(has(english) && !has(russian), `in English again: ${textOf(page.tab(tab))}`);
  assert.strictEqual(page.reads, reads);
}

module.exports = (it) => {
  it('should show markup in a card as text', async (page) => {
    const { card } = page.state.cards[0];
    card.title = `title ${MARKUP}`;
    card.question = `question ${MARKUP}`;
    card.options[0] = { label: `label ${MARKUP}`, leads_to: `leads ${MARKUP}` };
    await page.start();
    assertText(page, page.byId('card-details'), card.title, card.question, card.options[0].label,
      card.options[0].leads_to);
    assertText(page, page.byId('card-list'), card.title);
    assertText(page, page.byId('next-action'), card.title);
  });

  it('should show markup in a report summary as text', async (page) => {
    const report = page.state.units.addons.data.find((addon) => addon.id === 'selftest').status[0];
    report.summary = MARKUP;
    await page.start();
    await page.openTab('addons');
    assertText(page, page.tab('addons'), MARKUP);
  });

  it('should show markup in the description of an add-on as text', async (page) => {
    const addon = page.state.units.addons.data.find((found) => found.id === 'selftest');
    addon.title = { en: `title ${MARKUP}` };
    addon.what = { en: `what ${MARKUP}` };
    addon.configured = { en: `configured ${MARKUP}` };
    await page.start();
    await page.openTab('addons');
    assertText(page, page.tab('addons'), addon.title.en, addon.what.en, addon.configured.en);
  });

  it('should show markup in an item of the board as text', async (page) => {
    const item = page.state.units.conveyor.data.stations[0].items[0];
    item.title = MARKUP;
    await page.start();
    await page.openTab('conveyor');
    assertText(page, page.tab('conveyor'), MARKUP);
  });

  it('should show markup in the names of the workspace and of a session as text', async (page) => {
    page.state.workspace.name = `workspace ${MARKUP}`;
    page.state.sessions[0].role = `role ${MARKUP}`;
    await page.start();
    assertText(page, page.byId('app'), page.state.workspace.name, page.state.sessions[0].role);
  });

  it('should show markup in a notice as text', async (page) => {
    page.state.notices[0].errors = [MARKUP];
    await page.start();
    await page.openTab('addons');
    assertText(page, page.tab('addons'), MARKUP);
  });

  for (const [tab, english, russian] of [
    ['inbox', 'Waiting for you', 'Ждут вас'],
    ['conveyor', 'Plan and build', 'План и сборка'],
    ['addons', 'Session self-test', 'Самопроверка сессии'],
    ['help', 'For agents', 'Для агентов']
  ]) {
    it(`should change the texts of the open ${tab} tab with the language, without a new state`, async (page) => {
      await page.start();
      await page.openTab(tab);
      await assertSwitches(page, tab, english, russian);
    });
  }
};
