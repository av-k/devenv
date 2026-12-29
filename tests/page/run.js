'use strict';

// Runs the cases of the page's behaviour, one after another, each on a page of its own.
// tests/test_panel_page_behaviour.py calls it:
//   node run.js --list      prints the names of all cases, as JSON
//   node run.js             reads index.html, as the server sends it, from the standard input, runs all cases and
//                           prints one line of JSON for each: {"name": ..., "failure": null or a text}
// A case also fails when its page has an error that the case did not take. An error that comes after the check of its
// case fails a later case or, when the last one is over, ends node with an error.

const assert = require('assert');
const fs = require('fs');
const { inspect } = require('util');
const { Page } = require('./page');

const CASE_FILES = ['./cases_units', './cases_inbox', './cases_addons', './cases_activity', './cases_texts',
  './cases_allowlist'];
const CASE_MS = 3000;

const cases = new Map();
for (const file of CASE_FILES) {
  require(file)((name, body) => {
    assert(!cases.has(name), `two cases have the name "${name}"`);
    cases.set(name, body);
  });
}

const WHEN = 'during this case or after the one before it';
const pages = []; // of all cases so far: an error that comes late lands in one of them

// The errors of the page that nothing has taken, each only once.
function takeErrors(page) {
  return [...page.uncaught.splice(0), ...page.consoleErrors.splice(0)];
}

async function run(body, page) {
  try {
    await body(page);
  } finally {
    await page.quiet();
  }
  assert.deepStrictEqual(page.uncaught, [], `errors that the page did not catch, ${WHEN}`);
  assert.deepStrictEqual(page.consoleErrors, [], `errors on the console of the page, ${WHEN}`);
}

// The case, or an error when it waits for what never comes.
async function runInTime(body, page) {
  let timer;
  const late = new Promise((resolve, reject) => {
    timer = setTimeout(() => reject(new Error(`the case did not end in ${CASE_MS} ms`)), CASE_MS);
  });
  try {
    await Promise.race([run(body, page), late]);
  } finally {
    clearTimeout(timer);
  }
}

async function runAll() {
  const markup = fs.readFileSync(0, 'utf8');
  process.on('unhandledRejection', (error) => pages[pages.length - 1].uncaught.push(error));
  // When node has nothing left to wait for: the last moment at which an error can have come.
  process.on('exit', () => {
    const late = pages.flatMap(takeErrors);
    if (!late.length) return;
    console.error('errors of a page that came after the check of its case:', late);
    process.exitCode = 1;
  });
  for (const [name, body] of cases) {
    pages.push(new Page(markup));
    let failure = null;
    try {
      await runInTime(body, pages[pages.length - 1]);
    } catch (error) {
      failure = inspect(error);
    }
    takeErrors(pages[pages.length - 1]); // the failure of the case tells them
    console.log(JSON.stringify({ name, failure }));
  }
}

if (process.argv[2] === '--list') console.log(JSON.stringify([...cases.keys()]));
else runAll();
