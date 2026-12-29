# The owner panel

After this guide you can answer the cards of your sessions, set up the panel and know its limits.

A session puts a *card* on the panel: a question with its options. You answer it on a local web
page, and the session takes the answer. The panel runs on your host and only you can open it.
It shows all sessions of one project directory.

## Start the panel

The panel needs `python3` 3.9 or newer on the host. It uses Docker only when you
[give the allowlist to open sessions](#give-the-list-to-open-sessions). Run it in the same project
directory as the sessions, because each directory has its own panel. `~/projects/shop` is an
example.

```bash
cd ~/projects/shop && devenv panel
```

Open the printed address in a browser. Then start sessions in other terminals as usual, for
example with `devenv claude`.

- The address looks like `http://127.0.0.1:8377/#t=` followed by a token. Each start makes a new
  token, so open the new address after a restart.
- `--port N` picks another port. A second panel cannot use a port that is taken.
- `--lang ru` starts the page in Russian. English is the default.
- `devenv -- panel` runs a command named `panel` in the container instead.
- A session on an image that was built before the panel is listed, but it sends no cards. Run
  `devenv --build`, with the same `--with` flags if you use add-ons.
- After an update of devenv, stop `devenv panel` and start it again. A panel that still runs does
  not show a tab that the update added.

The page has five tabs: **Questions**, **Activity**, **Conveyor** (a board of your tasks, read from
files in `docs/`), **Add-ons** and **Help**.

## The Questions tab

The tab shows the cards. Blocking cards come first, and within them the oldest. A list at the side
shows the sessions, with their `--role`.

To answer takes two steps, so one wrong click sends nothing:

1. Choose an option or type your own answer.
2. Press the send button. It names what it sends.

The keys ↑, ↓, `1` to `4` and Enter do the same. You cannot change an answer on the page. What you
chose or typed and did not send is a *draft*. The card is marked, and the draft is gone when you
reload the page or when the session rewrites the card. **Later** moves a card to its own group, and
you can take it back. A `stop` card has no such button. The session is not told.

| Kind | What you do on the page |
| --- | --- |
| `choice` | Pick one of 2 to 4 options, or write your own text, or both |
| `confirm` | The same, with exactly 2 options |
| `text` | Write a text |
| `note` | Press **Seen** |
| `host-run` | Run a script on the host. No answer is sent |
| `stop` | Answer in the terminal of the session. No answer is sent |

For a `host-run` card the page shows a command to copy, or only the path of the script. Your command
comes from `DEVENV_PANEL_HOST_RUN`, see [Settings of the panel](#settings-of-the-panel). The panel
puts a recorder in front of it, see
[The command on a host-run card](#the-command-on-a-host-run-card).

A card can be in one of these states:

| State | Meaning |
| --- | --- |
| open | It waits for you |
| sent | You sent an answer, and the card is still open |
| changed | The answer does not count. Answer in the terminal |
| connection lost | The panel sees no running session, so nothing can be sent to it |

A card is *changed* when the session rewrote it after your answer, or when the stored answer cannot
be read any more. When the session has taken a sent answer and closed the card, the card moves to
the recent cards. If the panel stops answering, the page says so and keeps the last state it got.

The page also tells you about a waiting card from another browser tab:

- The title of the page starts with the number of waiting cards, for example `(2) devenv panel`.
- The icon of the page gets a dot.
- Desktop notifications are off by default. On the **Help** tab, under **Start and settings**, the
  switch **Notify me about new questions** turns them on and asks the browser for permission. You
  get one for each card that comes after the page was loaded, only while the page is open and not
  in view.

The buttons **English** and **Русский** at the top change the language at once. The browser keeps
that choice for this address, over `--lang`. The theme buttons choose system, light or dark.

### The command on a host-run card

The *recorder* is `devenv-host-run`, a small program of devenv. It records when your command starts
and when it ends. The text that you copy is one long line. Here it is broken only to be read:

```text
/usr/bin/python3 -I -B -S /home/me/devenv/panel/devenv-host-run
  /home/me/.local/state/devenv-panel/shop-1a2b3c4d/sessions/<session folder>/runs/<card id>
  <SHA-256 of the card>
  -- bash -c 'cd /home/me/shop && bash docs/T-12/logs/check.sh'
```

It is long on purpose: you see all of it before you run it. The part before `--` records the run.
The part after it is your command, which differs from the command alone in these points:

- It runs in `bash -c`, so aliases and functions of your shell are not there, unless a function is
  exported.
- A `cd` in `DEVENV_PANEL_HOST_RUN` does not move your terminal.
- The history of your shell holds the long line.

The recorder passes your terminal on to the command and ends with its exit code. Ctrl-C in the
terminal reaches your command, and the recorder stays to write the end. When a signal ended your
command, the recorder then ends by the same signal.

- A second run of the same card while the first one runs is refused with exit code 125, and nothing
  starts. This helps against a double paste. It is not a guarantee.
- When the recorder cannot write its record, it says so and runs your command all the same. The
  **Activity** tab then still shows the last run that was recorded.
- It runs nothing and ends with exit code 125 when its arguments are wrong or the session folder
  is not as the panel made it.
- The page shows your command without the recorder, and says that the run is not recorded, when the
  line would hold a control character, such as a line break, or when the panel does not know the
  path of its own Python.

## The Activity tab

The tab shows for each session its open cards, which of them you answered, and its last closed
cards. It shows what the sessions sent, not what they do. The sessions stand in three groups:

| Group | Which sessions |
| --- | --- |
| With open cards | Connected sessions with at least one open card |
| Activity unknown | Connected sessions of which the panel knows no open card |
| Connection lost | Sessions that the panel does not see running |

Two things can be changed on this tab: see [GitHub without questions](#github-without-questions) and
[Remove a lost session](#remove-a-lost-session).

A connected session is never called working: the panel cannot tell whether it works. A `host-run`
card means that a session asked for the run. What the panel knows of the run itself is under
[Runs on the host](#runs-on-the-host).

What the tab shows and counts has limits:

- For a card with your answer it shows the title, the `ticket` and the time, not the answer.
- For a session without a connection it shows only the titles of its cards, and the line of a run
  under a `host-run` card.
- A list shows at most five cards and says how many more there are.
- For a connected session with open cards it shows the last three closing notes that the panel
  has, and for one without open cards the last note. There is no total.
- The count of open cards is the count of the cards that the panel read, at most 100 of a session.
  The tab says how many of them an answer of the panel left out because it was too large.
- Notices have limits too, so a notice about a later session can be missing.
- The tab warns when the panel reached its session limit or its answer was too large.

### GitHub without questions

A connected session with the [gh add-on](gh-add-on.md) has the switch **GitHub without questions**
when it was started for Claude Code, or as a shell without an agent. It is off when a session
starts. While it is on, Claude Code does not ask you before the `gh` calls that the add-on allows,
for all Claude conversations in that container. Pushes of task branches, pull requests and comments
then go out before you see them, and so do merges where you have allowed them. See
[Autonomous mode](gh-add-on.md#autonomous-mode) for what runs and how it ends.

The same switch stands on the **Add-ons** tab, in a block with a line for each connected session. A
session without the switch says there why it has none: it is not for Claude, or its image has no gh
add-on or was built before the switch. A lost session stands there while its permission is on. A
press on one tab shows on the other.

This switch is a permission. An answer on a card is none, and the two have nothing to do with each
other: an answer never turns the switch on.

### Remove a lost session

A session under **Connection lost** has the button **Remove**, and the group has **Remove all**.
They take the cards off the panel, on the **Questions** tab too, and take the GitHub permission of
the session back. **Remove all** counts for the sessions that you see at that moment.

- Nothing is deleted. The cards move to `owner/cleared-cards/` in the state folder of the project
  directory, into one folder for each removed session. The panel never reads that folder and never
  empties it, and it has no way to bring the cards back.
- The container of a lost session can live on. An agent there that still waits for the answer gets
  the message that its card is gone. When it sends a new card, the session is back in the group.
- A session that is connected again keeps its cards, and the page says so. So does one whose lock
  the panel cannot open.

### Runs on the host

Under each open `host-run` card one line says what was recorded:

| Line | Meaning |
| --- | --- |
| No start is recorded | There is no record: the command of the card was not run, or its record could not be written |
| start recorded at ..., no end yet | The recorder still waits for the command |
| start recorded at ..., the end was not recorded | The recorder is gone and wrote no end, for example after `kill` or a power cut. The command can still run |
| start recorded at ..., end recorded at ... with exit code N | The run is over. The codes are explained below |
| The record of the run cannot be read | The panel refused the file, and shows a notice about it |
| The panel did not look for a record of this run | There are too many cards for one read: it looks for the records of at most 200 cards |
| No start is recorded. The card shows no command | No command template is set, so the card shows only the path of the script |
| No start is recorded. The command of this card has no recorder | The card shows your command without the recorder |

The line starts with `run 2` or a higher number after the first recorded run of a card. A run
without a recorded start is not counted. Only the last run is kept. When the session changed the
card after you copied the command, the tab says that the command of the run was copied from
another version of the card.

A closed card has such a line when there is a record for its card id: **last recorded run of this
card id**, with the title and the script when the record holds them. The card is gone, so the panel
cannot tell for which version of it the run was. The tab shows only the closed cards named above.

The exit code is that of the whole command of the template. Some codes have a meaning of their own:

| Code | Meaning |
| --- | --- |
| 125 | Can be the refusal of the runner of your workspace, or of the recorder |
| 126 or 127 | Also when the command could not be started |
| 128 plus a number | The signal with that number ended the command, for example 130 after Ctrl-C. A command can also return such a code by itself |
| 130 | Also after a Ctrl-C before the command began |

What a line does not tell you:

- The exit code does not prove what the script did: a script can end with 0 after a failure. So
  code 0 has no mark of success, and another code is marked.
- A run with another command is not seen.
- The script runs with your rights and could change the record.

A panel that still runs from before an update of devenv records nothing. The tab then says that the
panel cannot tell whether the script was started or has ended. Stop the panel and start it again.

## The Conveyor tab

The Conveyor is a board of your tasks, read from files in `docs/`. For each folder it reads
`docs/<folder>/CONTEXT.md`. It uses the topmost status block, written as a quote, and the first
table under `## Work` if there is one:

```markdown
> **Status (2026-12-24)**
>
> - **State.** review: the pull request is open
> - **Waiting for.** owner: one answer about prices
> - **Next.** The merge

## Work

| Item | State | Next | Evidence |
| --- | --- | --- | --- |
| Lock the price | verifying | Run the tests | docs/T-12/logs/check.log |
```

| Column | What goes there |
| --- | --- |
| Plan and build | State `ready`, `working` or `blocked` |
| Review | State `review` |
| Checks | State `verifying` |
| Owner | The first word of `Waiting for` is `owner` |
| PR and CI | The first word of `Waiting for` is `ci` |
| Done | State `done` |

- Only the first word of `State` and of `Waiting for` counts, in upper or lower case. In the status
  block it must be one of the words above. Without it the file is counted on the tab and not shown.
- When the table has a `State` column and at least one row, its rows are placed instead of the task.
  A row without a known state is left out.
- **Owner** and **PR and CI** hold one extra item for the task.

The board has limits:

| What | Limit |
| --- | --- |
| Names in `docs/` that the panel looks at | 1000 |
| Tasks | 400 |
| Rows of one task | The first 100 |
| Size of one `CONTEXT.md` | 1 MiB |
| One text on the board | 400 characters |
| All items of the board together | 384 KiB; the items that do not fit are counted and not shown |

## The Add-ons tab

The tab shows the *workspace tools*: description files in `.agents/addons/` of your project. Each
can have a switch and a report from each session. The tab also shows *notices* about files that the
panel could not use. Its table does not list the image add-ons of `--with`.
See [Workspace tools](workspace-tools.md) to describe your own tool.

The switch **Questions on the panel** is on by default. Tools know it by the id `inbox`. When it is
off, `owner-ask` refuses new cards, and agents have to ask in the terminal. You can still answer
the cards that are open.

Each switch in the block **GitHub without questions** above the table is a permission for one session
and no switch of a tool. See [GitHub without questions](#github-without-questions).

### Edit the allowlist

The block **Allowed hosts** above the table shows the file with the hosts that a session may reach:
its path, the number of lines that are switched on, and its last change. It is the file that a
session start takes: `DEVENV_ALLOWLIST_FILE`, else `allowlist.txt` in the clone. The panel takes the
path when it starts, so start it again after a change of the setting.

The file of the clone can only be viewed, because a change would get in the way of the next update.
To edit, make a list of your own once. Run this in the clone:

```bash
mkdir -p ~/.config/devenv && cp allowlist.txt ~/.config/devenv/allowlist.txt
echo 'DEVENV_ALLOWLIST_FILE="$HOME/.config/devenv/allowlist.txt"' >> .env.local
```

Then start the panel again. New sessions of all projects take the new file too. It gets no changes
of the default list any more, so compare the two after an update of devenv.

1. Press **Edit**. The window shows the whole file as one text.
2. Change the text. **Add to the text** puts one address at the end of a group or of the file. A
   group starts at a line such as `# --- Shop ---`.
3. Press **Check**. The window shows errors, warnings and the lines that would change, at most 500
   of each. A press on the line number of an error, a warning or an added line selects that line in
   the text.
4. Press **Save**. It is open only after a check without errors, and any edit closes it again.

A change counts for new sessions that use this file, in every project. Open sessions keep their list
until you [give them the new one](#give-the-list-to-open-sessions).

- An error stops the save. A line that was wrong before only gives a warning, so an old mistake does
  not stop you. The warning shows what the filter reads in that line. One old line is an error all
  the same: one that would make the file view-only, such as a byte order mark moved to its start.
- The check looks at the form of a line. It does not ask DNS whether the name exists.
- If the file holds another text than the one you opened, nothing is saved. Copy your text and open
  it again. Only the text counts: a change that was taken back is not seen.
- If the panel does not respond to a save, the page reads the file again. When your text is in it,
  the page says that it is saved. Else nobody knows yet: copy your text, close the window and open
  it again. It then shows the file as it is.
- If you start the panel again while the window is open, the window stays with your text. Open the
  new address in the same browser tab to go on. That works only with the same port: before you open
  an address with another port or in another tab, copy the text.
- Two panels that save the same file take turns. The second one waits for at most 2 seconds, and
  saves only when the file still holds the text that it opened. If not, it says why. An editor does
  not take part in that: a save of your editor in the very last moment before the panel puts its file
  in place is lost.
- Before each save the old text goes to `owner/allowlist-copies/` in the state folder of the
  project directory. The newest 10 copies stay. An old one that cannot be deleted stays too, without
  a message, and the next save tries again. The name of a copy starts with its time in UTC, and
  a new name is always later than the last one. To go back, copy one over the list.
- A save makes a new file with the same owner, group and mode. Access control lists (ACLs) and
  extended attributes are not kept.

The window is for viewing only, and says why, in these cases:

| Case | What to do |
| --- | --- |
| The file of the clone | Make a list of your own, as above |
| The path is a symbolic link, or the file has a second hard link | Name the file itself, or make a copy |
| The path leads through the project directory of this panel | Move the file: a session could change it there |
| The file is not yours, or you may not write it or its folder | Change the rights, or make a copy |
| The text has Windows line ends, a byte order mark, a NUL or bytes that are not UTF-8 | Convert the file. A text field would change these bytes |

A file over 128 KiB is not shown. A path that is missing or is no regular file is named in the
block, and the panel starts all the same.

### Give the list to open sessions

**Apply to open sessions** in the block **Allowed hosts** gives the saved file to all open sessions
that use it, in every project. No session has to start again. The button is there only when the file
can be edited on the panel.

1. Save the list and close the window.
2. Press **Apply to open sessions**. When the list opens a local network or a range of more than
   65 536 addresses, the page names these entries and asks once more.
3. Read the result. It has a line for each session. The work goes on when you close the page.

Each session looks up the names again, so the button also helps when the address of a host has
changed. The network filter of a session goes from the old list to the new one in one step. When
something fails before that, the old list stays, and the line says why.

| Line | What to do |
| --- | --- |
| applied | Nothing. Names that gave no address are left out. The line names 10 of them at most and counts the rest |
| runs without the filter | Nothing: the session was started with `--open` |
| the session has no filter, or it is still starting | Press again in a minute |
| another panel is applying a list there | Press again |
| to look up the names took too long, or no entry could be used | Check the DNS, then press again |
| the list could not be put in place | Press again. If it stays, start a new session |
| no clear answer | Press again: the session has the old list or the new one, or it has ended |

- A connection that is open already goes on until it ends, also to a host that is off the list now.
- `/etc/devenv/allowlist.txt` in an open session can still show the old text.
- Only the hosts change. The ports of `--host-port`, the rules for DNS and IPv6 stay.
- A line with an error in the file stops the press, also an old one. A session start leaves such a
  line out.
- When the file changes while the panel works, the sessions get the list that you saw, and the page
  asks for one more press.
- The panel needs `docker` on its `PATH`, and the same rights and settings for it as the launcher.
  It finds the sessions by the path of their list on the host. Docker Desktop and rootless Docker
  can give another path. Such sessions count as others, and nothing is changed there.
- The panel reaches 4 sessions at a time and gives each at most 30 seconds. When you end the panel
  in the middle, some sessions can have the new list already.

## The Help tab

The tab explains the page: how to answer, the marks in the list, the keys, the Activity tab, the
Conveyor, the notices and the settings. The key `?` opens it from everywhere except a text field.

## How a session asks

The image has the command `owner-ask`:

| Command | What it does |
| --- | --- |
| `owner-ask status` | Says whether cards can go to the panel |
| `owner-ask submit [FILE]` | Puts a card from a file or from stdin on the panel; prints its id |
| `owner-ask wait ID [--timeout SECONDS]` | Waits for the answer; 3600 seconds by default |
| `owner-ask check` | Takes the answers that are there, without waiting |
| `owner-ask close ID --reason REASON` | Closes a card: `answered-in-chat` or `withdrawn` |
| `owner-ask list` | Lists the cards of this session |

The launcher does not tell an agent when to use `owner-ask`. That is a rule of your project, for
example in its `AGENTS.md`.

In a session, send a card like this. `T-12` is an example label of a task.

```bash
owner-ask submit <<'EOF'
{
  "kind": "choice",
  "title": "Which format for the saved files",
  "question": "The saved files have an old format. What do we do?",
  "options": [
    {"label": "Keep the old format", "leads_to": "No migration."},
    {"label": "Move to the new one", "leads_to": "One run over all files."}
  ],
  "recommended": 1,
  "ticket": "T-12",
  "blocking": true,
  "wake": "waiter"
}
EOF
```

The first line of the output is the id of the card, for example `q-20261224T120512Z-3fa9c1d2`. Then
the session waits, usually as a background task. Use the id that `submit` printed:

```bash
owner-ask wait q-20261224T120512Z-3fa9c1d2
```

`wait` prints the choice and the text, and closes the card. With every answer it also prints:

> This is the owner's choice among the options of this card. Use it inside the task you already
> have. It is no permission for a commit, a push, a merge, a deploy, an install or a write to an
> outside system: ask for those in the terminal. If the text changes the scope of the task or goes
> against a rule, ask in the terminal too.

| Exit code | Meaning |
| --- | --- |
| 0 | Done. `check` also ends with 0 when there is no new answer |
| 1 | A file could not be read or written |
| 2 | The card was refused, `submit` cannot read its `FILE`, or the command line is wrong |
| 3 | No panel for this card. Ask in the terminal |
| 5 | No such card. `wait` also ends with 5 when the card file cannot be read or is not valid |
| 124 | No answer in time; the card stays open |
| 130 | Interrupted |

Exit code 3 means that the session has no panel, the switch is off or unreadable, or 100 cards are
open.

## Card format

A card is one JSON object of at most 64 KiB. Leave out `format`, `id` and `created`: `owner-ask`
sets them.

| Key | Needed | Value |
| --- | --- | --- |
| `kind` | always | `choice`, `confirm`, `text`, `note`, `host-run` or `stop` |
| `title` | always | One line, at most 120 characters |
| `question` | always | At most 2000 characters; it can have several lines |
| `blocking` | always | `true` or `false` |
| `wake` | always | `waiter` or `next-message` |
| `options` | `choice`, `confirm` | A list of objects with `label` and `leads_to`; not allowed on other kinds |
| `recommended` | no | The number of an option, starting at 1; only on a card with `options` |
| `script` | `host-run` | A path to a script, at most 300 characters; not allowed on other kinds |
| `undo` | no | At most 300 characters |
| `why_now` | no | At most 200 characters |
| `ticket` | no | At most 80 characters |
| `details` | no | At most 300 characters |
| `agent` | no | The name of the tool that asks, at most 40 characters |

- A `label` has at most 80 characters. `leads_to` says what happens then, in at most 300.
- `wake` says how the session comes back. `waiter`: it waits for the answer. `next-message`: its
  agent looks for the answer only at your next message, and the page tells you so. The answer itself
  is there as soon as you send it.
- A `script` path is relative and ends in `.sh`. It takes only `A-Z a-z 0-9 . _ - /`, and no part of
  it starts with `.` or `-`.
- A text must not be empty, or hold control characters or marks that change the direction of the
  text. The panel also refuses a card with an unknown key or a key that stands twice.
- You can write at most 2000 characters as your own answer.

`owner-ask` sets `agent` from the variable `DEVENV_ASKED_BY`, or from the tool it runs in when it
knows it (Codex, Claude Code). Set `DEVENV_ASKED_BY` inside the session: the launcher does not pass
it from the host or from `.env.local`.

A card carries `agent` only when the running panel says that it takes it, in
`settings/capabilities.json` of the state folder. The panel removes that file when you stop it with
Ctrl-C. A panel that is killed leaves it. Before you go back to an older version of the panel,
delete the file.

## Settings of the panel

Set these in your shell or in `.env.local` next to the launcher. The launcher runs that file as
shell code, so a plain assignment there replaces the value from your shell.

| Variable | Effect |
| --- | --- |
| `DEVENV_PANEL` | `off` starts a session without the panel |
| `DEVENV_PANEL_STATE` | The state folder |
| `DEVENV_PANEL_LANG` | The language of the page, like `--lang` |
| `DEVENV_PANEL_HOST_RUN` | The command shown on a `host-run` card |

The default state folder is `${XDG_STATE_HOME:-$HOME/.local/state}/devenv-panel`. A state folder
path must not hold a `..` part or a `:`. With either, the panel is off.

`DEVENV_PANEL_HOST_RUN` must contain `{script}`. It may contain `{workspace}` and no other braces:

```bash
DEVENV_PANEL_HOST_RUN='cd {workspace} && bash {script}'
```

Keep both fields outside quotes and without a backslash before them: the panel escapes the values
for the shell itself. The value takes no command substitution (`$(...)` or backquotes).

## Where the state lives

```text
<state folder>/
  shop-1a2b3c4d/                 one for each project directory: its name and a checksum
    settings/addons.json         the switches you set
    settings/capabilities.json   what this panel takes: card keys, reports
    owner/later.json             the cards you put off
    owner/session-start          your permission for the start program
    owner/allowlist-copies/      the allowlist as it was before each of the last saves
    owner/cleared-cards/         the cards of the lost sessions that you removed
    sessions/<session folder>/   one for each start of a session
      session                    name, agent, role and more
      alive.lock
      requests/cards/            open cards
      requests/done/             notes about closed cards
      requests/status/           reports of the tools
      answers/                   your answers, and gh-auto.json while GitHub without questions is on
      runs/                      records of the host runs, written by the recorder
```

A session gets three of these folders under `/run/devenv/panel`: its own `requests` to write, its
own `answers` to read, and the `settings` of the project directory to read. It does not see the
cards of other sessions there. The launcher holds a lock on `alive.lock` while the docker client of
the session lives. The panel only tries that lock: if it is taken, the session is connected.

When the launcher cannot set this up, it prints why, and the session starts without the panel.

## What the panel protects

- Of the folders of the panel, a session can write only its own `requests`. Answers and settings are
  read-only for it. This holds when the project directory and the state folder do not lie in one
  another.
- A session gets the allowlist read-only, and only the page of the panel can ask for a change of it.
  The panel writes to no list whose path leads through its own project directory.
- When it gives the list to open sessions, no text of the page, of the list or of a session gets
  into a command. The full id of the container comes from `docker ps`, and the list goes in as
  input.
- An answer names the SHA-256 of the card file. If the card changes, the answer is void.
- A session can write the files that the panel reads. So the panel follows no link in them, waits
  for no FIFO, and limits every read and listing. A refused card, answer, report or description
  file becomes a notice without its content.
- The server listens on `127.0.0.1` only. Every API call needs the token and an exact `Host`, and
  every write an exact `Origin`. It sends no CORS header and a strict content security policy. The
  panel writes the token to no file; the browser tab keeps it.
- The state folder must be yours and closed to others (mode 0700). It must not lie inside the
  project directory of a session, or contain it. Otherwise the session starts without the panel.
  That alone does not protect the files, see below.
- The panel starts one program, `docker`, and only after a press on **Apply to open sessions**. You
  start the recorder of host scripts yourself with the command that you copy.

## What the panel does not protect

> [!WARNING]
> A session whose project directory holds the state folder can read and write **every** answer, for
> example a session started in your home directory. The launcher warns and starts it anyway.

- An answer is a choice inside the task, not a permission. The agent is told so, and nothing
  enforces it.
- While **GitHub without questions** is on, nobody looks at a push, a pull request or a comment
  before it goes out. A session whose project directory holds the state folder can give this
  permission to the other sessions. It runs without the panel, so it cannot give it to itself.
- Another process of your user on the host can read and change the state folder and the allowlist.
- The panel knows only its own project directory. Keep the allowlist out of the directories of all
  your projects, or a session there can change it.
- Whoever has the address with the token can change the allowlist, give it to the open sessions of
  every project that uses the file, and turn on **GitHub without questions**. The panel does not ask
  who it is.
- You run a host script with your own rights. The session wrote it and can still change it after
  the card, because the SHA-256 covers the card only. Read it before you run it. The script could
  also change the record of its run.
- `owner-ask` does not know whether `devenv panel` is running. A card sent without it waits until
  you start the panel.
- A session that never calls `owner-ask` asks in its terminal as before.
- Without an open page, nothing tells you that a question waits.
- Old session folders are not removed. The panel looks at 20 000 names at most and reads the newest
  1000 of them.

## When the panel does not work

| Message | What to do |
| --- | --- |
| `devenv: owner panel off for this start:` | Read the rest of the line: it names the cause |
| `devenv panel: cannot listen on port` | Another program has the port. Use `--port` |
| `this session has no owner panel; ask in the terminal.` | Start the session with the panel on |
| `the switch inbox of the owner panel is off` | Turn **Questions on the panel** on |
