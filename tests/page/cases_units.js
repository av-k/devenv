'use strict';

// The parts of the panel with a script of their own: the page goes on when one of them fails, and says what the
// server could not read.

const assert = require('assert');
const { textOf } = require('./page');

const FAILED = '! This part of the panel failed. The other parts work.';
const PROBLEMS = {
  failed: '! The panel could not read the data of this part.',
  'too-big': '! The data of this part is over its size limit, so it is not shown.',
  'not-read': '! The data of this part has not been read yet.',
  slow: '! Reading the data of this part takes long. What stands here can be old.'
};

function fail(value = new Error('the probe fails')) {
  return () => {
    throw value;
  };
}

// The page with the probe unit, on its tab.
async function onProbeTab(page) {
  await page.start({ withProbe: true });
  await page.openTab('probe');
}

// Makes one function of the probe throw, and makes the page call it.
const BREAK = {
  render: async (page, value) => {
    page.probe.render = fail(value);
    await page.poll();
  },
  count: async (page, value) => {
    page.probe.count = fail(value);
    await page.poll();
  },
  open: async (page, value) => {
    page.probe.open = fail(value);
    await page.openPart('probe', 'part');
  }
};

// The console got what the probe threw, once.
function takeConsoleError(page, call) {
  assert.strictEqual(page.consoleErrors.length, 1, page.consoleErrors.join('\n'));
  assert(page.consoleErrors[0].startsWith(`The part "probe" failed in ${call}():`), page.consoleErrors[0]);
  page.consoleErrors.length = 0;
}

function failureLine(page) {
  return textOf(page.tab('probe').querySelector('.callout.bad'));
}

// The page still reads the state and shows what is new in it.
async function assertGoesOn(page) {
  for (const name of ['next-shop', 'last-shop']) {
    page.state.workspace.name = name;
    await page.poll();
    assert.strictEqual(textOf(page.byId('workspace-name')), name);
  }
}

module.exports = (it) => {
  for (const call of ['render', 'count', 'open']) {
    it(`should go on reading the state after ${call}() of a unit throws`, async (page) => {
      await onProbeTab(page);
      await BREAK[call](page);
      await assertGoesOn(page);
      takeConsoleError(page, call);
    });

    it(`should show the failure line of a unit whose ${call}() throws`, async (page) => {
      await onProbeTab(page);
      assert.strictEqual(failureLine(page), '');
      await BREAK[call](page);
      assert.strictEqual(failureLine(page), FAILED);
      takeConsoleError(page, call);
    });
  }

  it('should go on reading the state after a unit throws a value that is not an Error', async (page) => {
    await onProbeTab(page);
    // It has no text, so even writing it into a message throws.
    await BREAK.render(page, Object.create(null));
    await assertGoesOn(page);
    takeConsoleError(page, 'render');
  });

  it('should show the failure line for a thrown value that is not an Error', async (page) => {
    await onProbeTab(page);
    await BREAK.render(page, Object.create(null));
    assert.strictEqual(failureLine(page), FAILED);
    takeConsoleError(page, 'render');
  });

  it('should go on reading the state after a state that the page cannot show', async (page) => {
    await page.start();
    const { workspace } = page.state;
    page.state.workspace = null;
    await page.poll();
    // The page has no line for this: the error goes to the browser, and what was in view stays there.
    const [error, ...others] = page.uncaught.splice(0);
    assert.deepStrictEqual(others, []);
    assert(error && error.name === 'TypeError' && error.message.includes("'name'"), `another error: ${error}`);
    assert.strictEqual(textOf(page.byId('workspace-name')), 'shop');
    assert(textOf(page.byId('card-list')).includes(page.state.cards[0].card.title));
    page.state.workspace = workspace;
    await assertGoesOn(page);
  });

  it('should keep the other tabs working when a unit failed', async (page) => {
    await onProbeTab(page);
    await BREAK.count(page);
    await BREAK.render(page);
    await page.openTab('addons');
    assert(textOf(page.tab('addons')).includes('Session self-test'));
    assert(!textOf(page.tab('addons')).includes(FAILED));
    await page.openTab('conveyor');
    assert(textOf(page.tab('conveyor')).includes('UX-5. Session self-test'));
    assert(!textOf(page.tab('conveyor')).includes(FAILED));
    assert.strictEqual(textOf(page.byId('tab-conveyor')), 'Conveyor waiting for you: 1');
    assert.strictEqual(page.consoleErrors.length, 2);
    page.consoleErrors.length = 0;
  });

  it('should keep the inbox working when a unit failed', async (page) => {
    await onProbeTab(page);
    await BREAK.count(page);
    await BREAK.render(page);
    await page.openTab('inbox');
    page.state.cards[0].card.title = 'A new title';
    await page.poll();
    assert(textOf(page.byId('card-details')).includes('A new title'));
    await page.click(page.byId('card-details').querySelector('[data-number="2"]'));
    await page.click(page.byId('card-details').querySelector('.send'));
    assert.strictEqual(page.writes.length, 1);
    assert.strictEqual(page.consoleErrors.length, 2);
    page.consoleErrors.length = 0;
  });

  for (const call of ['render', 'count']) {
    it(`should take the failure line away when ${call}() works again`, async (page) => {
      await onProbeTab(page);
      await BREAK[call](page);
      page.probe[call] = () => {};
      await page.poll();
      assert.strictEqual(failureLine(page), '');
      assert(textOf(page.tab('probe')).includes('probe drawn'));
      takeConsoleError(page, call);
    });
  }

  it('should take the failure line away when open() works again', async (page) => {
    await onProbeTab(page);
    await BREAK.open(page);
    assert.strictEqual(failureLine(page), FAILED);
    page.probe.open = () => {};
    await page.openPart('probe', 'second part');
    assert(textOf(page.tab('probe')).includes('probe shows second part'), textOf(page.tab('probe')));
    assert.strictEqual(failureLine(page), '');
    takeConsoleError(page, 'open');
  });

  it('should tell the console each error of a unit once', async (page) => {
    await onProbeTab(page);
    await BREAK.render(page);
    await page.poll();
    await page.poll();
    takeConsoleError(page, 'render');
  });

  for (const [problem, line] of Object.entries(PROBLEMS)) {
    it(`should show the problem line and no count for a unit that is ${problem} without data`, async (page) => {
      await page.start();
      await page.openTab('conveyor');
      const count = page.byId('tab-conveyor').querySelector('.badge');
      assert.strictEqual(textOf(count), 'waiting for you: 1');
      page.state.units.conveyor = { data: null, read_at: null, problem };
      await page.poll();
      assert.strictEqual(textOf(page.tab('conveyor').querySelector('.callout.warn')), line);
      assert.strictEqual(count.isShown(), false, `the count is in view: "${count.textContent}"`);
    });
  }

  it('should keep the last value of a slow unit in view, under the problem line', async (page) => {
    await page.start();
    await page.openTab('conveyor');
    page.state.units.conveyor.problem = 'slow';
    await page.poll();
    assert.strictEqual(textOf(page.tab('conveyor').querySelector('.callout.warn')), PROBLEMS.slow);
    assert(textOf(page.tab('conveyor')).includes('UX-5. Session self-test'));
  });
};
