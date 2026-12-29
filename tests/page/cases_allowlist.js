'use strict';

// The allowlist on the Add-ons tab: the block, and the dialog in which the owner changes the text, checks and saves it.

const assert = require('assert');
const fs = require('fs');
const path = require('path');
const { textOf } = require('./page');

const READ = '/api/allowlist';
const CHECK = '/api/allowlist/check';
const SAVE = '/api/allowlist/save';
const APPLY = '/api/allowlist/apply';
const APPLY_LABEL = 'Apply to open sessions';
const RUN = JSON.parse(fs.readFileSync(path.resolve(__dirname, '../fixtures/panel/allowlist-apply.json')));
const TEXT = '# --- Shop ---\nshop.example.com\n\n# --- Reports ---\nreports.example.com\n';
// The numbers of the lines with the headings, which are the values of the list of places.
const SHOP = '1';
const REPORTS = '4';
const FILE = {
  path: '/home/dev/lists/allowlist.txt',
  copies: '/home/dev/state/owner/allowlist-copies',
  reason: null,
  digest: '1'.repeat(64),
  text: TEXT,
  problems: []
};
const CHECKED = { changes: [], end_changed: false, problems: [], lines_on: 3, can_save: true };
const SAVED = { digest: '2'.repeat(64), copy: '/home/dev/state/owner/allowlist-copies/old.txt' };
const NEW_TEXT = `${TEXT}new.example.com\n`;
const UNSAVED = 'The text has changes that are not saved.';

async function openDialog(page, file = {}) {
  page.answers.set(READ, { ...FILE, ...file });
  page.answers.set(CHECK, CHECKED);
  page.answers.set(SAVE, SAVED);
  await page.start();
  await page.openTab('addons');
  await page.click(page.button(block(page), page.state.allowlist.reason ? 'View' : 'Edit'));
}

function block(page) {
  return page.tab('addons').querySelector('.allowlist');
}

function dialog(page) {
  return page.tab('addons').querySelector('dialog');
}

function field(page, tag) {
  return dialog(page).querySelector(tag);
}

function button(page, label) {
  return page.button(dialog(page), label);
}

// The bodies of the requests to `path`.
function sent(page, path) {
  return page.writes.filter(([address]) => address === path).map(([, body]) => body);
}

async function checkText(page, text) {
  await page.type(field(page, 'textarea'), text);
  await page.click(button(page, 'Check'));
}

// Adds a line with the field and the list of places. Without a `place` the choice stays as it is.
async function addAddress(page, address, place = field(page, 'select').value) {
  await page.type(field(page, 'input'), address);
  field(page, 'select').value = place;
  await page.click(button(page, 'Add to the text'));
}

function assertText(page, ...parts) {
  for (const part of parts) assert(textOf(dialog(page)).includes(part), `no "${part}" in: ${textOf(dialog(page))}`);
}

// What the owner can choose as the place of an address.
function places(page) {
  return field(page, 'select').querySelectorAll('option').map((option) => option.textContent);
}

// The restart comes while the text is not saved.
async function openWithDraft(page) {
  await openDialog(page);
  await page.type(field(page, 'textarea'), NEW_TEXT);
}

// The tab with a file that has the digest of the state. `run` is the last run that the state tells of.
async function openBlock(page, { run = null, problems = [] } = {}) {
  page.state.allowlist_apply = run;
  page.answers.set(READ, { ...FILE, digest: page.state.allowlist.digest, problems });
  await page.start();
  await page.openTab('addons');
}

function applyButton(page) {
  return page.button(block(page), APPLY_LABEL);
}

function wide(line, text, code = 'wide-range') {
  return { line, level: 'warning', code, text, value: null, other_line: null };
}

function assertBlock(page, ...parts) {
  const text = textOf(block(page));
  for (const part of parts) assert(text.includes(part), `no "${part}" in: ${text}`);
}

function assertNotInBlock(page, ...parts) {
  const text = textOf(block(page));
  for (const part of parts) assert(!text.includes(part), `"${part}" in: ${text}`);
}

module.exports = (it) => {
  it('should show the path, the lines switched on and the last change above the table', async (page) => {
    await page.start();
    await page.openTab('addons');
    const text = textOf(block(page));
    for (const part of ['/home/dev/lists/allowlist.txt', 'Lines switched on: 4', '2026']) {
      assert(text.includes(part), text);
    }
    const [first] = page.tab('addons').querySelectorAll('.allowlist, table');
    assert.strictEqual(first, block(page));
  });

  it('should offer only a look at a file that cannot be edited, and say why', async (page) => {
    page.state.allowlist.reason = 'symbolic-link';
    await openDialog(page, { reason: 'symbolic-link' });
    assert(textOf(block(page)).includes('the path is a symbolic link'));
    assertText(page, 'the path is a symbolic link');
    assert.strictEqual(field(page, 'textarea').readOnly, true);
    assert.strictEqual(field(page, 'textarea').value, TEXT);
    for (const label of ['Check', 'Save', 'Add to the text']) assert(!button(page, label).isShown(), label);
  });

  it('should say how to get an own file when the list is the one of the clone', async (page) => {
    page.state.allowlist.reason = 'file-of-the-clone';
    await openDialog(page, { reason: 'file-of-the-clone' });
    assertText(page, 'DEVENV_ALLOWLIST_FILE', '.env.local');
  });

  it('should show no text field for a file that cannot be read', async (page) => {
    page.state.allowlist = { ...page.state.allowlist, reason: 'missing', lines_on: null, changed: null };
    await openDialog(page, { reason: 'missing', text: null, digest: null, groups: [] });
    assert(!field(page, 'textarea').isShown());
    assertText(page, 'There is no file at this path');
  });

  it('should show no block without a summary of the allowlist', async (page) => {
    page.state.allowlist = null;
    await page.start();
    await page.openTab('addons');
    assert(!block(page).isShown());
  });

  it('should send only the digest of the shown file when it is applied to the open sessions', async (page) => {
    await openBlock(page);
    assertBlock(page, 'For all open sessions that use this file, in every project.',
      'A connection that is open already goes on until it ends.');
    applyButton(page).focus();
    page.state.allowlist_apply = { ...RUN, over: null, sessions: [{ ...RUN.sessions[1], outcome: 'running' }] };
    await page.click(applyButton(page));
    assert.deepStrictEqual(page.writes, [[APPLY, { digest: page.state.allowlist.digest }]]);
    assertBlock(page, 'The panel is applying the list…', 'devenv-shop-1a2b3c4d-claude-1 · … being applied');
    // The second press while it runs.
    assert.strictEqual(applyButton(page).getAttribute('aria-disabled'), 'true');
    assert(page.document.activeElement === applyButton(page), 'the focus is not on the button');
    await page.click(applyButton(page));
    assert.strictEqual(page.writes.length, 1);
    page.state.allowlist_apply = RUN;
    await page.poll();
    assert.strictEqual(applyButton(page).getAttribute('aria-disabled'), 'false');
    assertBlock(page, 'Applied: 1 of 2 (', '✓ applied, entries: 3', 'no address was found: old.example.com',
      'devenv-reports-5e6f7a8b-codex-1 · ! not applied: the session has no filter', 'Other open sessions: 1.');
    assertNotInBlock(page, 'The file has changed since then');
  });

  it('should offer nothing to apply for a file that cannot be edited here', async (page) => {
    page.state.allowlist.reason = 'file-of-the-clone';
    await openBlock(page);
    assert.strictEqual(block(page).querySelectorAll('button').length, 1);
    assertNotInBlock(page, APPLY_LABEL);
  });

  it('should name wide ranges and local networks and ask before they are applied', async (page) => {
    await openBlock(page, { problems: [
      wide(1, '10.0.0.0/8 # the office', 'local-network'), wide(1, '10.0.0.0/8 # the office'),
      wide(4, '203.0.0.0/8'), wide(5, 'shop.example.com', 'repeated')] });
    applyButton(page).focus();
    await page.click(applyButton(page));
    assert.deepStrictEqual(page.writes, []);
    assertBlock(page, 'opens local networks or very wide ranges', '10.0.0.0/8, 203.0.0.0/8');
    assertNotInBlock(page, 'the office', 'shop.example.com');
    await page.click(page.button(block(page), 'Do not apply'));
    assertNotInBlock(page, '10.0.0.0/8');
    assert.deepStrictEqual(page.writes, []);
    await page.click(applyButton(page));
    page.button(block(page), 'Apply with these entries').focus();
    await page.click(page.button(block(page), 'Apply with these entries'));
    assert.deepStrictEqual(page.writes, [[APPLY, { digest: page.state.allowlist.digest }]]);
    assertNotInBlock(page, '10.0.0.0/8');
    assert(page.document.activeElement === applyButton(page), 'the focus is not on the button');
  });

  it('should take the question back when the file changes', async (page) => {
    await openBlock(page, { problems: [wide(1, '10.0.0.0/8')] });
    await page.click(applyButton(page));
    page.state.allowlist.digest = '5'.repeat(64);
    await page.poll();
    assertNotInBlock(page, '10.0.0.0/8', 'Apply with these entries');
  });

  it('should apply nothing when the file is another one than the state said', async (page) => {
    await openBlock(page);
    page.answers.set(READ, { ...FILE, digest: '5'.repeat(64) });
    await page.click(applyButton(page));
    assert.deepStrictEqual(page.writes, []);
    assertBlock(page, 'The file has just changed, so nothing is applied.');
  });

  it('should ask for one more press when the file has changed since the last one', async (page) => {
    await openBlock(page, { run: RUN });
    page.state.allowlist.digest = '5'.repeat(64);
    await page.poll();
    assertBlock(page, 'The file has changed since then. Press “Apply to open sessions” again.');
  });

  it('should say why nothing was applied', async (page) => {
    await openBlock(page);
    for (const [run, text] of [
      [{ ...RUN, problem: 'no-docker', sessions: [] }, 'The panel does not find docker on its PATH'],
      [{ ...RUN, problem: 'docker-silent', sessions: [] }, 'Docker did not respond, so nothing is applied.'],
      [{ ...RUN, sessions: [] }, 'No open session uses this file.']
    ]) {
      page.state.allowlist_apply = run;
      await page.poll();
      assertBlock(page, text);
      assertNotInBlock(page, 'Applied:');
    }
    for (const [code, text] of [['allowlist-invalid', 'The file has a line with an error'],
      ['bad-request', 'The panel did not accept the request.']]) {
      page.answers.get(READ).problems = [wide(1, '10.0.0.0/8')];
      await page.click(applyButton(page));
      page.refusal = code;
      await page.click(page.button(block(page), 'Apply with these entries'));
      assertBlock(page, text);
    }
    // The first request of a press reads the file.
    page.refusal = 'not-found';
    await page.click(applyButton(page));
    assertBlock(page, 'This panel was started without an allowlist.');
  });

  it('should show the result when only the answer to the press was lost', async (page) => {
    await openBlock(page, { run: RUN });
    page.isAnswerLost = true;
    await page.click(applyButton(page));
    assertBlock(page, 'The panel did not respond.');
    await page.poll();
    assertBlock(page, 'The panel did not respond.');
    page.state.allowlist_apply = { ...RUN, started: '2026-12-24T12:31:00Z', sessions: [] };
    await page.poll();
    assertBlock(page, 'No open session uses this file.');
    assertNotInBlock(page, 'The panel did not respond.');
  });

  it('should not say that it applies the list while it reads the file', async (page) => {
    await openBlock(page);
    const release = page.holdAnswers();
    await page.click(applyButton(page));
    assertBlock(page, 'The panel is reading the file…');
    assertNotInBlock(page, 'The panel is applying the list…');
    await release();
    assert.strictEqual(page.writes.length, 1);
  });

  it('should point to the button for the open sessions after a save', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    await page.click(button(page, 'Save'));
    assertText(page, 'For the open ones, close this window and press “Apply to open sessions”.');
  });

  it('should put an address at the end of the chosen group and save nothing', async (page) => {
    await openDialog(page);
    await addAddress(page, ' new.example.com ', SHOP);
    assert.strictEqual(field(page, 'textarea').value,
      '# --- Shop ---\nshop.example.com\nnew.example.com\n\n# --- Reports ---\nreports.example.com\n');
    assert.strictEqual(field(page, 'input').value, '');
    assert.deepStrictEqual(page.writes, []);
  });

  for (const [what, before, after] of [
    ['with a line break at the end', TEXT, NEW_TEXT],
    ['without a line break at the end', 'shop.example.com', 'shop.example.com\nnew.example.com'],
    ['with blank lines at the end', 'shop.example.com\n\n\n', 'shop.example.com\nnew.example.com\n\n\n'],
    ['that is empty', '', 'new.example.com\n']
  ]) {
    it(`should put an address at the end of a text ${what}`, async (page) => {
      await openDialog(page);
      await page.type(field(page, 'textarea'), before);
      await addAddress(page, 'new.example.com', '');
      assert.strictEqual(field(page, 'textarea').value, after);
    });
  }

  it('should add the address with Enter in its field', async (page) => {
    await openDialog(page);
    await page.type(field(page, 'input'), 'new.example.com');
    await page.press('Enter');
    assert.strictEqual(field(page, 'textarea').value, NEW_TEXT);
  });

  for (const [what, text] of [
    ['is gone from the text', 'shop.example.com\n'],
    ['stands in the text twice now', `# --- Shop ---\nother.example.com\n${TEXT}`]
  ]) {
    it(`should ask for the place again when the heading of the chosen group ${what}`, async (page) => {
      await openDialog(page);
      field(page, 'select').value = SHOP;
      await page.type(field(page, 'textarea'), text);
      assert.strictEqual(places(page)[0], 'choose a place again');
      await addAddress(page, 'new.example.com');
      assert.strictEqual(field(page, 'textarea').value, text);
      assertText(page, 'Choose the place again');
      await addAddress(page, 'new.example.com', '');
      assert(field(page, 'textarea').value.endsWith('\nnew.example.com\n'));
    });
  }

  it('should find the end of a group by the headings that the text has now', async (page) => {
    await openDialog(page);
    field(page, 'select').value = SHOP;
    const between = TEXT.replace('\n\n', '\n# --- Between ---\nb.example.com\n\n');
    await page.type(field(page, 'textarea'), `# first\n${between}`);
    assert.deepStrictEqual(places(page), ['the end of the file', 'Shop', 'Between', 'Reports']);
    await addAddress(page, 'new.example.com');
    assert(field(page, 'textarea').value.startsWith(
      '# first\n# --- Shop ---\nshop.example.com\nnew.example.com\n# --- Between ---\nb.example.com\n'));
  });

  it('should take no row of dashes for a heading', async (page) => {
    await openDialog(page, { text: `# ---------\n#--- - ---\n${TEXT}` });
    assert.deepStrictEqual(places(page), ['the end of the file', 'Shop', 'Reports']);
  });

  it('should tell two equal headings apart by their lines and keep the chosen one', async (page) => {
    await openDialog(page, { text: `${TEXT}\n# --- Shop ---\nlast.example.com\n` });
    assert.deepStrictEqual(places(page), ['the end of the file', 'Shop (line 1)', 'Reports', 'Shop (line 7)']);
    field(page, 'select').value = '7';
    await page.type(field(page, 'textarea'), `# first\n${field(page, 'textarea').value}`);
    await addAddress(page, 'new.example.com');
    assert(field(page, 'textarea').value.endsWith('\n# --- Shop ---\nlast.example.com\nnew.example.com\n'));
  });

  it('should scroll to an added line and leave the focus in the field of the address', async (page) => {
    const group = `# --- Shop ---\n${'shop.example.com\n'.repeat(300)}`;
    await openDialog(page, { text: `${group}${'reports.example.com\n'.repeat(300)}# --- Reports ---\n` });
    await addAddress(page, 'new.example.com', SHOP);
    const text = field(page, 'textarea');
    const number = text.value.split('\n').indexOf('new.example.com') + 1;
    assert(number > 500 && text.isLineInView(number), `line ${number} is not in view`);
    assert.strictEqual(page.document.activeElement, field(page, 'input'));
  });

  it('should open at the top of a long text', async (page) => {
    await openDialog(page, { text: 'shop.example.com\n'.repeat(800) });
    const text = field(page, 'textarea');
    assert.strictEqual(page.document.activeElement, text);
    assert.deepStrictEqual([text.scrollTop, text.selectionStart, text.selectionEnd], [0, 0, 0]);
  });

  it('should send the text and the digest of the file with a check, and write nothing', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    assert.deepStrictEqual(page.writes, [[CHECK, { text: NEW_TEXT, digest: FILE.digest }]]);
  });

  it('should show the problems, what the filter reads and the changes that a check answers', async (page) => {
    await openDialog(page);
    page.answers.set(CHECK, {
      ...CHECKED,
      can_save: false,
      changes: [{ sign: 'removed', line: 5, text: 'reports.example.com' }, { sign: 'added', line: 6, text: '' }],
      problems: [
        { line: 7, level: 'error', code: 'space-inside', text: 'a.example b.example', value: 'a.exampleb.example',
          other_line: null },
        { line: 9, level: 'warning', code: 'repeated', text: 'x.example.com', value: null, other_line: 2 }]
    });
    await checkText(page, NEW_TEXT);
    assertText(page, '✗ error · Line 7', 'The filter reads: a.exampleb.example', '! warning · Line 9',
      'on line 2 already', '− line 5 reports.example.com', '+ line 6 (empty line)', 'after the save: 3');
    assert.strictEqual(button(page, 'Save').disabled, true);
  });

  it('should keep Save closed until a check without errors', async (page) => {
    await openDialog(page);
    assert.strictEqual(button(page, 'Save').disabled, true);
    await page.type(field(page, 'textarea'), NEW_TEXT);
    assert.strictEqual(button(page, 'Save').disabled, true);
    await page.click(button(page, 'Check'));
    assert.strictEqual(button(page, 'Save').disabled, false);
  });

  it('should drop the check at any edit', async (page) => {
    await openDialog(page);
    page.answers.set(CHECK, { ...CHECKED, changes: [{ sign: 'added', line: 6, text: 'new.example.com' }] });
    await checkText(page, NEW_TEXT);
    assertText(page, '+ line 6');
    await page.type(field(page, 'textarea'), `${NEW_TEXT}other.example.com\n`);
    assert(!textOf(dialog(page)).includes('+ line 6'));
    await page.click(button(page, 'Save'));
    assert.deepStrictEqual(sent(page, SAVE), []);
  });

  it('should drop the check when an address is added', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    await addAddress(page, 'other.example.com', '');
    assert.strictEqual(button(page, 'Save').disabled, true);
  });

  it('should ignore the answer to a check of a text that changed meanwhile, also when it is back', async (page) => {
    await openDialog(page);
    await page.type(field(page, 'textarea'), NEW_TEXT);
    const release = page.holdAnswers();
    await page.click(button(page, 'Check'));
    await page.type(field(page, 'textarea'), 'other.example.com\n');
    await page.type(field(page, 'textarea'), NEW_TEXT);
    await release();
    assert.strictEqual(button(page, 'Save').disabled, true);
    assert(!textOf(dialog(page)).includes('Checked'));
  });

  it('should ignore the answer to a check of a dialog that was closed and opened again', async (page) => {
    await openDialog(page);
    const release = page.holdAnswers();
    await page.click(button(page, 'Check'));
    await page.click(button(page, 'Close'));
    await page.click(page.button(block(page), 'Edit'));
    await release();
    assert(!textOf(dialog(page)).includes('Checked'));
    assert.strictEqual(field(page, 'textarea').value, TEXT);
  });

  it('should save the text that was checked with the digest of the file', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    // Without the event of an edit: what counts is the text that was checked.
    field(page, 'textarea').value = 'never.checked.example.com\n';
    await page.click(button(page, 'Save'));
    assert.deepStrictEqual(sent(page, SAVE), [{ text: NEW_TEXT, digest: FILE.digest }]);
  });

  it('should go on from the saved file after a save', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    await page.click(button(page, 'Save'));
    assertText(page, '✓ Saved.', SAVED.copy);
    assert.strictEqual(button(page, 'Save').disabled, true);
    await page.click(button(page, 'Check'));
    assert.strictEqual(sent(page, CHECK)[1].digest, SAVED.digest);
    await page.click(button(page, 'Close'));
    assert(!dialog(page).open);
  });

  it('should keep a change that was made while the save ran', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    const release = page.holdAnswers();
    await page.click(button(page, 'Save'));
    await page.type(field(page, 'textarea'), 'later.example.com\n');
    await release();
    assert.strictEqual(field(page, 'textarea').value, 'later.example.com\n');
    await page.escape();
    assertText(page, UNSAVED);
  });

  it('should keep the text and say so when the file changed meanwhile', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    page.refusal = 'allowlist-changed';
    await page.click(button(page, 'Save'));
    assertText(page, 'The file is not as it was when this window read it');
    assert.strictEqual(field(page, 'textarea').value, NEW_TEXT);
    assert.strictEqual(button(page, 'Save').disabled, true);
  });

  it('should keep the text, the focus and the check over a new state and a change of the language', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    const text = field(page, 'textarea');
    text.focus();
    page.state.allowlist.lines_on = 99;
    page.state.switches.baseline = true;
    await page.poll();
    assert.strictEqual(page.document.activeElement, text);
    await page.chooseLanguage('ru');
    assert.strictEqual(field(page, 'textarea'), text);
    assert.strictEqual(text.value, NEW_TEXT);
    assertText(page, 'Проверено');
    assert.strictEqual(button(page, 'Сохранить').disabled, false);
  });

  it('should keep the chosen place over a change of the language', async (page) => {
    await openDialog(page);
    field(page, 'select').value = REPORTS;
    await page.chooseLanguage('ru');
    assert.strictEqual(field(page, 'select').value, REPORTS);
  });

  it('should leave the keys of the page off while the dialog is open', async (page) => {
    await openDialog(page);
    field(page, 'textarea').focus();
    await page.press('?');
    assert(page.tab('addons').isShown());
    await page.click(button(page, 'Close'));
    await page.press('?');
    assert(page.tab('help').isShown());
  });

  for (const [what, leave] of [['Escape', (page) => page.escape()],
    ['an Escape that the page cannot stop', (page) => page.escape(true)],
    ['Close', (page) => page.click(button(page, 'Close'))]]) {
    it(`should ask before ${what} drops an unsaved text`, async (page) => {
      await openDialog(page);
      await page.type(field(page, 'textarea'), NEW_TEXT);
      await leave(page);
      assert(dialog(page).open);
      assertText(page, UNSAVED);
      assert.strictEqual(field(page, 'textarea').value, NEW_TEXT);
      await page.click(button(page, 'Keep editing'));
      assert(!textOf(dialog(page)).includes(UNSAVED));
      await leave(page);
      await page.click(button(page, 'Drop the changes and close'));
      assert(!dialog(page).open);
    });
  }

  it('should close at once without a change and put the focus on the button of the block', async (page) => {
    await openDialog(page);
    await page.escape();
    assert(!dialog(page).open);
    assert.strictEqual(page.document.activeElement, page.button(block(page), 'Edit'));
  });

  it('should read the file again at the next opening', async (page) => {
    await openDialog(page);
    await page.click(button(page, 'Close'));
    page.answers.set(READ, { ...FILE, text: 'other.example.com\n' });
    await page.click(page.button(block(page), 'Edit'));
    assert.strictEqual(field(page, 'textarea').value, 'other.example.com\n');
  });

  it('should say why the text cannot be read', async (page) => {
    page.refusal = 'not-found';
    await openDialog(page);
    assertText(page, 'started without an allowlist');
    await page.click(button(page, 'Close'));
    assert(!dialog(page).open);
  });

  it('should show markup in the path, the lines and the headings as text', async (page) => {
    const markup = '<img src=x onerror=alert(1)>';
    await openDialog(page, { path: markup, text: `# --- ${markup} ---\n`,
      problems: [{ line: 1, level: 'warning', code: 'bad-name', text: markup, value: markup, other_line: null }] });
    page.answers.set(CHECK, { ...CHECKED, changes: [{ sign: 'added', line: 1, text: markup }] });
    assertText(page, markup);
    assert.strictEqual(places(page)[1], markup);
    await page.click(button(page, 'Check'));
    assertText(page, `+ line 1 ${markup}`);
    assert.strictEqual(page.document.querySelectorAll('img').length, 0);
  });

  /* A long result */

  it('should show the first 500 items of a list and name the number of the others', async (page) => {
    const many = Array.from({ length: 131070 }, (_, index) => ({ sign: 'added', line: index + 2, text: '' }));
    const errors = many.slice(0, 501).map(({ line }) =>
      ({ line, level: 'error', code: 'port', text: 'x:1', value: null, other_line: null }));
    const warnings = errors.slice(1).map((error) => ({ ...error, level: 'warning' }));
    await openDialog(page);
    page.answers.set(CHECK, { ...CHECKED, can_save: false, changes: many, problems: [...errors, ...warnings] });
    await checkText(page, `shop.example.com\n${'\n'.repeat(131000)}`);
    const shown = ['errors', 'changes', 'warnings'].map((name) =>
      dialog(page).querySelector(`.allowlist-${name}`).elements.map((item) => item.textContent));
    assert.deepStrictEqual(shown.map((items) => items.length), [501, 501, 500]);
    assert.strictEqual(shown[0][500], 'and 1 more are not shown');
    assert.strictEqual(shown[1][500], 'and 130570 more are not shown');
    assertText(page, 'Errors (501)', 'What changes in the file (131070)', 'Warnings (500)');
    await page.click(button(page, 'Close'));
    await page.click(button(page, 'Drop the changes and close'));
    assert(!dialog(page).open);
  });

  it('should offer the first 500 headings and name the number of the others', async (page) => {
    await openDialog(page, { text: '# --- a ---\n'.repeat(502) });
    assert.strictEqual(places(page).length, 502);
    assert.strictEqual(places(page)[501], 'and 2 more are not shown');
  });

  /* From a line of the result to the text */

  it('should select the line that an error, a warning or an added line names', async (page) => {
    const lines = Array.from({ length: 900 }, (_, index) => `host-${index + 1}.example.com`);
    const problem = { code: 'port', text: '', value: null, other_line: null };
    await openDialog(page);
    page.answers.set(CHECK, {
      ...CHECKED,
      can_save: false,
      problems: [{ ...problem, line: 804, level: 'error' }, { ...problem, line: 1, level: 'warning' }],
      changes: [{ sign: 'removed', line: 3, text: 'x' }, { sign: 'added', line: 900, text: 'y' }]
    });
    await checkText(page, lines.join('\n'));
    const text = field(page, 'textarea');
    for (const [label, number] of [['Line 804', 804], ['Line 1', 1], ['line 900', 900]]) {
      await page.click(button(page, label));
      assert.strictEqual(text.value.slice(text.selectionStart, text.selectionEnd), lines[number - 1]);
      assert(text.isLineInView(number), label);
      assert.strictEqual(page.document.activeElement, text);
    }
    assertText(page, '− line 3');
    assert(!dialog(page).querySelectorAll('button').some((node) => node.textContent === 'line 3'));
    await page.type(text, 'other.example.com\n');
    assert(!textOf(dialog(page)).includes('Line 804'));
  });

  it('should name no line to go to when no line is switched on', async (page) => {
    await openDialog(page);
    page.answers.set(CHECK, { ...CHECKED, can_save: false, problems: [
      { line: null, level: 'error', code: 'no-lines-on', text: '', value: null, other_line: null }] });
    await checkText(page, '');
    assertText(page, 'No line is switched on');
    assert.strictEqual(dialog(page).querySelector('.allowlist-errors').querySelectorAll('button').length, 0);
  });

  /* A save of which the end is not known */

  for (const [what, leave] of [['Escape', (page) => page.escape()],
    ['Close', (page) => page.click(button(page, 'Close'))]]) {
    it(`should ask before ${what} while a save runs, also when the field is back at the old text`, async (page) => {
      await openDialog(page);
      await checkText(page, NEW_TEXT);
      const release = page.holdAnswers();
      await page.click(button(page, 'Save'));
      await page.type(field(page, 'textarea'), TEXT);
      await leave(page);
      assert(dialog(page).open);
      assertText(page, 'A save is still running. It can still finish when you leave now');
      await release();
      // The file has the sent text now, so the old one in the field is a change.
      assertText(page, UNSAVED, '✓ Saved.');
      await page.click(button(page, 'Keep editing'));
      assert.strictEqual(field(page, 'textarea').value, TEXT);
    });
  }

  it('should ask no more when the save is done with the text of the field', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    const release = page.holdAnswers();
    await page.click(button(page, 'Save'));
    assertText(page, 'The text that you checked is being saved.');
    await page.escape();
    assertText(page, 'A save is still running');
    await release();
    assert(!textOf(dialog(page)).includes('Keep editing'));
    await page.escape();
    assert(!dialog(page).open);
  });

  it('should find its text in the file when the answer to a save got lost, and keep a later edit', async (page) => {
    const later = `${NEW_TEXT}later.example.com\n`;
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    page.isAnswerLost = true;
    page.answers.set(READ, { ...FILE, text: NEW_TEXT, digest: SAVED.digest });
    const release = page.holdAnswers();
    await page.click(button(page, 'Save'));
    await page.type(field(page, 'textarea'), later);
    await release();
    assertText(page, '✓ Saved: the panel did not respond, but the file holds the text that you sent');
    assert.strictEqual(field(page, 'textarea').value, later);
    await page.click(button(page, 'Check'));
    assert.deepStrictEqual(sent(page, CHECK)[1], { text: later, digest: SAVED.digest });
    await page.type(field(page, 'textarea'), NEW_TEXT);
    await page.escape();
    assert(!dialog(page).open);
  });

  it('should say that the end of a save is not known when the file has another text', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    page.isAnswerLost = true;
    await page.click(button(page, 'Save'));
    assertText(page, 'it is not known whether your text is saved');
    assert.strictEqual(field(page, 'textarea').value, NEW_TEXT);
    assert.strictEqual(button(page, 'Save').disabled, true);
    await page.escape();
    assertText(page, UNSAVED);
  });

  it('should ask before it drops the old text while the end of a save is not known', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    page.isAnswerLost = true;
    await page.click(button(page, 'Save'));
    // Also after a check: the file is still the old one then, and the save can come after it.
    await checkText(page, TEXT);
    await page.click(button(page, 'Close'));
    assert(dialog(page).open);
    assertText(page, 'It is not known whether the text that you sent is saved');
    await page.click(button(page, 'Drop the changes and close'));
    assert(!dialog(page).open);
    await page.click(page.button(block(page), 'Edit'));
    await page.escape();
    assert(!dialog(page).open);
  });

  it('should ask no more after a later save has an answer', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    page.isAnswerLost = true;
    await page.click(button(page, 'Save'));
    await checkText(page, 'later.example.com\n');
    await page.click(button(page, 'Save'));
    assertText(page, '✓ Saved.');
    await page.escape();
    assert(!dialog(page).open);
  });

  for (const [what, isAnswerLost] of [['', false], [' whose answer got lost', true]]) {
    it(`should keep the warnings of the text in view after a save${what}`, async (page) => {
      const warning = { line: 2, level: 'warning', code: 'repeated', text: 'x:1', value: null, other_line: 1 };
      await openDialog(page);
      page.answers.set(CHECK, { ...CHECKED, problems: [warning] });
      await checkText(page, NEW_TEXT);
      page.answers.set(READ, { ...FILE, text: NEW_TEXT, digest: SAVED.digest, problems: [warning] });
      page.isAnswerLost = isAnswerLost;
      await page.click(button(page, 'Save'));
      assertText(page, '✓ Saved', 'Warnings (1)', 'on line 1 already');
      await page.type(field(page, 'textarea'), 'later.example.com\n');
      assert(!textOf(dialog(page)).includes('Warnings'));
    });
  }

  it('should take no other check while it reads the file after a lost answer', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    page.isAnswerLost = true;
    const release = page.holdAnswers();
    await page.click(button(page, 'Save'));
    const releaseRead = page.holdAnswers();
    await release();
    assertText(page, 'The page reads the file again');
    assert.strictEqual(button(page, 'Check').disabled, true);
    await releaseRead();
    assert.strictEqual(button(page, 'Check').disabled, false);
  });

  /* The panel was started again */

  it('should keep the draft when a read of the state is refused, and hide the page after the dialog', async (page) => {
    await openWithDraft(page);
    page.restartPanel();
    await page.quiet();
    assertText(page, 'The panel does not accept this page any more', 'devenv panel');
    assert.strictEqual(field(page, 'textarea').value, NEW_TEXT);
    assert.strictEqual(button(page, 'Check').disabled, true);
    assert(page.byId('no-token').isShown());
    await page.click(button(page, 'Close'));
    await page.click(button(page, 'Drop the changes and close'));
    assert(!page.byId('app').isShown());
    assert(page.byId('no-token').isShown());
    await page.openNewAddress();
    assert(page.byId('app').isShown());
    await page.click(page.button(block(page), 'Edit'));
    assert.strictEqual(field(page, 'textarea').value, TEXT);
  });

  for (const label of ['Check', 'Save']) {
    it(`should keep the draft when a press on ${label} is refused, and go on after the new address`, async (page) => {
      await openWithDraft(page);
      if (label === 'Save') await page.click(button(page, 'Check'));
      page.restartPanel();
      await page.click(button(page, label));
      assertText(page, 'The panel does not accept this page any more');
      assert.strictEqual(field(page, 'textarea').value, NEW_TEXT);
      await page.openNewAddress();
      assert(!textOf(dialog(page)).includes('does not accept'));
      assert(!page.byId('no-token').isShown());
      assert.strictEqual(field(page, 'textarea').value, NEW_TEXT);
      await page.click(button(page, 'Check'));
      await page.click(button(page, 'Save'));
      assertText(page, '✓ Saved.');
    });
  }

  it('should say both when the answer to a save got lost and the panel was started again', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    page.isAnswerLost = true;
    const release = page.holdAnswers();
    await page.click(button(page, 'Save'));
    page.restartPanel();
    await release();
    assertText(page, 'does not accept this page any more', 'it is not known whether your text is saved');
    assert.strictEqual(field(page, 'textarea').value, NEW_TEXT);
  });

  for (const label of ['Check', 'Edit']) {
    it(`should keep the new key when the refusal of the old one comes late, after ${label}`, async (page) => {
      await openDialog(page);
      if (label === 'Edit') await page.click(button(page, 'Close'));
      page.restartPanel();
      const release = page.holdRefusals();
      await page.click(label === 'Edit' ? page.button(block(page), 'Edit') : button(page, 'Check'));
      await page.poll().catch(() => {}); // the poll is refused at once: it reads nothing
      assertText(page, 'does not accept this page any more');
      await page.openNewAddress();
      await release();
      assertText(page, 'The page had an old key');
      assert(!textOf(dialog(page)).includes('does not accept'));
      assert(!page.byId('no-token').isShown());
      await page.poll();
      if (label === 'Check') {
        await page.click(button(page, 'Check'));
        assertText(page, 'Checked');
      }
    });
  }

  /* One write at a time */

  it('should say that a check was not sent while a switch is being saved, and keep the last check', async (page) => {
    await openDialog(page);
    await checkText(page, NEW_TEXT);
    const release = page.holdAnswers();
    // The nodes behind the dialog take a click here, as before it was opened.
    await page.click(page.tab('addons').querySelector('table').querySelector('.switch'));
    const writes = page.writes.length;
    for (const label of ['Check', 'Save']) {
      await page.click(button(page, label));
      assertText(page, 'Another request of this page was still running');
      assert.strictEqual(button(page, 'Save').disabled, false);
    }
    assert.strictEqual(page.writes.length, writes);
    await release();
    await page.click(button(page, 'Save'));
    assertText(page, '✓ Saved.');
  });

  it('should keep Check closed while the last check runs, also after an edit and a new opening', async (page) => {
    await openDialog(page);
    const release = page.holdAnswers();
    await page.click(button(page, 'Check'));
    await page.type(field(page, 'textarea'), NEW_TEXT);
    assert.strictEqual(button(page, 'Check').disabled, true);
    await page.click(button(page, 'Close'));
    await page.click(button(page, 'Drop the changes and close'));
    await page.click(page.button(block(page), 'Edit'));
    assert.strictEqual(button(page, 'Check').disabled, true);
    await release();
    assert.strictEqual(button(page, 'Check').disabled, false);
  });

  for (const [place, path] of [['table', '/api/switch'], ['.gh', '/api/gh-auto']]) {
    it(`should say at a switch in "${place}" that another request was still running`, async (page) => {
      await openDialog(page);
      const release = page.holdAnswers();
      await page.click(button(page, 'Check'));
      await page.click(button(page, 'Close'));
      await page.click(page.tab('addons').querySelector(place).querySelector('.switch'));
      const places = () => ['.status', '.gh'].filter((selector) =>
        textOf(page.tab('addons').querySelector(selector)).includes('Another request of this page was still running'));
      const expected = [place === '.gh' ? '.gh' : '.status'];
      assert.deepStrictEqual(places(), expected);
      await release();
      assert.strictEqual(sent(page, path).length, 0);
      assert.deepStrictEqual(places(), expected);
    });
  }

  it('should keep the result of a tool when a press on the switch for gh was not sent', async (page) => {
    await openDialog(page);
    await page.click(button(page, 'Close'));
    const tab = page.tab('addons');
    page.refusal = 'state-unreadable';
    await page.click(tab.querySelector('table').querySelector('.switch'));
    const said = textOf(tab.querySelector('.status'));
    assert.notStrictEqual(said, '');
    await page.click(page.button(block(page), 'Edit'));
    const release = page.holdAnswers();
    await page.click(button(page, 'Check'));
    await page.click(button(page, 'Close'));
    await page.click(tab.querySelector('.gh').querySelector('.switch'));
    assert.strictEqual(textOf(tab.querySelector('.status')), said);
    await release();
  });

  it('should not say "saved" in the place of a switch that was not sent', async (page) => {
    await page.start();
    await page.openTab('addons');
    const switches = page.tab('addons').querySelectorAll('[data-focus-key]')
      .filter((node) => node.dataset.focusKey.startsWith('switch:') && !node.disabled &&
        node.getAttribute('aria-pressed') !== 'true');
    const release = page.holdAnswers();
    await page.click(switches[0]);
    await page.click(switches[1]);
    await release();
    assert.strictEqual(sent(page, '/api/switch').length, 1);
    assert(textOf(page.tab('addons')).includes('Another request of this page was still running'));
  });
};
