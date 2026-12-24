'use strict';

// The inbox: choosing, sending, a refused write and a card that goes away.

const assert = require('assert');
const { textOf } = require('./page');

// The first card of the example state: open, a choice of three, and the one that the page selects.
function details(page) {
  return page.byId('card-details');
}

function option(page, number) {
  return details(page).querySelector(`[data-number="${number}"]`);
}

function sendButton(page) {
  return details(page).querySelector('.send');
}

async function sendRefused(page) {
  await page.start();
  await page.click(option(page, 2));
  page.refusal = 'card-changed';
  await page.click(sendButton(page));
}

module.exports = (it) => {
  it('should send nothing when the owner chooses an option', async (page) => {
    await page.start();
    await page.click(option(page, 2));
    assert.strictEqual(option(page, 2).getAttribute('aria-pressed'), 'true');
    await page.press('3');
    assert.strictEqual(option(page, 3).getAttribute('aria-pressed'), 'true');
    assert.deepStrictEqual(page.writes, []);
  });

  it('should send the chosen option with the send button', async (page) => {
    await page.start();
    const card = page.state.cards[0];
    await page.click(option(page, 2));
    assert.strictEqual(textOf(sendButton(page)), 'Send: 2. Use the price list');
    await page.click(sendButton(page));
    assert.deepStrictEqual(page.writes,
      [['/api/answer', { start: card.start, card: card.id, card_sha256: card.sha256, choice: 2 }]]);
  });

  it('should show the refusal text of a refused write', async (page) => {
    await sendRefused(page);
    assert.strictEqual(textOf(page.byId('card-status')), '! The card changed: look at it again.');
  });

  it('should keep the choice after a refused write', async (page) => {
    await sendRefused(page);
    await page.poll();
    assert.strictEqual(option(page, 2).getAttribute('aria-pressed'), 'true');
    assert.strictEqual(textOf(sendButton(page)), 'Send: 2. Use the price list');
    assert.strictEqual(sendButton(page).disabled, false);
  });

  it('should close the details of a card that goes away', async (page) => {
    await page.start();
    const [gone] = page.state.cards.splice(0, 1);
    await page.poll();
    assert.strictEqual(textOf(details(page)), 'This card is no longer in the list. Choose another one.');
    assert.strictEqual(details(page).querySelectorAll('button').length, 0);
    assert(!textOf(page.byId('card-list')).includes(gone.card.title));
  });

  it('should close the details of the last card when it goes away', async (page) => {
    await page.start();
    page.state.cards = [];
    await page.poll();
    assert.strictEqual(textOf(details(page)), 'There are no open questions. How the panel works');
  });
};
