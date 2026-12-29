# Contributing to devenv

After this guide you can find your way in the repository, run all tests, add a tab to the panel and
write docs that fit.

Report a security problem privately, see [SECURITY.md](SECURITY.md).

## Layout

| Path | What |
| --- | --- |
| `devenv` | The launcher that runs on the host |
| `Dockerfile` | The base image |
| `entrypoint.sh`, `init-firewall.sh` | The start of a session and the network filter |
| `agent-identity.sh` | The git identity of each agent |
| `session-start` | Runs the start program of a project |
| `githooks/dispatch` | The shared git hooks |
| `panel/` | The owner panel: the server, the page, `owner-ask` and `panel-addon` |
| `panel/devenv-host-run` | The recorder of host runs, which the owner starts with the command of a card |
| `panel/apply-allowlist.sh` | Gives a new list to the network filter of an open session. The panel runs it there |
| `addons/` | The add-ons, one folder each |
| `allowlist.txt`, `.env.example` | The default allowlist and the settings |
| `AGENTS.md.example` | A starting point for the agent rules of a project |
| `tests/` | The tests |
| `guides/` | The guides; see [the list](guides/README.md) |
| `media/` | The picture of the owner panel |

To work on devenv with an agent, use a second clone as the project directory, and run the launcher
from the clone that you installed. A session must not be able to change the launcher that starts it.

## Run the tests

The tests need no Docker: docker is stubbed. They need Python 3.9 or newer, `bash` and `git`. Some
tests are skipped for root or on another system than Linux.

```bash
(for test in tests/test_*.py; do python3 "$test" || exit; done)
```

It stops at the first suite that fails and ends with the exit code of that suite.

To run one suite, name its file:

```bash
python3 tests/test_devenv_sessions.py
```

| Suite | Covers |
| --- | --- |
| `test_devenv_sessions.py`, `test_panel_launcher.py` | The launcher |
| `test_session_start.py` | The start program in the image |
| `test_firewall.py` | The network filter script, and the script that gives an open session a new list |
| `test_githooks.py` | The shared git hooks |
| `test_gh_addon.py` | The gh wrapper, the fetch, the push and the hook |
| `test_owner_ask.py`, `test_panel_*.py` | The owner panel |
| `test_panel_host_run.py` | The recorder of host runs |
| `test_panel_allowlist.py` | The allowlist on the panel: the rules, the check and the save |
| `test_panel_apply.py` | The allowlist on its way to the open sessions, with a stand-in for docker |
| `test_docs.py` | Links, headings, options and pointers in the docs |

`tests/test_panel_page_behaviour.py` runs the scripts of the page in `node` on `PATH`, with no
package. Without `node` it is skipped, and then nothing checks what the page does.

To look at the page on demo data, make an empty folder and run this. Then run the command that it
prints.

```bash
python3 tests/panel_demo_state.py "$(mktemp -d)"
```

To work on the page alone, on example data, run:

```bash
python3 tests/panel_page_stub.py
```

The image holds copies of some files of the repository, such as `panel/owner-ask`,
`panel/devenv_panel/cards.py` and `panel/devenv_panel/reports.py`. After a change to them, build
the image again with `devenv --build`.

## Adding a tab to the panel

In the code, every tab after **Questions** is a *unit*: Activity, the Conveyor, the Add-ons tab and
Help. A new tab is one reader in Python, one page script, an optional style sheet, their tests,
and one entry in `UNITS` in `panel/devenv_panel/units.py`. Nothing else changes. The order of the
entries is the order of the tabs after **Questions**. Activity has no reader: it draws from the
state that the page already has. An entry looks like this:

```python
Unit(id="reports", read=reports.read_unit, most_bytes=64 * 1024, folder="reports",
     script="reports.js", style="reports.css"),
```

| Field | Meaning |
| --- | --- |
| `id` | Lowercase letters, digits and `-`, at most 31, a letter first; `inbox` is taken |
| `read` | The reader. Leave it out for a tab without data |
| `most_bytes` | The most its data may take as JSON. All units together may take 1 MiB |
| `refresh_seconds` | Seconds between two reads while nothing is written; 2 by default |
| `folder` | What the notices about the unit name; the id by default |
| `script`, `style` | File names in `panel/devenv_panel/static/units/`; `style` is optional |

A write of the owner makes every unit due at once. The panel does not start when an entry breaks a
rule or a file is missing.

### The reader

The reader is `read(context)` and returns `(data, notices)`.

- `context` has `workspace` (the open project directory, only during the call), `now`, `switches`
  and `sessions` (copies of those in the state object), `described` (the digests stored with the
  switches) and `session_file(start, name, most_bytes)`. That function gives the bytes of
  `requests/status/<name>` of a session in `sessions`, or `None`.
- Sessions write what the reader reads. So it opens files only through `safe_read`, with a limit on
  everything. It writes nothing and starts no program.
- `data` is any JSON value, a new one each time: the panel keeps it and sends it to several
  requests. `notices` is a list like the one of `addons.py`, at most 64 KiB as JSON. A reader that
  returns something else counts as failed.
- A reader never runs twice at the same time. The request that finds the unit due waits for it, so
  it must be quick. Other requests get the last value.

In the state object the unit is `units.<id>`, with `data`, `read_at` and `problem`. `problem` is
`null` or one of these words:

| Word | Meaning |
| --- | --- |
| `failed` | The reader raised, or the directory cannot be opened |
| `slow` | A read runs for more than 30 seconds; `data` is the last value |
| `too-big` | Over `most_bytes` |
| `not-read` | No value yet |
| `cut` | The whole state was over 2 MiB |

The other units and the questions are shown in every case.

### The page script

The script is one plain script without a build step. It calls `devenvPanel.registerTab` once, while
it loads:

```javascript
/* global devenvPanel */
'use strict';

(() => {
  const STRINGS = {
    en: { tab: 'Reports', none: 'No report yet.' },
    ru: { tab: 'Отчёты', none: 'Отчётов пока нет.' }
  };

  function render(root, entry, panel) {
    panel.ui.setText(root, entry.data ? entry.data.text : panel.t('none'));
  }

  devenvPanel.registerTab({ id: 'reports', strings: STRINGS, count: () => null, render });
})();
```

- `strings` holds every text in English and Russian, as a plain literal; `tab` is the name of the
  tab. `count(entry, panel)` gives a text or a number for the tab, or `null`. An optional
  `open(part, panel)` shows one part when another tab asks for it with `panel.openTab(id, part)`.
- `render(root, entry, panel)` draws into `root`; `entry` is `units.<id>`, or `null` for a unit
  without data. It runs when the tab is opened, after every new state while the tab is in view, and
  after a language switch, so it must be cheap to repeat. `panel.ui.renderWhenChanged` builds a
  node again only when its content or the language changed, and keeps the focus. A unit that needs
  no data sets `showsBeforeState: true` and is drawn before the first state.
- `panel` gives `t(key, values)` and `table(name)` (the texts of the unit first, then those of the
  page), `language()`, `ui` (the shared helpers of `ui.js`), `state()` (the last state object, read
  only), `redraw()` after a choice of the unit's own, `openTab(id, part)`, `control(name)` for a
  control that the core owns, `hasAccess()`, `read(path, onDone)`, and
  `write(focusKey, path, body, onDone)`: one write at a time. `onDone` gets `''` or an error code,
  and the answer of the server. While another write runs, `write` sends nothing and returns
  `false`: say so to the owner, for example with the text `busy` of the table `errors`.
- When the key of the page is no longer valid, `onDone` gets `forbidden`, `hasAccess()` is false and
  the page hides itself, but not while a `<dialog>` of a unit is open. The dialog has to say what to
  do, and call `redraw()` after it closes.
- While a `<dialog>` of a unit is open, the keys of the page do nothing.
- A unit keeps its choices to itself and touches no node outside `root`. It shows text as text,
  never as HTML.
- The page shows the line for a `problem` itself. When the script throws, its tab says so, and the
  other tabs work on.
- Every selector of the style sheet starts with `[data-unit="<id>"]`.
- `tests/test_panel_page_texts.py` checks the frame, the texts and the selectors, and that the
  script names nothing of the page but `devenvPanel`.
- `tests/test_panel_page_behaviour.py` runs the scripts of the page in node, on a small stand-in for
  the DOM: what a click sends, and what the page shows after an error. A new tab gets its cases in
  `tests/page/`.

Units are code, so they come only from this repository. A file in a project, such as the
description of a workspace tool, is always data.

## Rules for the docs

- The README is the start and the map, about 600 lines and never more than 700. Depth goes to a
  guide, with a link. A fact has one home; other places link to it.
- Each guide starts with `# Title` and one line that says what the reader can do after it. Headings
  in one file are unique.
- Write short sentences in simple English: about 20 words for a step, 25 for a description.
- Use one term for one thing: "project directory", "network filter", "add-on", "workspace tool",
  "card", "session folder", "tab", "start program".
- Use no company, person or host names. Examples use `shop`, `T-12` and `reports`.
- A command that is meant to be copied has no `<placeholder>`.
- Use relative links, with the link text on one line. Use at most two alerts in a file. Wrap prose
  at 100 characters.
- Check a claim in the code before you write it. Copy messages from the code.
- Do not write history, plans or work status.
- Pictures live in `media/` and show only the demo data of `tests/panel_demo_state.py`. Make them
  again when the page changes. Add no video file: GitHub does not play one from a repository.

`python3 tests/test_docs.py` checks the Markdown links and their anchors, the unique headings, that
each long option and each `DEVENV_` variable of the launcher is named, and that pointers in code
name a file that exists. It does not check that a sentence is true.
