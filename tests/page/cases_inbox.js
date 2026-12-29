'use strict';

// The inbox: choosing, sending, a refused write and a card that goes away.

const assert = require('assert');
const { textOf } = require('./page');

const NOTE = 'The part before “--” records the start and the end for the Activity tab. ' +
  'The part after it is your command.';
const NOTE_RU = 'Часть до «--» записывает начало и конец для вкладки «Активность». Часть после — ваша команда.';
const OFF = 'This command has no recorder, so the start and the end of the run are not recorded.';
const OFF_RU = 'В этой команде нет программы записи, поэтому начало и конец запуска не записываются.';

// Opens the host-run card of the example state with a command, with the mark as given; undefined leaves it out.
async function onHostRun(page, mark, command = 'recorder -- bash -c check') {
  const entry = page.state.cards.find((one) => one.card.title === 'Run the integration tests');
  Object.assign(entry, { host_command: command, host_command_recorded: mark });
  await page.start();
  await page.click(page.byId('card-list').querySelectorAll('button')
    .find((row) => textOf(row).includes(entry.card.title)));
  return entry;
}

// The lines under the command: all but the row with the command and its button.
function underCommand(page) {
  return details(page).querySelector('.host-run').querySelectorAll('p');
}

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

  for (const [mark, english, russian] of [[true, NOTE, NOTE_RU], [false, OFF, OFF_RU]]) {
    it(`should say under a command ${mark ? 'with' : 'without'} the recorder what is recorded`, async (page) => {
      await onHostRun(page, mark);
      assert.deepStrictEqual(underCommand(page).map((line) => [textOf(line), line.className]), [[english, 'note']]);
      await page.chooseLanguage('ru');
      assert.deepStrictEqual(underCommand(page).map(textOf), [russian]);
    });
  }

  it('should say nothing of a record under the command of an older panel', async (page) => {
    await onHostRun(page, undefined);
    assert.strictEqual(underCommand(page).length, 0, textOf(details(page)));
  });

  it('should say nothing of a record when the card shows only the path of the script', async (page) => {
    await onHostRun(page, false, null);
    assert.deepStrictEqual(underCommand(page).map(textOf),
      ['The panel gave no command for this card. Run this script on the host.']);
  });

  it('should not build the details again when only the record of a run changes', async (page) => {
    const entry = await onHostRun(page, true);
    entry.run = null;
    await page.poll();
    const before = details(page).querySelector('.copy');
    entry.run = { state: 'started', run: 1, started: '2026-12-24T12:29:00Z', same_card: true };
    await page.poll();
    assert(details(page).querySelector('.copy') === before, 'the details were built again');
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

  it('should say that an answer was not sent while another request runs, and keep the choice', async (page) => {
    await page.start();
    const release = page.holdAnswers();
    await page.openTab('addons');
    await page.click(page.tab('addons').querySelector('table').querySelector('.switch'));
    await page.openTab('inbox');
    await page.click(option(page, 2));
    await page.click(sendButton(page));
    assert.strictEqual(textOf(page.byId('card-status')),
      '! Another request of this page was still running, so this one was not sent. Press the button again.');
    assert.deepStrictEqual(page.writes.map(([path]) => path), ['/api/switch']);
    await release();
    await page.click(sendButton(page));
    assert.deepStrictEqual(page.writes.map(([path]) => path), ['/api/switch', '/api/answer']);
  });

  it('should not say "sent" in the place of a second request that was not sent', async (page) => {
    await page.start();
    await page.click(option(page, 2));
    const release = page.holdAnswers();
    await page.click(sendButton(page));
    await page.click(page.button(details(page), 'Later'));
    await release();
    assert.deepStrictEqual(page.writes.map(([path]) => path), ['/api/answer']);
    assert(textOf(page.byId('card-status')).includes('so this one was not sent'));
  });

  it('should ignore a second Enter while the answer is on its way', async (page) => {
    await page.start();
    await page.click(option(page, 2));
    const release = page.holdAnswers();
    await page.press('Enter');
    await page.press('Enter');
    assert.strictEqual(page.writes.length, 1);
    assert.strictEqual(textOf(page.byId('card-status')), '');
    await release();
  });
};
