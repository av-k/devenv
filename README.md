# devenv

A disposable, network-restricted sandbox for coding agents.

Runs **Claude Code**, **Codex CLI**, and **Antigravity CLI** as an unprivileged
user inside a container whose only writable window into your machine is the
directory you launch it from. Agent versions are fixed by the image; outbound
traffic is limited to an allowlist you control.

Built for a Node/TypeScript/MongoDB stack, but the toolchain is a few lines in
the Dockerfile.

---

## Why

Coding agents are useful in proportion to how much they are allowed to do,
which is also the problem. Run one directly on your machine and it can read
your SSH keys, your cloud credentials, and every file you own. Most of the time
that is fine. The times it is not are expensive.

This puts a boundary around the agent instead of relying on it to stay
in bounds:

- **Filesystem** — only the launch directory is mounted, and three folders of
  the [owner panel](#the-owner-panel) with this session's own questions and
  answers. Nothing else exists.
- **Privileges** — no root, no sudo binary in the image.
- **Network** — outbound traffic restricted to hosts you list.
- **Versions** — fixed in the image, so `devenv --update` is the only thing
  that changes what runs. Install directories are read-only, which also stops
  the agents' own background self-updaters.
- **Disposable** — `--rm`. Nothing survives except the project and your login.

---

## Requirements

Docker and bash. Directory locking uses `flock` on Linux or the system Perl
on macOS. `devenv panel` also needs `python3` 3.9 or newer on the host.

On Windows, use WSL2 with Docker CE **inside the distribution** rather than
Docker Desktop, so `wsl --shutdown` returns the machine to zero background
usage.

---

## Install

```bash
git clone https://github.com/<you>/devenv.git
cd devenv
./devenv --build
```

Optionally put the launcher on your `PATH`. The symlink is followed back to the
clone, so `allowlist.txt`, `.env.local` and the `Dockerfile` are still found
there, and the directory you launch from stays whatever you happen to be in:

```bash
ln -s "$PWD/devenv" ~/.local/bin/devenv
```

To keep the allowlist somewhere else — shared between checkouts, or under your
own config directory — name it explicitly. Everything else still comes from the
clone:

```bash
# in .env.local next to the launcher, or exported in your shell
DEVENV_ALLOWLIST_FILE=$HOME/.config/devenv/allowlist.txt
```

---

## Use

Run it from the project you want to work on:

```bash
cd ~/projects/my-service
devenv claude          # Claude Code, scoped to this directory
devenv codex
devenv agy
devenv                 # shell with all three agent credential volumes
devenv bash            # shell without agent credential volumes
devenv panel           # answer the sessions' questions in a browser, see The owner panel
devenv session-start   # may the directory's start program run? see A start program of the workspace
```

First run of each agent prompts for login. Credentials are stored in Docker
named volumes (`devenv-claude`, `devenv-codex`, `devenv-gemini`), so the login
survives container recreation and never touches your project directory.

`devenv` with no arguments opens the default shell with all three credential
volumes, so you can start any agent from inside it with its saved login.
`devenv claude`, `devenv codex`, and `devenv agy` mount only the named agent's
volume. Other explicit commands, including `devenv bash` and `devenv npm test`,
run without agent credential volumes. The same rules apply after `--`. TTYs,
pipes, and redirection do not affect which volumes are mounted. The launcher
reports the selection.

| Flag | Effect |
| --- | --- |
| `--build` | Build the image and exit |
| `--update` | Rebuild the agents at their latest versions, then exit |
| `--open` | Start without the egress filter |
| `--nested-sandbox` | Allow user namespaces, so an agent's own sandbox can run — see [An agent's own sandbox](#an-agents-own-sandbox) |
| `--versions` | Print the tool versions baked into the image |
| `--with NAME` | Run on top of the add-on in `addons/NAME`, for this run only. Repeatable; with `--build` or `--update`, builds it — see [Add-ons](#add-ons) |
| `--host-port PORT` | Let the session reach this TCP port on the host, as `host.docker.internal`. Repeatable, for this run only — see [Reaching services on the host](#reaching-services-on-the-host) |
| `--shared` | Start even if a session is already running in this directory, for this run only — see [Two sessions in one directory](#two-sessions-in-one-directory) |
| `--no-session-start` | Do not run the start program of the directory, for this run only — see [A start program of the workspace](#a-start-program-of-the-workspace) |

**devenv's flags go before the command.** The launcher reads flags until the
first word that is not one, and everything from there on is the command run
in the container, flags included:

```bash
devenv --host-port 3005 claude      # right: devenv opens port 3005
devenv claude --host-port 3005      # wrong: Claude Code gets --host-port and rejects it
```

The same goes for `--with`, `--open` and the rest. Anything after `--` is
passed through untouched as well:

```bash
devenv -- claude --version
```

Commands also work with piped input and redirected output:

```bash
printf 'hello\n' | devenv cat > output.txt
```

`devenv` attaches stdin and allocates a TTY only when stdin, stdout, and stderr
are all terminals. With redirected output, stdout and stderr stay separate.

Only one session runs per directory; a second launch in the same directory is
refused unless it is started with `--shared`. See
[Working with more than one agent](#working-with-more-than-one-agent).

Every session has a container name, printed when it starts:

```
devenv: session devenv-my-service-1a2b3c4d-claude-1
```

It is `devenv-<project>-<agent>-<n>`. `<project>` is the launch directory's
name and a checksum of its full path, so two checkouts called `my-service` in
different places get different names. `<agent>` is `claude`, `codex`, `agy`,
or `shell` for anything else. `<n>` is the lowest number not taken by another
container of the same project and agent: the first claude is `1`, a second
claude next to it `2`, a codex next to them `codex-1`. When a session ends its
number is free again. `docker exec`, `docker stop` and `docker logs` take this
name.

### Listing active sessions

Run `devenv sessions` on the host from any directory to see the sessions on
the current Docker daemon. The full launch path distinguishes checkouts with
the same directory name. Use the container name with `docker exec`, for example
`docker exec -it -u node devenv-my-service-1a2b3c4d-codex-1 bash`.

```bash
devenv --role "review checkout" codex
devenv sessions
```

```text
DIRECTORY                   BRANCH   AGENT   ROLE             UPTIME      CONTAINER
/home/me/review/my-service  review   codex   review checkout  8 minutes   devenv-my-service-1a2b3c4d-codex-1
/home/me/work/my-service    feature  claude  -                26 minutes  devenv-my-service-9e8f7a6b-claude-1
```

`--role` is an optional description independent of `DEVENV_AGENT` and Git
identity. Sessions without a role, including older sessions, show `-`.
The branch comes from the host checkout when you list the sessions. A detached
checkout shows its short commit hash. An unavailable directory or one outside
a Git working tree shows `-`.

Listing needs a reachable Docker daemon. Use `devenv -- sessions` to run a
command named `sessions` inside the container.

---

## Working with more than one agent

The sandbox draws a boundary around one agent. Running several is a matter of
convention, and nothing in here enforces it — what follows are the conventions
this setup is built around. `AGENTS.md.example` is a starting point you can
copy into your own project so the agents read them too. Each agent picks up its
own context file; `AGENTS.md` is the common name, and Claude Code's is
`CLAUDE.md`, so a one-line `CLAUDE.md` containing `@AGENTS.md` keeps every
agent on one copy.

### One session per directory

The launcher labels each container `devenv=<physical launch directory>` and
locks the directory for ordinary launches. A symlink to the same directory
counts as the same workspace. Use `--shared` to join a session that is starting
or already running there.

This is not caution about a rare race. Two agents in one working tree lose each
other's work as a matter of course: editing a file is read-modify-write and
nothing about it is transactional, so the second agent's write lands on top of
a file it read before the first agent touched it. Add a formatter, or a test
runner writing snapshots, and it gets worse. One tree, one agent.

### Two sessions in one directory

Sometimes the work needs two agents on the same tree — one writes, the other
reviews, or each works in its own part of a larger checkout. `--shared` lets a
session start next to the ones already running there:

```bash
devenv claude                  # first session: devenv-my-service-1a2b3c4d-claude-1
devenv --shared codex          # second:        devenv-my-service-1a2b3c4d-codex-1
devenv --shared claude         # third:         devenv-my-service-1a2b3c4d-claude-2
```

```
devenv: --shared: this directory is also used by devenv-my-service-1a2b3c4d-claude-1
devenv: session devenv-my-service-1a2b3c4d-codex-1
```

Without the flag the launcher reports that the directory is busy. The flag
goes on the session that joins, and like `--nested-sandbox` it has no
setting in `.env.local`: sharing a tree is chosen per launch, not once and
forgotten.

Each session is a container of its own, with its own flags — add-ons, host
ports, the egress filter or `--open` — and its own resource limits. Two
sessions started with `devenv claude` mount the same `devenv-claude` volume,
as two Claude Code windows on one machine share `~/.claude`.

**What the flag does not do** is make the sharing safe. The agents still have
one working tree, one `HEAD` and one index between them:

- `git checkout` or `git switch` by one agent changes the files under the
  other.
- `git add` or `git commit` at the same moment fails with
  `Unable to create '.git/index.lock': File exists`.
- An edit by one agent is lost if the other writes the same file from what it
  read earlier.

So give the agents work that does not overlap: separate directories, one agent
that only reads (a reviewer), and one agent that commits. Say so in the task you
give each of them. Both commit as the same identity unless told apart:
`DEVENV_AGENT=claude-review devenv --shared claude` commits as
`agent-claude-review`, as long as `.env.local` does not set `DEVENV_AGENT`
itself. When the work needs separate branches, use a clone per agent instead.

### One working tree per agent

Which means that running agents in parallel is a question of giving each its
own directory.

**A clone per agent** is what fits the sandbox. It is self-contained, so
mounting it needs nothing else:

```bash
git clone ~/dev/project ~/dev/project-claude
cd ~/dev/project-claude && devenv claude
```

The branch comes back by fetching it out of the clone. No GitHub in the loop,
no push credentials in the container:

```bash
cd ~/dev/project
git fetch ../project-claude agent/claude/topic:agent/claude/topic
```

`git push` from inside the container does not work here, and that is not a
misconfiguration to fix: a local clone records `origin` as an absolute host
path, and that path is not mounted. Fetching from the host is the same
operation with the direction reversed. Having the agent do the pushing means
mounting the main repository too — the cost of which is described next.

**A `git worktree` per agent** is the more common habit. It works, but not by
mounting the worktree alone: a worktree's `.git` is a file pointing into the
main repository's `.git/worktrees/<name>`, which sits outside the directory
being mounted, so git in the container says

```
fatal: not a git repository: <main repo>/.git/worktrees/<name>
```

Mounting the main repository's `.git` at the same absolute path fixes it:

```bash
docker run ... -v "$HOME/dev/project/.git:$HOME/dev/project/.git" ...
```

The cost, plainly: the agent gets write access to the entire shared repository
— other branches, other agents' worktrees, and `.git/hooks`, from where a hook
it writes runs on **your** machine the next time you use git. The host's
directory layout ends up inside the container as well. The launcher has no flag
for this on purpose; choosing it should take deliberate effort.

### Branches and review

Branch names carry the agent: `agent/<name>/<topic>`, using the same slug as
the commit identity, so `git log` and `git branch` agree about who did what —
`agent-claude` commits on `agent/claude/…`.

Nothing reaches `main` except through a pull request a human has read. The
container holds no push credentials and no SSH agent, which makes that the path
of least resistance rather than a rule to remember: the branch reaches the
host, you read the diff, you open the PR. A session you hand a token through
the [gh add-on](#the-gh-add-on) can push a branch with `devenv-push` and open
the PR itself, but never to `main`, `master`, `develop` or a release branch;
those still go through a pull request a human has read.

### Handing work over

An agent that stops mid-task leaves a note at `docs/agent-notes/<branch>.md` —
what it did, what is unfinished, where it is unsure — and the next agent reads
the matching note before continuing. Agents reconstruct intent from a diff
easily and reconstruct what was already tried and rejected not at all.

### How many at once

Fewer than the core count suggests. An agent on a heavy task is not one
process: `tsc`, a test runner's workers, a bundler and an install step each
parallelise on their own, so one agent can occupy several cores for minutes at
a time. Budget roughly four cores per agent doing build-heavy work — two agents
on an eight-core machine. A third mostly buys context switching, and every
agent gets slower, including the one you are watching.
[Resource limits](#resource-limits) cap what a single session may take, so one
agent cannot starve the others.

---

## Git identity

`git` in a fresh container has no identity, so a commit would simply fail. Each
agent gets one, and it belongs to the agent process rather than to the
container: `/opt/devenv/bin` holds wrappers named `claude`, `codex` and `agy`
that sit ahead of the real binaries in `PATH`, export `GIT_AUTHOR_*` and
`GIT_COMMITTER_*`, and hand over to the real thing. Starting an agent from a
shell inside the container is therefore attributed exactly like launching it
directly, and every `git` the agent runs inherits the identity, however deeply
nested behind scripts of its own.

| Launched | Commits as |
| --- | --- |
| `claude` | `agent-claude <agent-claude@devenv.local>` |
| `codex` | `agent-codex <agent-codex@devenv.local>` |
| `agy` | `agent-agy <agent-agy@devenv.local>` |
| plain shell | `devenv <devenv@devenv.local>` |

`.local` is reserved for mDNS and is never routable, so none of these addresses
can receive anything. Set `DEVENV_AGENT` in `.env.local` to tell two sessions
of the same agent apart — `DEVENV_AGENT=claude-review` commits as
`agent-claude-review`.

The config lives at `/etc/devenv/gitconfig`, regenerated on every start and
pointed at by `GIT_CONFIG_GLOBAL`. It is deliberately not in the home
directory, whose owner changes with `DEVENV_UID`. It also marks `/app` as a
safe directory: the mount's owner is the host's business, and without that
entry git refuses to work in a directory owned by another uid. Only the mount
point itself is listed — git supports no globbing there, and the blanket `*`
would turn the check off entirely — so on a host where the uid cannot be
aligned, a repository in a *subdirectory* of `/app` needs its own
`safe.directory` entry. git prints the exact command when that happens.

Push credentials are yours, not the container's. There is no SSH agent and no
token inside, unless you hand one session a token through the
[gh add-on](#the-gh-add-on), which pushes only with `devenv-push`; otherwise a
push happens from the host, after you have read the diff.

---

## Shared git hooks

A project may have a rule that every agent has to follow when it commits,
whatever the agent's own settings can do. The image therefore points git at one
hook folder for every repository, `/opt/devenv/githooks`, with
`core.hooksPath` set in `GIT_CONFIG_PARAMETERS`, the variable `git -c` itself
writes. That wins over a repository's own `core.hooksPath`, and nothing is
written to any `.git/config`, so git on the host behaves as before. It is one
variable, so an agent that filters variables by name takes it away as a whole
or not at all.

A project puts its checks in `/app/.agents/guard/git/`, each an executable file
named after its hook, for example `commit-msg`. `DEVENV_PROJECT_GITHOOKS` names
another folder for the checks; the image's build check and the tests use it. For
every hook git calls, the image runs:

1. the repository's own hook, from `.git/hooks` or from its local
   `core.hooksPath`. It gets the same arguments, working directory, input and
   output, and the environment as git set it. Its `$0` is the path of the hook's
   own file, sometimes absolute where git alone gives a relative one. A hook
   that asks git for the hook folder (`git rev-parse --git-path hooks`) gets the
   shared folder, so a hook installer started in a session may fail. If the hook
   fails, the call ends with its exit code;
2. then the project's check of the same name, if there is one, with the same
   arguments and no input. It runs last, so it sees the commit message that the
   repository's hook leaves.

The names linked are `applypatch-msg`, `pre-applypatch`, `post-applypatch`,
`pre-commit`, `pre-merge-commit`, `prepare-commit-msg`, `commit-msg`,
`post-commit`, `pre-rebase`, `post-checkout`, `post-merge`, `pre-push`,
`pre-auto-gc`, `post-rewrite` and `sendemail-validate`. A repository's own hook
under any other name **does not run in a session**: `push-to-checkout`,
`proc-receive`, `pre-receive`, `update`, `post-receive`, `post-update`,
`reference-transaction`, `post-index-change`, `fsmonitor-watchman` and `p4-*`.
The `Dockerfile` says why.

Differences from plain git:

- a hook file without a `#!` line is run by bash, git alone runs it with
  `/bin/sh`;
- `git hook run <name>` for a linked name answers 0 when the repository has no
  such hook, git alone answers 1;
- when a program rewrote `GIT_CONFIG_PARAMETERS` so that the image's entry is not
  at its start, the repository's hook is looked up without the `-c` options of
  the caller.

How each way into the container behaves:

| Way in | Runs as | Project checks |
| --- | --- | --- |
| the launcher (`devenv`) | `node` | yes |
| `docker exec` | root | no: the session can write `/app`, so root runs none of its checks |
| `docker exec -u node` | `node` | yes, as in a session |

This is a guard against mistakes, not a security boundary. It does not stop:

- `git -c core.hooksPath=...`, an unset variable, a program that clears the git
  environment (`devenv-push` does so on purpose) or replaces
  `GIT_CONFIG_PARAMETERS`;
- commits made without the commit hooks: `git commit-tree`, `git stash`,
  `git subtree`, tags, a fast-forward, a library that writes objects itself, a
  clean merge commit that `git rebase -r` makes again;
- a line typed in the editor of `git commit --no-verify`: no hook runs after
  the editor.

---

## The owner panel

With several sessions running, each question waits in its own terminal. The
owner panel is one local web page with the questions of all sessions of one
directory. A session puts an *ask card* on it, you answer there, and the session
takes the answer. The panel runs on your host and only you can open it.

```bash
cd ~/projects/shop
devenv panel       # one terminal: prints an address, open it in a browser
devenv claude      # other terminals: sessions, started as usual
```

`devenv panel` needs `python3` 3.9 or newer on the host, and no Docker. Run it
in the same directory as the sessions, because each directory has its own
panel. `devenv -- panel` runs a command named `panel` in the container instead.
A session started by an older launcher is not listed. A session on an image
built before the panel is listed, but it has no `owner-ask` and sends no cards:
run `devenv --build`, with the same `--with` flags if you use add-ons.

The printed address is `http://127.0.0.1:8377/#t=<token>`. Each start makes a
new token, so open the new address after a restart. `--port N` picks another
port. A second panel cannot use a port that is taken.

### What you see

The page has five tabs: **Questions** (the cards), **Activity** (for each
session its open cards, the answers that you sent for them and its last closed
cards), **Conveyor** (the state of the tickets), **Add-ons** (tool descriptions
with their switches and reports, and *notices* about files the panel could not
use) and **Help**.
Blocking cards come first, and within them the oldest. A list at the side of
**Questions** shows the sessions, with their `--role`.

After an update of the launcher, stop `devenv panel` and start it again: a panel
that still runs does not show a tab that the update added.

**Activity** shows what the sessions sent, not what they do. A connected session
is not called working: when the panel knows of no open card of it, its activity
is unknown. A `host-run` card means that a session asked for the run. The panel
cannot tell whether the script was started or has ended. What the tab shows and
counts has limits:

- For a card with your answer it shows the title and the time, not the answer.
- For a connected session with open cards it shows the last three closing notes
  that the panel has, and for one without open cards the last note. There is no
  total.
- The count of open cards is the count of the cards that the panel read, at most
  100 of a session. The tab says how many of them an answer of the panel left
  out because it was too large.
- Notices have limits too, so a notice about a later session can be missing.
- The tab warns when the panel reached its session limit or its answer was too
  large.

**Help** explains the page itself: how to answer, the marks in the list, the
keys, the Activity tab, the Conveyor, the notices and the settings. The key `?`
opens it from everywhere but a text field.

Answering a question takes two steps, so one wrong click sends nothing. First choose an
option or type your own answer. Then press the send button, which names what it
will send. The keys ↑, ↓, `1`–`4` and Enter do the same. An answer cannot be
changed on the page. What you chose or typed and did not send is a *draft*: the
card is marked, and the draft is gone when you reload the page or when the
session rewrites the card. **Later** moves a card to its own group, and you can
take it back; a `stop` card has no such button. The session is not told.

| Kind | What you do on the page |
| --- | --- |
| `choice` | Pick one of 2 to 4 options, or write your own text, or both |
| `confirm` | The same, with exactly 2 options |
| `text` | Write a text |
| `note` | Press **Seen** |
| `host-run` | Run a script on the host. The page shows a command to copy (see `DEVENV_PANEL_HOST_RUN`), or only the path of the script. No answer is sent |
| `stop` | Answer in the terminal of the session. No answer is sent |

On the page a card can be in one of these states:

| State | Meaning |
| --- | --- |
| open | Waits for you |
| sent | You sent an answer and the card is still open. When the session has taken the answer and closed the card, it moves to the recent cards |
| changed | The session rewrote the card after your answer, or the stored answer can no longer be read. The answer does not count. Answer in the terminal |
| connection lost | The panel does not see a running session, so nothing can be sent to it |

If the panel itself stops answering, the page says so and keeps the last state
it got.

The switch **Questions on the panel** on the Add-ons tab is on by default. When
it is off, `owner-ask` refuses new cards and agents have to ask in the terminal.
You can still answer the cards that are open.

You also see from another browser tab that a question waits: the title of the
page starts with the number of waiting cards, for example `(2) devenv panel`,
and its icon gets a dot. Desktop notifications are off by default. The switch
**Notify me about new questions** in the help, under "Start and settings", turns
them on and asks the browser for its permission. You then get one for each
card that comes to wait for you after the page was loaded, but only while the
page is open and not in view.

The page is in English or in Russian. `--lang ru` starts it in Russian; English
is the default. The buttons **English** and **Русский** at the top change the
language at once, and the browser keeps that choice for this address, over
`--lang`. The theme buttons choose system, light or dark.

### How a session asks

The image has a command, `owner-ask`:

| Command | What it does |
| --- | --- |
| `owner-ask status` | Says whether cards can go to the panel |
| `owner-ask submit [FILE]` | Puts a card on the panel, from a file or from stdin, and prints its id |
| `owner-ask wait ID [--timeout SECONDS]` | Waits for the answer to one card; 3600 seconds by default |
| `owner-ask check` | Takes the answers that are there, without waiting |
| `owner-ask close ID --reason REASON` | Closes a card; the reason is `answered-in-chat` or `withdrawn` |
| `owner-ask list` | Lists the cards of this session |

A card is one JSON object. `kind`, `title`, `question`, `blocking` and `wake`
are required. `wake` is `waiter` or `next-message`; with `next-message` the page
tells you that the session sees the answer only at your next message to it.
`choice` and `confirm` need `options`, each with a `label` and `leads_to` (what
happens then). `host-run` needs `script`, a relative path to a `.sh` file.
`recommended` (an option number), `undo`, `why_now`, `ticket`, `details` and
`agent` are optional. Leave out `format`, `id` and `created`: `owner-ask` sets
them.

`agent` is the name of the tool that asks, at most 40 characters; `owner-ask`
sets it from `DEVENV_ASKED_BY`, or from the tool it runs in when it knows it
(Codex, Claude Code). At its start the panel writes
`settings/capabilities.json`, and `owner-ask` puts `agent` on a card only when
that file names it: with an older panel, cards go without it, and the page
shows the agent that the launcher started. The panel removes the file when
you stop it with Ctrl-C; a panel that is killed leaves it. Before you go back
to an older version of the panel, delete that file: an older panel refuses a
card with a key it does not know.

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

The first line of the output is the id, for example
`q-20261224T120512Z-3fa9c1d2`. Then the session waits, usually as a background
task:

```bash
owner-ask wait q-20261224T120512Z-3fa9c1d2
```

`wait` prints the choice and the text, and closes the card. With every answer it
also prints:

> This is the owner's choice among the options of this card. Use it inside the
> task you already have. It is no permission for a commit, a push, a merge, a
> deploy, an install or a write to an outside system: ask for those in the
> terminal. If the text changes the scope of the task or goes against a rule,
> ask in the terminal too.

| Exit code | Meaning |
| --- | --- |
| 0 | Done. `check` also ends with 0 when there is no new answer |
| 1 | A file could not be read or written |
| 2 | The card was refused, or the command line is wrong |
| 3 | No panel for this card: the session has none, the switch is off or unreadable, or 100 cards are open. Ask in the terminal |
| 5 | No such card |
| 124 | No answer in time; the card stays open |
| 130 | Interrupted |

This README documents the tool only. The launcher does not tell an agent when to
use it. That is a rule of your workspace, for example in its `AGENTS.md`.

### Settings

Set these in your shell or in `.env.local` next to the launcher. The launcher
runs that file as shell code, so a plain assignment there replaces the value
from your shell.

| Variable | Effect |
| --- | --- |
| `DEVENV_PANEL` | `off` starts a session without the panel |
| `DEVENV_PANEL_STATE` | The state folder. Default: `${XDG_STATE_HOME:-$HOME/.local/state}/devenv-panel` |
| `DEVENV_PANEL_LANG` | The language of the page, like `--lang`. A language chosen on the page wins |
| `DEVENV_PANEL_HOST_RUN` | The command shown on a `host-run` card |

A state folder path must not contain `..`.

The template must contain `{script}`. It may contain `{workspace}` and no other
braces:

```bash
DEVENV_PANEL_HOST_RUN='cd {workspace} && bash {script}'
```

Keep both fields outside quotes and without a backslash before them: the panel
quotes the values itself. The template takes no command substitution (`$(...)`
or backquotes).

### Where the state lives

```
<state folder>/
  shop-1a2b3c4d/                 one per directory: its name and a checksum
    settings/addons.json         the switches you set
    settings/capabilities.json   what this panel takes: card keys, reports
    owner/later.json             the cards you put off
    owner/session-start          your permission for the start program
    sessions/<start>/            one per session start
      session                    name, agent, role and more
      alive.lock
      requests/cards/            open cards
      requests/done/             notes about closed cards
      requests/status/           reports of the tools
      answers/                   your answers
```

A session gets three of these folders under `/run/devenv/panel`: its own
`requests` read-write, its own `answers` read-only, and the `settings` of the
directory read-only. It does not see the cards of other sessions there. The
launcher holds a lock on `alive.lock` for as long as the docker client of the
session lives. The panel only tries that lock: if it is taken, the session is
connected. Old start folders are not removed yet.

If the launcher cannot set this up, it prints why, and the session starts
without the panel.

### The Conveyor

The Conveyor reads `docs/<folder>/CONTEXT.md`. It uses the topmost status block,
written as a quote, and the first table under `## Work` if there is one:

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
| Owner | `Waiting for` starts with `owner` |
| PR and CI | `Waiting for` starts with `ci` |
| Done | State `done` |

When the table has a `State` column, its rows are placed instead of the ticket.
A row without a known state is left out. **Owner** and **PR and CI** hold one
extra item for the ticket. A file without a known `State` in its status block is
counted on the tab and not shown.

### Add-on descriptions

The Add-ons tab can also describe the tools of your workspace. These are not the
image [add-ons](#add-ons) of `--with`. Each file is
`.agents/addons/<id>.conf`, for example `.agents/addons/selftest.conf`:

```ini
# lines of key=value
title=Session self-test
what=Checks that the rules of a session are in place. It changes nothing.
agents=claude,codex,agy
configured=always there
order=20
```

`title`, `what` and `configured` are free text; each takes a Russian variant,
such as `title.ru`. `agents` is a list of `claude`, `codex` and `agy`. `order` is
a number from 0 to 9999, 1000 by default. The id is made of lowercase letters,
digits and `-`, at most 40; `inbox` is taken by the panel. Nothing runs or
sources these files, and they cannot name a command, a link or a default value.

Three more keys are optional:

| Key | Value | Meaning |
| --- | --- | --- |
| `switch` | `yes` | The tool gets a switch with three positions: by default, on, off |
| `status` | `session` | The tab shows what each session reports for this id |
| `format` | `1` | The format of the file. The panel does not use a file with another one |

The panel uses at most 50 files of 8 KiB, with 400 characters for a value. A file
that breaks a rule becomes a notice.

**A switch is a wish that the tool reads.** The panel turns nothing on or off by
itself. *By default* means that nothing is stored and the tool decides. Only your
click stores a value, in `settings/addons.json` on the host, for all sessions of
the directory; they can read it and not change it.

*On* and *off* are for the description as it was shown to you. The page sends its
SHA-256 (`seen`) with the click. When a session changed the file after your look,
the panel refuses the click (`description-changed`), stores nothing and shows the
new text. With the value the panel stores that SHA-256, so the tab can say that
the description changed after your click. *By default* needs no description.

A stored value stays visible until you set *by
default*, also when the description changes, no longer asks for a switch or goes
away: the tool can still read the value. Without a description that asks for a
switch you can only set *by default*. The panel keeps at most 100 values; the
oldest without such a description go first.

**A report is what a session says.** It proves nothing and permits nothing: a
session can write any report itself, also without running the tool. A report has
one of the states `ok`, `warn`, `fail` and `running`, a time, and a summary of at
most 200 characters. The panel shows the last report of each session that it
lists: one that is connected, or one with a card that waits. The report of
another session is not shown any more. Under the reports, the row of a tool names
the connected sessions that have no usable report for it. The line covers the
sessions that the panel shows: those of the CLIs that the tool names in `agents`
(of every CLI when it names none), and shell sessions. It is missing when all of
these have reported, and when the panel cannot name them all. The line says only
that no report is there: a session of an older image cannot send one, and two
starts of one session name look the same.

In one read the panel looks for at most 1000 files, one for each listed session
and each tool with `status=session`. It takes at most 300 of them, of at most
4 KiB each, and at most 96 KiB of reports together. Over a bound a notice says
that there are too many, and the row of a tool says when reports of it were left
out.

### How a tool reads its switch and reports

The image has a command for this, `panel-addon`. `ID` is the name of the
description file without `.conf`.

| Command | What it does |
| --- | --- |
| `panel-addon switch ID` | Prints `on`, `off` or `unset` (by default) |
| `panel-addon report ID STATE [SUMMARY]` | Reports for this session, in place of its last report for this id |

| Exit code | `switch` | `report` |
| --- | --- | --- |
| 0 | On | Written |
| 1 | Off | The file could not be written |
| 2 | Unset: use your own default | Wrong arguments, or a summary that is too long or holds a control character |
| 3 | Cannot tell: no panel, unreadable settings or wrong arguments | No panel here, or it or the session is too old for reports |

A guard must stay on when `switch` ends with 3, or with any code that is not in
this table. For a tool that is on by default:

```bash
status=0
panel-addon switch selftest >/dev/null 2>&1 || status=$?
if [ "$status" -eq 1 ]; then
    exit 0                       # only a clear "off" turns it off
fi
panel-addon report selftest running || true
```

`panel-addon` does not know whether `devenv panel` runs at the moment. It checks
no description: a report for an id without `status=session` is written and not
shown. The switch `inbox` belongs to `owner-ask`; when it is unset, it is on.

### Adding a part to the panel

**Activity**, the Conveyor, the Add-ons tab and the Help are *units*. A new tab
with its own data is one reader in Python, one page script, an optional style
sheet, their tests, and one entry in `UNITS` in `panel/devenv_panel/units.py`.
Nothing else changes. A tab that only shows what the state object has already,
like Activity, needs no reader. The order of the entries is the order of the
tabs after **Questions**:

```python
Unit(id="reports", read=reports.read_unit, most_bytes=64 * 1024, folder="reports",
     script="reports.js", style="reports.css"),
```

| Field | Meaning |
| --- | --- |
| `id` | Lowercase letters, digits and `-`, at most 31 characters, a letter first. `inbox` is taken |
| `read` | The reader. Leave it out for a tab without data |
| `most_bytes` | The most its data may take as JSON. All units together may take 1 MiB |
| `refresh_seconds` | The seconds between two reads while nothing is written. The default is 2. A write of the owner makes every unit due at once |
| `folder` | What the notices about the unit name. The default is its id |
| `script`, `style` | File names in `panel/devenv_panel/static/units/`, of lowercase letters, digits and `-`. `style` is optional |

The panel does not start when an entry breaks a rule or a file is missing.

**The reader** is `read(context)` and returns `(data, notices)`:

- `context` has `workspace` (the open directory, only during the call), `now`,
  `switches` and `sessions` (copies of those in the state object), `described`
  (the digests stored with the switches) and `session_file(start, name,
  most_bytes)`, which gives the bytes of `requests/status/<name>` of a session
  in `sessions`, or `None`, and nothing else.
- Sessions write what it reads, so it opens files only through `safe_read`, with
  a limit on everything. It writes nothing and starts no program.
- `data` is any JSON value, a new one each time: the panel keeps it and sends it
  to several requests. `notices` is a list like the one of `addons.py`, at
  most 64 KiB as JSON. A reader that returns something else counts as failed.
- It never runs twice at the same time. The request that finds the unit due waits
  for it, so it must be quick. Other requests get the last value.

In the state object the unit is `units.<id>`, with `data`, `read_at` and
`problem`. `problem` is `null` or one word: `failed` (the reader raised, or the
directory cannot be opened), `slow` (a read runs for more than 30 seconds, and
`data` is the last value), `too-big` (over `most_bytes`), `not-read` (no value
yet) or `cut` (the whole state was over 2 MiB). The other units and the questions
are shown in every case.

**The page script** is one plain script without a build step, in the frame of
this example. It calls `devenvPanel.registerTab` once, while it loads:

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

- `strings` holds every text in English and Russian, as a plain literal; `tab`
  is the name of the tab. `count(entry, panel)` gives a text or a number for the
  tab, or `null`. An optional `open(part, panel)` shows one part when another
  tab asks for it with `panel.openTab(id, part)`.
- `render(root, entry, panel)` draws into `root`; `entry` is `units.<id>`, or
  `null` for a unit without data. It runs when the tab is opened, after every
  new state while the tab is in view, and after a language switch, so it must be
  cheap to repeat: `panel.ui.renderWhenChanged` builds a node again only when
  its content or the language changed, and keeps the focus. A unit that needs no
  data sets `showsBeforeState: true` and is drawn before the first state.
- `panel` gives `t(key, values)` and `table(name)` (the unit's own texts first,
  then the page's), `language()`, `ui` (the shared helpers of `ui.js`),
  `state()` (the last state object, read only), `redraw()` after a choice of
  the unit's own, `openTab(id, part)`, `control(name)` for a control that the
  core owns, and `write(focusKey, path, body, onDone)`: one write at a time,
  and `onDone` gets `''` or an error code. While another write runs the call
  does nothing, and `onDone` is not called when the page's key is no longer
  valid.
- A unit keeps its choices to itself and touches no node outside `root`. It shows
  text as text, never as HTML.
- The page shows the line for a `problem` itself. When the script throws, its tab
  says so, and the other tabs work on.
- Every selector of the style sheet starts with `[data-unit="<id>"]`.
- `tests/test_panel_page_texts.py` checks the frame, the texts and the
  selectors, and that the script names nothing of the page but `devenvPanel`.
- `tests/test_panel_page_behaviour.py` runs the scripts of the page in node, on a
  small stand-in for the DOM: what a click sends, and what the page shows after
  an error. A new part gets its cases in `tests/page/`.

Units are code, so they come only from this repository. A file in the workspace,
such as an add-on description, is always data.

### What holds and what does not

What holds:

- Of the panel's folders, a session can write only its own `requests`. Answers
  and settings are read-only for it.
- An answer names the SHA-256 of the card file. If the card changes, the answer
  is void.
- A session can write the files the panel reads, so the panel follows no link in
  them, waits for no FIFO, and limits every read and listing. A refused card,
  answer, report or add-on file becomes a notice without its content.
- The server listens on `127.0.0.1` only. Every API call needs the token and an
  exact `Host`, and every write an exact `Origin`. It sends no CORS header and a
  strict content security policy. The panel writes the token to no file; the
  browser tab keeps it.
- The state folder must be yours and closed to others (mode 0700). It must not
  lie inside the session's directory, or contain it. Otherwise the panel is off:
  a session mounts its directory read-write, so it could write every answer.
- The panel runs no program.

What does not hold, or is not there:

- An answer is a choice inside the task, not a permission. The agent is told so,
  and nothing enforces it.
- **A session whose directory holds the state folder can read and write every
  answer**, for example one started in your home directory. The launcher warns
  and starts it anyway.
- Another process of your user on the host can read and change the state folder.
- You run a host script with your own rights. The session wrote it and can still
  change it after the card, since the SHA-256 covers the card only. Read it
  before you run it.
- `owner-ask` does not know whether `devenv panel` is running. A card sent
  without it waits until you start the panel.
- A session that never calls `owner-ask` asks in its terminal as before.
- The panel does not see processes: neither what a session does nor whether a
  host script runs.
- Without an open page nothing tells you that a question waits: the number in the
  title, the icon and the notifications all come from the page.
- Old start folders pile up. The panel reads the newest 1000.

### Tests

The tests need no Docker:

```bash
python3 tests/test_owner_ask.py
for test in tests/test_panel_*.py; do python3 "$test" || break; done
```

`tests/test_panel_page_behaviour.py` needs `node` on `PATH` and no package.
Without `node` it is skipped, and then nothing checks what the page does.

To look at the page on demo data, run
`python3 tests/panel_demo_state.py EMPTY_FOLDER` and then the command it prints.
`python3 tests/panel_page_stub.py` serves the page alone on example data, for
work on the page.

---

## A start program of the workspace

A workspace can have one program that runs at the start of every session, for
example a self-test that reports to the [owner panel](#the-owner-panel). It is
the executable file `.agents/session-start` in the directory you launch from.
**It is off until you allow it**, on the host, for each directory:

```bash
cd ~/projects/shop
devenv session-start on       # allow it; prints what you allow
devenv session-start          # or `status`: `on` or `off`, and the file with the permission
devenv session-start off      # take the permission back
devenv --no-session-start claude    # allowed, but not in this session
```

These commands need no Docker. `devenv -- session-start` runs a command of that
name in the container instead. The image must have the helper for it: run
`devenv --build` once, with the same `--with` flags if you use add-ons.

### What you allow

The program runs because you opened a session: before any agent, before any
permission check of an agent, as the session's user, with the network and the
credentials of that session. Every session of the directory can change the file,
so **one session can leave code for all later sessions**, also for one with more
access, such as a GitHub login. If you do not want that, leave it off.

- The permission is for the path of the directory, not for the content of the
  file. The file usually starts other files of the workspace, so a checksum of
  it would promise more than it holds.
- The permission is the file `owner/session-start` in the panel's
  [state folder](#where-the-state-lives), with exactly two lines: `on` and the
  full path of the directory. No session has it as a mount. It does not count
  when it holds anything else, when the file, the state folder or a folder between
  them is a symbolic link or belongs to another user, or when one of these folders
  is open to others. `devenv session-start` then prints `off` and why.
  Should two directories have the same project folder, by name and checksum, the
  permission counts only for the one that it names.
- `devenv session-start off` is for new sessions. It does not stop a session that
  has already started, or what its start program left running.
- **A session whose directory holds the state folder**, for example one started
  in your home directory, can write any file there, this one too, also for
  another directory. The launcher warns at such a start and gives that session no
  start program.
- `DEVENV_SESSION_START` tells the image about the permission. The launcher sets
  it to `on` or `off` at every start: a variable of that name in your shell, in
  `.env.local` or in the image of an add-on has no effect. `DEVENV_PANEL=off` does not turn the start program off.

### How it runs

The program runs once, before the session's command, after the egress filter is
in place. The command starts when it has ended.

- It must be a regular file with an execute bit, and it needs a `#!` line.
  Neither the file nor `.agents` may be a symbolic link. Otherwise nothing runs,
  and nothing is said. These checks keep the run inside the files of the
  workspace; they do not say that the content is good. They hold at the moment the
  helper looks: a session that changes the file at that moment is not stopped by
  them.
- It starts in `/app` with the environment of the session, without a terminal,
  and with `/dev/null` as input and output. Nothing it prints is shown.
- It has 5 seconds for everything. The limit is for the program: a workspace
  whose file system does not answer blocks the start, as it would block the
  command. After the 5 seconds the program is killed with its process group. What
  is left in the group when the program ends is killed as well. What it started
  in a session of its own (`setsid`) can go on.
- When it fails or takes too long, a session with a terminal prints one line that
  points to the Add-ons tab. The program has to report there itself, see
  [How a tool reads its switch and reports](#how-a-tool-reads-its-switch-and-reports).
- The command starts whatever happened to the program. Only a stop signal
  (`SIGTERM`, `SIGINT`, `SIGHUP`) while the program runs ends the session instead,
  with 128 plus the number of the signal.
- It never runs as root, and `docker exec` does not start it.

With the permission, the command is started by the helper. A command that is not
there still ends with 127, and one that cannot be executed with 126. A command
file without a `#!` line is run by `sh`, as without the permission.

### Its tests

They need no Docker. The launcher's part is in `tests/test_panel_launcher.py`,
the image's part here:

```bash
python3 tests/test_session_start.py
```

---

## Updating agents

Every agent installs its latest release when the image is built, and the image
keeps that version until you ask for another:

```bash
./devenv --update
```

It reinstalls the three agents and prints what landed in the image;
`./devenv --versions` prints the same later, from
`/opt/devenv/versions.txt`. The layers below the agents — Debian packages,
mongosh — come from the build cache unless the base image has changed. To
rebuild those as well, run `docker build --no-cache -t devenv:local .`.

`./devenv --build` does not move the versions. With "latest" as the version
nothing in the Dockerfile changes between builds, so it keeps the agents of the
image it replaces — as long as their layers are still in the build cache. Once
they have been pruned, it installs whatever is latest at that moment.

What this costs: builds are not reproducible. Two machines that last updated on
different days run different versions, and a release with a regression reaches
you as soon as you update. To hold an agent back, pin it with a build argument:

```bash
docker build --build-arg CLAUDE_CODE_VERSION=2.1.263 \
             --build-arg CODEX_VERSION=0.153.4 -t devenv:local .
```

Claude Code also accepts `stable`, a release about a week old that skips
releases with major regressions. **Antigravity CLI cannot be pinned**: its
installer takes no version and only fetches the manifest's current build.

---

## The egress filter

Domains in `allowlist.txt` are resolved when the container starts and pinned as
addresses. Everything else is rejected. Literal IPv4 addresses and CIDR blocks
are accepted as they are.

Editing the list needs no rebuild — change the file, restart the container.

**What this is not.** It is a speed bump, not a wall:

- Large CDNs rotate addresses. A long session may start seeing denials for
  hosts that worked earlier. Restart to re-resolve, or list the service's
  published ranges — see [Known limitations](#known-limitations).
- Anything reachable is a potential exfiltration channel, and development
  requires reaching a git host. An allowlist containing GitHub does not prevent
  a determined agent from pushing data to it.

The protections that actually matter are procedural: keep production
credentials out of the container, and review diffs before merging.

Use `--open` when you are fighting a dependency and need the filter out of the
way. It prints a warning; that is deliberate.

### Seeing what the filter rejected

A rejected connection fails in the container with "connection refused". To see
which rule it met, read the filter's counters from the host, using the session
name printed at its start:

```bash
docker exec -u root devenv-my-service-1a2b3c4d-claude-1 \
    iptables -L OUTPUT -v -n --line-numbers
```

`docker ps --filter "label=devenv=$PWD"`, run in the project directory, lists
the sessions there with their names. Each session has a filter of its own.

`pkts` counts the packets each rule matched. Repeat the failing request and see
which line moves: the `REJECT` at the end means nothing let it through; the
`match-set devenv-allow` line is the allowlist; `--host-port` adds one line per
port. `ip6tables` in place of `iptables` shows the IPv6 side, and
`ipset list devenv-allow` the addresses the allowlist resolved to at start —
compare them with `getent ahostsv4 <host>` in the session when a host that
used to work is refused.

**The log is empty by default.** The filter also has a `LOG` rule, limited to
10 entries a minute, with the prefix `devenv-deny:` (`devenv-deny6:` for
IPv6), but `dmesg` and `journalctl -k` on the host show nothing from it. The
rule fires in the container's network namespace, and the kernel discards
netfilter log output from any namespace but the host's own unless told
otherwise. If you want the log, switch that on — on the host, for every
container's namespace at once:

```bash
sudo sysctl -w net.netfilter.nf_log_all_netns=1
sudo journalctl -kf | grep devenv-deny
```

Set it back to `0` when done; it does not survive a reboot unless written to
`/etc/sysctl.d`.

---

## Reaching services on the host

A dev server, a database in a docker container on the host, an API the project
talks to locally — the egress filter blocks all of them, since the host is just
another address. `--host-port` opens one TCP port on the host for one session:

```bash
devenv --host-port 3000 claude
devenv --host-port 3000 --host-port 27017 claude    # repeatable
```

```
devenv: host ports open this session: 3000 27017 (host.docker.internal)
...
devenv: host access: 172.17.0.1 tcp/3000 tcp/27017
```

Inside the session the host is `host.docker.internal` —
`http://host.docker.internal:3000`, `mongodb://host.docker.internal:27017`.

**What it opens, exactly.** The launcher checks each port (a number from 1 to
65535, no leading zero), drops duplicates, adds
`--add-host=host.docker.internal:host-gateway` and hands the ports to the
container. The filter then adds one rule per port: TCP to that port on the
host's gateway address, nothing else. Every other port on the host stays
closed, and so does UDP. Like `--nested-sandbox`, it is a flag only, with no
setting in `.env.local`: a hole in the filter is chosen per session, not once
and forgotten. With `--open` there is no filter to open, and the launcher says
so; `host.docker.internal` is still added.

**Why not put the gateway in `allowlist.txt`.** The allowlist matches
addresses, not ports. Listing the host's address would open every service on
it — sshd, every database, a docker API listening on TCP — to the session.

**Where the address comes from.** Only from the container's `/etc/hosts`, the
entry docker writes for `--add-host=host.docker.internal:host-gateway`. DNS is
never asked: on Docker Desktop and WSL the host's resolver answers for
`host.docker.internal` by itself — a container started without `--add-host`
got `127.0.0.1` that way — and whatever address DNS returned, the ports would
be opened to it. The address must also be private (10/8, 172.16/12,
192.168/16): `host-gateway` is the address of docker's bridge, which always is,
so loopback, `0.0.0.0` or a public address means the entry did not come from
`--add-host`. In any of these cases — no entry, two different addresses, an
address that is not private, a malformed port — the container refuses to start
rather than open anything. The ports are checked again inside the container
for the same reason: the filter runs as root, and its input is an environment
variable anything starting the container could set.

### The service has to listen where the container can reach it

Traffic from the container arrives on the docker bridge, not on the host's
loopback. **A service bound only to `127.0.0.1` on the host is unreachable**
from the session, port open or not.

- A process you run yourself: bind it to `0.0.0.0` (`--host 0.0.0.0`,
  `HOST=0.0.0.0`, whatever its option is called). That also exposes it to your
  local network, which is fine on a laptop at home and worth a thought
  elsewhere.
- A service in docker on the host: keep the loopback publication and add one on
  the bridge address. The service is then visible to containers, and still not
  to your network:

  ```bash
  docker run -p 127.0.0.1:27017:27017 -p 172.17.0.1:27017:27017 mongo
  ```

  ```yaml
  # compose
  ports:
    - "127.0.0.1:27017:27017"
    - "172.17.0.1:27017:27017"
  ```

  `172.17.0.1` is the address of the default bridge. If yours differs, the
  `host access:` line at session start prints the one in use.

If the port is open and the service listens on the right address but the
connection still times out, look at the host's own firewall (firewalld, ufw):
traffic from the bridge to the host goes through it.

---

## An agent's own sandbox

Codex sandboxes the shell commands it runs, with bubblewrap and user
namespaces. Neither works in here by default: docker's seccomp profile denies
unprivileged user namespaces, so every command Codex attempts fails with

```
bwrap: No permissions to create a new namespace
```

after which Codex asks you to approve the command and runs it with no sandbox
at all. Nothing is broken — commands do run — but the `Workspace (Ask for
approval)` in its header only delivers the second half, and you approve every
command by hand.

Installing the `bubblewrap` package does not help. Debian's binary is not
setuid and fails identically; what blocks it is the seccomp profile, not the
missing package.

`--nested-sandbox` lifts that:

```bash
devenv --nested-sandbox codex
```

Measured with it on: user namespaces work, `codex sandbox` runs commands
instead of failing, writes outside the workspace are refused, and network from
a sandboxed command is blocked. The egress filter is unaffected — the allowlist
still applies to the session as a whole. Whether it also stops the per-command
approval prompts is Codex's own policy rather than something this flag decides.

**What it costs.** The session runs with docker's seccomp filter off, widening
the set of syscalls reachable from inside the container. The session's process
is unprivileged and holds no capabilities, which limits what that is worth to
an attacker, but the reduction is real. It is a per-session flag with no
environment variable behind it on purpose: this should not be something set
once in `.env.local` and forgotten. `--cap-add=SYS_ADMIN` would work too, and
is worse — a capability that is itself a way out of a container.

**What it does not fix.** Codex's sandbox restricts writes and network, not
reads: a sandboxed command can still read anything in the container, mounted
credential volumes included. Launch with `devenv codex` to mount only the
Codex credential volume.

Claude Code and Antigravity CLI do not sandbox their own commands, so the flag
changes nothing for them.

---

## Resource limits

Nothing is limited by default. A session may use every core and all the memory
on the machine, which is what you want while you are watching it and the wrong
thing as soon as a second agent — or you — needs the machine to stay
responsive. Set these in `.env.local`; unset means unlimited.

| Variable | docker flag | Effect |
| --- | --- | --- |
| `DEVENV_CPUS` | `--cpus` | CPU share. Read the next section before picking a number |
| `DEVENV_MEMORY` | `--memory` | Memory ceiling for the session |
| `DEVENV_MEMORY_SWAP` | `--memory-swap` | Total of memory plus swap. Defaults to `DEVENV_MEMORY`, which means no swap |
| `DEVENV_PIDS` | `--pids-limit` | Cap on processes and threads |

`DEVENV_PIDS` earns its place. A runaway install or test runner multiplies
processes faster than it burns CPU, and without a cap it takes the host down
rather than the session. Exceeding it looks like `sh: 0: Cannot fork`.

### `--cpus` is a quota, and your build tools disagree about what it means

Worth knowing before you pick a number, because it can make a limited session
slower than an unlimited one: **`--cpus` caps the CPU share, not the number of
cores the container can see.** Measured in this image:

| `docker run` | `nproc` | Node's `os.availableParallelism()` |
| --- | --- | --- |
| `--cpus=4` | **16** | 4 |
| `--cpus=2.5` | **16** | 2 |
| `--cpuset-cpus=0-1` | 2 | 2 |

Node reads the cgroup quota, so Node-based tooling sizes its worker pools
correctly. `nproc` reads the CPU affinity mask, which a quota does not touch,
so it goes on reporting the host's core count. Anything built on it —
`make -j$(nproc)`, `pytest -n $(nproc)`, a `Makefile` written years before
containers — will start sixteen jobs to share four cores and thrash the
scheduler. If your project does that, pass the job count explicitly, or use
docker's `--cpuset-cpus`, which does change `nproc` because it changes the
mask.

Whole numbers are worth preferring as well: `availableParallelism()` floors the
quota, so `--cpus=2.5` gives Node the same 2 as `--cpus=2`.

### A memory limit is only as hard as its swap limit

`--memory` on its own is not a ceiling. Measured on cgroup v2: with
`--memory=128m` and nothing else, `memory.swap.max` is a further 128 MiB, and a
container allocating 200 MiB carries on quite happily — by swapping. Docker's
default turns `8g` into 8 GiB of RAM plus 8 GiB of disk.

So `DEVENV_MEMORY_SWAP` defaults to whatever `DEVENV_MEMORY` is. That sets the
total to the memory limit, which leaves nothing for swap:

```
DEVENV_MEMORY=8g          # → --memory=8g --memory-swap=8g
```

The trade is real. With swap off, a build that overshoots is killed — SIGKILL,
exit 137, `Killed` in the output — rather than slowed down. That is the
intended behaviour: a dead agent is obvious and restartable, while a machine
paging 8 GiB to an SSD is neither, and it drags down everything else on the
host. If you would rather have the slowdown, ask for it:

```
DEVENV_MEMORY=8g
DEVENV_MEMORY_SWAP=12g    # 8 GiB of RAM plus 4 of swap
#DEVENV_MEMORY_SWAP=-1    # unlimited swap
```

Because the value is a *total*, it can never be less than `DEVENV_MEMORY`. The
launcher checks that before it starts anything and names the variable at fault;
docker's own message here is `Minimum memoryswap limit should be larger than
memory limit`, which is vague and, on the "larger" part, wrong — equal values
are allowed and are the whole point.

### Checking that a limit is real

Docker accepts `--memory` on systems where the cgroup memory controller is
unavailable: it prints a warning, and the limit does nothing. From inside:

```bash
devenv -- cat /sys/fs/cgroup/memory.max /sys/fs/cgroup/memory.swap.max
```

Numbers are limits; `max` means there is none. On cgroup v1 the files are
`memory.limit_in_bytes` and `memory.memsw.limit_in_bytes` under
`/sys/fs/cgroup/memory/`.

---

## What is in the image

Base `node:24-slim`, running as user `node`, working directory `/app`.

- Claude Code, Codex CLI, Antigravity CLI — native installers, in `~/.local/bin`
- Node.js and npm from the base image
- `mongosh`
- `git`, `curl`, `jq`, `zstd`
- `iptables`, `ipset` for the egress filter
- Python 3, with a virtualenv on `PATH` — see [Python](#python)
- `LANG=C.UTF-8`, so text handling is not ASCII-only. Note what that does and
  does not buy: the encoding is UTF-8, but collation and case conversion stay
  C-locale, so `sort` orders by byte value and `tr '[:lower:]' '[:upper:]'`
  leaves non-ASCII alone. Locale-aware sorting or case folding needs a real
  locale — `apt-get install locales` and `locale-gen`, which the image
  deliberately does not carry

More goes on top per session with add-ons — a browser for MCP, for one. See
[Add-ons](#add-ons).

The container starts as root only long enough to apply the filter, then
`setpriv` drops to `node` for the session. There is no `sudo` in the image.

---

## Python

`python3`, `python` and `pip` all resolve to a virtualenv at
`/opt/devenv/venv`, which is on `PATH`. Installing a library takes no flags and
no environment variables:

```bash
pip install requests
```

The indirection is there because a plain Debian `python3` is a dead end. pip is
not installed alongside it (`No module named pip`), the interpreter is marked
externally-managed so pip would refuse to write into it in any case, and the
usual `pip install --user` escape lands in `~/.local`, which is read-only here
to keep the agent versions fixed. None of that applies inside a virtualenv.

The venv is writable — it has to be — but it sits *after* the agent
directories in `PATH`, so a package that installs a console script named
`claude` cannot shadow the real one.

**Packages do not survive the session.** The venv itself is part of the image
and is there at every start, but anything added to it lives in the container's
writable layer and goes with `--rm`. That is the same bargain as everything
else here: the project persists, the container does not. Dependencies that
belong to the project belong in a virtualenv inside it, which persists and
stays per-project:

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

`pypi.org` and `files.pythonhosted.org` are in `allowlist.txt` already, and
they are enough: wheels and builds from source both work through the egress
filter.

---

## Add-ons

Some sessions need tools the image should not carry for everyone — a browser
for end-to-end work, or a GitHub CLI that can act on your account. An add-on is
an image layered on top of the base, chosen per run:

```bash
devenv --build --with playwright          # build the base, then the add-on on it
devenv --with playwright claude           # run on it
devenv --versions --with playwright       # what the add-on image contains
```

An add-on is a directory `addons/<name>/` with its own `Dockerfile`. Nothing
changes for a session started without `--with`; the add-on is part of the
session only when it is named.

**Names and tags.** A name is lowercase letters, digits and `-`, starting with
a letter or digit — no `/`, no `.`, since it becomes both a path and part of a
tag. `--with` is repeatable; the names are deduplicated and sorted, so the same
set is the same image whatever order the flags came in. The tag is the base's
with each name appended after `_`:

```
devenv:local                           base
devenv:local_playwright                --with playwright
devenv:local_a_b                       --with a --with b
devenv:local_a-b                       --with a-b
```

The separator is `_` because a name cannot contain it, so a tag maps back to
exactly one set of add-ons. With `-`, `--with a-b` and `--with a --with b`
would share a tag, and building one would silently replace the other.

**Building.** `--build --with x` builds the base as a plain `--build` would,
then each add-on in turn on top of the previous image. `--update --with x`
refreshes the agents in the base (with `--pull`) and rebuilds the add-ons on
it; `--pull` is for the base only, since an add-on's `FROM` is a local image
no registry has. Each add-on's build context is its own directory and nothing
else — no repository files, no `.env.local`.

**A stale add-on image.** `devenv --update` without `--with` rebuilds only the
base. The add-on images stay on the old base, with the old agents. Each add-on
image records the ID of the base it was built on, and a session with `--with`
compares it with the base as it is now:

```
devenv: devenv:local_playwright was built on an older devenv:local, so its
devenv: agents are the ones from before the base was last rebuilt.
devenv: rebuild it with: devenv --build --with playwright
```

The same warning, worded for the case, appears when the add-on image predates
the record or the base image is missing. It does not stop the session — the
image works, it is only older than expected. The suggested `--build` takes the
base from cache and rebuilds the add-ons on it.

### Writing an add-on

```dockerfile
ARG BASE_IMAGE=devenv:local
FROM ${BASE_IMAGE}
RUN ...
```

- **`ARG BASE_IMAGE=devenv:local` / `FROM ${BASE_IMAGE}`.** The launcher always
  passes the image to build on; the default only gives a plain `docker build`
  of the directory a valid `FROM`.
- **The build context is the add-on's directory.** `COPY` sees the files in it
  and nothing else.
- **The build runs as root; the session does not.** The base ends as root, and
  the entrypoint has to start as root to apply the filter before dropping to
  `node`. Do not set `USER` or override `ENTRYPOINT` — either breaks that.
- **Everything is installed at build time.** The session runs behind the
  egress filter, so an add-on that downloads at runtime would fail, or need its
  hosts in everyone's allowlist.
- **The base sets `HOME=/home/node` for every later stage.** A tool run as root
  that writes to `$HOME` (npm's cache, for one) leaves root-owned files in the
  session user's home. Run such steps with `HOME=/root`.
- **Commands go in `/opt/devenv/bin`**, root-owned and first on `PATH`, like
  the agents' wrappers. The writable virtualenv comes before `/usr/local/bin`,
  so a wrapper should call what it wraps by absolute path.
- **Append to `/opt/devenv/versions.txt`** to have `--versions` show what the
  add-on installed.

### `run.conf`

An add-on that needs something from `docker run` declares it in
`addons/<name>/run.conf`:

```ini
# comments and blank lines are ignored; spaces around key and value are trimmed
shm_size=1g
add_host=db.local:host-gateway
```

| Key | docker flag | Value |
| --- | --- | --- |
| `shm_size` | `--shm-size` | A size: a whole number with an optional unit — `1g`, `512m`. Once per file. Across add-ons the largest wins, and the launcher says which add-on set it |
| `add_host` | `--add-host` | `<hostname>:host-gateway` and nothing else. Repeatable; merged across add-ons without duplicates |

It is a declaration of values for a closed set of keys, not a list of flags,
and the launcher writes the flags itself. A pass-through, however filtered, is
a way to `--privileged`, `--cap-add`, `-v`, `--security-opt` or `--network`,
each of which undoes part of the sandbox from a file that looks like
configuration. New keys are added to the launcher one at a time, each with its
own check. `add_host` takes `host-gateway` only because an arbitrary address
would let an add-on point a name the allowlist trusts somewhere else — and it
names the host without opening it: reaching a port there is still
`--host-port`.

The file is read as data, never sourced or expanded. An unknown key, a value
that fails its check, a line without `=` or a second `shm_size` is an error
naming the add-on, the line number and the line, and it stops everything —
`--build` and `--update` included, before docker is called, so an add-on with a
broken `run.conf` cannot be built either. At session start each add-on prints
what it adds:

```
devenv: add-ons this session: playwright (image devenv:local_playwright)
devenv: add-on 'playwright' adds: --shm-size=1g
```

---

## The playwright add-on

A browser an agent can drive through MCP: open a page, click, fill in a form,
read the accessibility tree, take a screenshot.

```bash
devenv --build --with playwright
devenv --with playwright claude
```

| Component | Version | |
| --- | --- | --- |
| `@playwright/mcp` | 0.0.83 | Published 2026-09-28. `ARG PLAYWRIGHT_MCP_VERSION` in `addons/playwright/Dockerfile` |
| `playwright`, `playwright-core` | 1.64.0-alpha-1790635538000 | The exact build `@playwright/mcp` 0.0.83 depends on |
| Chromium | 155.0.8059.12 (r1247) | Chrome for Testing, the revision that playwright build expects, in `/opt/ms-playwright` |

`devenv --versions --with playwright` prints the three from the image.

- **Chromium is installed by the playwright from the server's own dependency
  tree**, not by a separately chosen `npx playwright@...`: each playwright build
  expects one browser revision, and the server pins a pre-release build. The
  build fails if the two would load different copies of `playwright-core`. The
  separate headless shell is not installed — the server runs the full Chromium
  even headless — and system libraries come with `--with-deps`.
- **`/opt/ms-playwright` is root-owned and read-only** to the session, as the
  agents' directories are.
- **`run.conf` asks for `shm_size=1g`.** Chromium keeps renderer memory in
  `/dev/shm`, and docker's default 64 MiB crashes tabs on heavier pages.
- **No other `docker run` changes**, and no `add_host`: a site on the host is
  reached with `--host-port`.

**Connecting an agent.** The command is `playwright-mcp`, on `PATH` in the
add-on image. For Claude Code, a `.mcp.json` in the project:

```json
{"mcpServers": {"playwright": {"command": "playwright-mcp", "args": []}}}
```

Other agents take the same command in their own MCP configuration. Started
without `--with playwright`, the session has no `playwright-mcp`, and the agent
reports the server as failed to start.

**What the wrapper passes.** `/opt/devenv/bin/playwright-mcp` sits ahead of the
package's own command of the same name and starts the server with:

| Flag | Why |
| --- | --- |
| `--headless` | The container has no display |
| `--browser chromium` | Without it the server asks for Google Chrome, which is not in the image |
| `--isolated` | The profile stays in memory; every start is a clean browser |
| `--no-sandbox` | Chromium's own sandbox needs user namespaces, which docker's seccomp profile denies. The container is the boundary: the renderer runs with the agent's rights, as `node`, behind the same filter |
| `--output-dir /tmp/playwright-mcp` | The server's default is `.playwright-mcp` in its working directory — `/app`, your project — where a snapshot and a console log land on nearly every call, one `git add -A` from a commit. `/tmp` goes with the container |
| `--file-paths absolute` | The server's default is paths relative to its working directory (`../tmp/playwright-mcp/...`), right only for an agent that resolves them from `/app`. Absolute paths work from any subdirectory |

The last two are defaults, left out when the project has chosen otherwise —
`--output-dir`/`--file-paths` among the arguments (`--x value` or
`--x=value`), `PLAYWRIGHT_MCP_OUTPUT_DIR`/`PLAYWRIGHT_MCP_FILE_PATHS`, or
`outputDir`/`filePaths` in the config file given by `--config` or
`PLAYWRIGHT_MCP_CONFIG`. The server ranks a flag above the environment and the
config file, so the wrapper looks for each rather than overriding it, and each
flag appears at most once. Any other arguments in the MCP config are passed
on. To keep the files in the project, pass the directory and ignore it:

```json
{ "command": "playwright-mcp", "args": ["--output-dir", ".playwright-mcp"] }
```

```bash
echo .playwright-mcp/ >> .gitignore
```

**What the browser can reach** is what the session can: hosts in
`allowlist.txt`, `localhost` inside the container, and ports opened with
`--host-port` as `host.docker.internal`.

**Moving to a newer `@playwright/mcp`.** Change `PLAYWRIGHT_MCP_VERSION` and
rebuild with `devenv --build --with playwright`. Take a release that has been
public for at least two weeks: a fresh one can carry a compromised dependency
before anyone has noticed. The browser follows the server's playwright on its
own.

---

## The gh add-on

The GitHub CLI, for an agent that reads pull requests and CI runs, pushes the
branch of its task, opens a pull request, comments on it and attaches
screenshots to it. The image carries the program and no credentials: a session
starts logged out and acts on GitHub as you only after you hand that one
session a token. Even then it can do only what the add-on's list allows
([What a session may do with gh](#what-a-session-may-do-with-gh)): closing,
reviewing and changing a repository are not on it, and merging only where you
allow it ([Letting a session merge](#letting-a-session-merge)).

```bash
devenv --build --with gh
devenv --with gh claude
```

| Component | Version | |
| --- | --- | --- |
| `gh` | The latest in GitHub's apt repository at build time, 2.99.0 or later | `ARG GH_MIN_VERSION` in `addons/gh/Dockerfile`. 2.99.0 is the first release with `--attach` on `gh pr create`, `gh pr edit` and `gh pr comment` |

`devenv --versions --with gh` prints the version in the image.

- **From GitHub's apt repository**, the source GitHub documents for Debian,
  signed with GitHub's keyring. The build checks the keyring's SHA-256
  (`ARG GH_KEYRING_SHA256`). When GitHub rotates the key, the build fails at
  that check: take the new value from `docs/install_linux.md` in cli/cli, not
  from the downloaded file. Debian has a `gh` package of its own; the build
  fetches only GitHub's index, so Debian's is never a candidate, and
  `apt-get update --error-on=any` fails when that index cannot be fetched. The
  build log shows `apt-cache policy gh`.
- **The build fails** if the version is not a plain release (X.Y.Z), is below
  `GH_MIN_VERSION`, or one of the three commands has no `--attach`. It also
  starts the add-on's three programs once, and fails unless the wrapper
  refuses `gh pr merge` (no merge file in the image) with its own message, `devenv-push` refuses a call
  without arguments, and the autonomous-mode hook answers "allow" with a
  marker and nothing without one.
- **It moves with the base.** `devenv --update --with gh` rebuilds the layer
  and takes the latest release; `devenv --build --with gh` keeps the cached
  layer and its version.
- **`/opt/devenv/bin/gh` is a wrapper.** It checks each call against the list
  below and runs `/usr/bin/gh` by absolute path. `/opt/devenv/bin` comes in
  `PATH` before every folder a session can write to, so an agent or a script
  that calls `gh` reaches the wrapper. The package's own `/usr/bin/gh` stays:
  you hand a session the token with it, and `devenv-push` takes the
  credentials from it.
- **Python in isolated mode.** The wrapper, `devenv-push` and the hook run with
  the system `/usr/bin/python3 -I`, so nothing from the session's writable
  virtualenv or from `PYTHON*` variables is loaded.
- **`GH_NO_UPDATE_NOTIFIER=1`**: the version is the image's, as the agents'
  are.
- **No `run.conf`**: nothing changes in `docker run`.

**One host to add to the allowlist first.** `--attach` uploads to
`uploads.github.com`, which the default `allowlist.txt` does not list.
`github.com` and `api.github.com` are listed already. Add the line to the
allowlist the launcher uses — `allowlist.txt` beside it, or the file named by
`DEVENV_ALLOWLIST_FILE` — before the session starts, since the list is read at
start. Otherwise attachments fail with "connection refused"; the filter's
counters show which rule refused them
([Seeing what the filter rejected](#seeing-what-the-filter-rejected)).

### What a session may do with gh

The wrapper runs these operations and refuses every other one before gh starts.
`N` is a pull request or run number, `OWNER/REPO` a repository.

| Operation | Flags |
| --- | --- |
| `gh auth status` | `--hostname github.com` |
| `gh repo view OWNER/REPO` | `--json`, `--jq` |
| `gh pr view N` | `--repo`, `--json`, `--jq`, `--comments` |
| `gh pr list` | `--repo`, `--json`, `--jq`, `--head`, `--base`, `--state`, `--limit`, `--author` |
| `gh pr diff N` | `--repo`, `--name-only`, `--patch` |
| `gh pr checks N` | `--repo`, `--json`, `--jq`, `--watch`, `--required` |
| `gh run view N` | `--repo`, `--json`, `--jq`, `--log`, `--log-failed`, `--job` |
| `gh run list` | `--repo`, `--json`, `--jq`, `--branch`, `--limit`, `--workflow` |
| `gh pr create` | `--repo`, `--head`, `--base`, `--title`, all four required; exactly one of `--body` and `--body-file`; `--attach` |
| `gh pr edit N` | `--repo`, required; at least one of `--title`, `--body`, `--body-file`, `--attach`, not both `--body` and `--body-file` |
| `gh pr comment N` | `--repo`, required; at least one of `--body`, `--body-file`, `--attach`, not both `--body` and `--body-file` |
| `gh pr merge N` | `--repo`, `--merge`, `--match-head-commit` (a full commit id), all three required; only for a repository and base branch in `/etc/devenv/gh-merge` ([Letting a session merge](#letting-a-session-merge)) |

`gh --version`, `gh --help` and `gh <operation> --help` run as well.
Everything else is refused: `pr merge` without your merge file, `pr close`, `pr reopen`, `pr review`,
`pr ready`, `release`, the `repo` commands that change a repository, `gh api`,
`gh auth` other than `status`, aliases, extensions, and every flag the table
does not list, `--draft` among them: a pull request a session opens is a normal
one, so a review that runs on new pull requests runs on it.

- **Flags as written in the table**, or as the short form gh gives them
  (`-R OWNER/REPO`, `-q`, `-H`, `-B`, `-t`, `-b`, `-F`, `-L`, `-s`, `-A`,
  `-c`, `-j`, `-w`, `-h`), each a word of its own. `-Rowner/repo` and grouped
  short flags are refused, and so is a flag given twice, except `--attach`.
- **Values are checked**: none may be empty, `--repo` is `OWNER/REPO`,
  numbers are digits, `--hostname` is `github.com`.
- **Files come from the project.** The file of `--body-file` and of each
  `--attach` must be an existing file that resolves, links followed, inside
  `/app` and outside `/app/.secrets`. `-`, gh's name for standard input, is
  refused, and so are pipes and devices. A relative `--attach` path counts
  from the current folder, as gh opens it from there; inside a body file, an
  image reference relative to that file's folder still finds its upload. An
  upload cannot be deleted from GitHub afterwards.
- **No pager and no prompts.** The wrapper runs gh with `GH_PAGER=cat` and
  `GH_PROMPT_DISABLED=1`, and `gh pr edit` and `gh pr comment` need the change
  on the command line, so gh never opens its pickers, an editor or a pager,
  even in a terminal.
- **`gh pr create` never pushes.** With `--head` given, gh does not push the
  branch itself; `devenv-push` does that first (below).
- **gh gets exactly what was checked.** The wrapper passes the arguments on in
  one form, every flag as `--name=value` and the number or the repository last,
  so gh cannot read them differently.

### Letting a session merge

By default no session merges. To let the sessions of one container merge pull
requests into chosen base branches, write a merge file into the container from
the host, one `OWNER/REPO BASE` per line:

```bash
id=...          # the session's full container ID, see "Handing a session a token"
printf '%s\n' 'owner/repo develop' \
    | docker exec -i -u root "$id" sh -c 'cat > /etc/devenv/gh-merge'
```

To end it: `docker exec -u root "$id" rm -f /etc/devenv/gh-merge`. It also ends
with the container. Like the autonomous-mode marker, the file is root-owned in
the root-owned `/etc/devenv`, so the session cannot write it.

With the file, the wrapper runs `gh pr merge N --repo OWNER/REPO --merge
--match-head-commit <commit id>` and nothing else:

- **The repository must be listed** (the name is compared without case);
  otherwise the call is refused before gh starts.
- **The base is checked just before the merge.** The wrapper asks GitHub for
  the pull request (`gh pr view N --repo OWNER/REPO --json
  baseRefName,state,isDraft`, always on github.com) and refuses a pull request
  that is not open, a draft, one gh cannot read, or one whose base branch the
  file does not list for that repository. It is a snapshot: someone who changes
  the base on GitHub in the second between the check and the merge is not seen;
  the session itself cannot (`gh pr edit --base` is refused).
- **A merge commit of the head that was checked.** `--merge` and a full
  `--match-head-commit` are required, so GitHub refuses the merge when the
  branch moved after the agent checked it. `--squash`, `--rebase`, `--admin`,
  `--auto`, `--delete-branch`, `--subject` and `--body` are refused. On a base
  that requires a merge queue, gh queues the pull request instead and the queue
  chooses the method: list only bases without a merge queue.
- **The autonomous mode approves by the command.** Its hook approves a merge
  call for a listed repository without asking GitHub; the wrapper's base check
  runs when the call does.
- **Branch protection still decides.** A rule that requires an approving review
  stops the merge, as it stops every merge with the token
  ([What holds and what does not](#what-holds-and-what-does-not)).
- **Every session of the container**, every agent in it, can merge while the
  file is there; the autonomous mode approves an allowed merge without a prompt
  for its one Claude session. Which agent merges is your project's rule.

### Pushing a branch: `devenv-push`

```bash
devenv-push <repository folder> <branch>
```

The only push the add-on offers a session. It sends the commit the local branch
points to, to the branch of the same name on GitHub, with the token you handed
the session. It refuses:

- `main`, `master`, `develop`, `staging`, `production`, `release`, any branch
  starting with `release/` or `release-`, and the repository's default branch
  as GitHub reports it;
- a folder that is not the top folder of a repository, and a repository whose
  `origin` is not one github.com repository;
- a partial clone (`git clone --filter`): the push needs every object in the
  repository itself. A shallow clone works.

It never forces, so a branch that moved on GitHub is not overwritten; it sends
no tags; it pushes the commit it read at the start, even if `HEAD` in the
shared worktree moves meanwhile. `refs/remotes/origin/<branch>` is not updated;
`git fetch` does that.

**The repository takes no part in the push.** From the repository it reads only
its top folder, the branch's commit, `origin`, whether it is a partial clone,
where its objects are and where a shallow history ends. The push runs from an
empty bare repository in a temporary folder that borrows those objects: no
config, no hooks, no remotes, no refs. So nothing in the
repository's config — `insteadOf` rewrites, a remote named like the URL,
proxy, TLS or header settings, `core.hooksPath`, `core.askPass` — changes
where the push goes or what runs, and the repository's `pre-push` hook does not
run. Git sees no system or global config and nothing from the caller's
environment; it gets the credentials of `/usr/bin/gh` for
`https://github.com`, with `HOME` set to the user's own home.

What it does not check: pre-commit, tests, the review, or what the commits
contain. Those are the rules of your project for the agent; you watch the rest.

`git push` itself stays as it was: Claude Code asks before it, and the session
has no credentials for it unless something sets them up.

### Autonomous mode for one Claude session

By default Claude Code asks before every `gh` and `devenv-push` call. To let
one Claude session run them without asking, until a time you choose, write a
marker into its container from the host:

```bash
id=...          # the session's full container ID, see the next section
session=...     # the Claude session's ID: ask the agent for $CLAUDE_CODE_SESSION_ID
end=$(( $(date +%s) + 8 * 3600 ))
printf '%s %s\n' "$end" "$session" \
    | docker exec -i -u root "$id" sh -c 'cat > /etc/devenv/gh-auto'
```

To end it early: `docker exec -u root "$id" rm -f /etc/devenv/gh-auto`. It
also ends at `end`, and with the container.

While the marker is valid, the add-on's `PermissionRequest` hook answers "allow"
for that one session, and only for a Bash call that is one of these, as plain
words:

- a `gh` call the wrapper would run, which the wrapper checks again when it
  runs;
- `devenv-push <folder> <branch>`.

A call that runs `gh` or `devenv-push` in any other form is refused by the hook
in the same window, with a reason the agent reads, and the agent runs it again
as one plain call; you are not asked. That covers any shell syntax in the call —
`;`, `&`, `|`, `<`, `>`, `(`, `)`, `$`, a backquote, a backslash, a new line,
`*`, `?`, `[`, `]`, `{`, `}`, `~`, quoted or not, or a `#` outside quotes, so
also `sleep 60; gh …`, `cd … && gh …` and `devenv-push … 2>&1 | tail` — and a
call the wrapper refuses. The hook finds such a call by the first word of each
command in the line; a here-document line that starts with `gh` also counts,
which costs the agent one retry and runs nothing. Everything else, `git push`
included, is asked as usual. The hook reads the marker last, just before it
answers; without a valid marker for the session it never answers, and Claude
Code asks. Another Claude session in the same container
has another ID and is asked as usual. The session cannot write the marker: it
is a root-owned file in the root-owned `/etc/devenv`. Codex and Antigravity do
not run Claude Code's hooks: their own approval settings decide.

### Handing a session a token

Done from the host, for one running session.

1. Create a token. The narrowest is a fine-grained personal access token with
   only the repositories the work needs, **Pull requests: read and write**,
   **Contents: read and write**, and a short expiry. Contents is what
   `devenv-push` needs. Leave out **Workflows**: without it, GitHub refuses a
   push that changes `.github/workflows`. gh accepts fine-grained, classic and
   OAuth tokens for `--attach` and checks that your account has write access
   to the repository; which token permissions the upload needs is not
   documented. The recipe is not yet tried end to end: gh's own help describes
   `--with-token` for classic tokens and favours `GH_TOKEN` for fine-grained
   ones, which a running session cannot be given from outside. Check the
   login, one `--attach` with a small image on a test pull request, and
   `gh run list` before relying on it. A classic token with the scopes gh's
   help names (`repo`, `read:org`, `gist`) is the documented route, but it
   reaches every repository you can. An organization may have to approve a
   token before it works on its repositories. Keep the token file outside the
   directory you launch devenv from: that directory is `/app` in every
   session.
2. List the sessions with their full container IDs, take the ID from the
   session's row, and use it for every command:

   ```bash
   docker ps --no-trunc --filter label=devenv \
       --format '{{.ID}}  {{.Names}}  {{.Label "devenv.role"}}  {{.Label "devenv"}}'
   id=...            # the ID from the session's row
   token_file=...    # the token file, outside the launch directory
   docker exec -i -u node "$id" /usr/bin/gh auth login --with-token < "$token_file"
   docker exec -u node "$id" gh auth status
   ```

   `/usr/bin/gh`, because the wrapper refuses `gh auth login`. The ID, because
   a name is freed when its session ends and the next session in the directory
   takes it: a command by ID fails rather than reach another session.
   `-u node` matters: without it gh runs as root with the session's
   `HOME=/home/node`, and leaves files there that the session cannot read.
3. To take it back:
   `docker exec -u node "$id" /usr/bin/gh auth logout --hostname github.com`,
   then revoke the token on GitHub or let it expire.

**What "only after you hand it a token" covers.** devenv gives a session no
GitHub credentials: none in the image, no volume for `~/.config/gh`, and no
`GH_TOKEN` from `.env.local`, since the launcher passes the container a fixed
set of variables. Two routes are outside its control: a token that is
already readable in the project directory, and a device-code login, which
works only if you approve the code in your browser — handing over a token by
another name.

### What holds and what does not

The wrapper, `devenv-push`, the hook and Claude Code's rules are barriers for an
agent that uses the commands it is given. They are not a boundary against a
session that sets out to get round them:

- **The token is readable.** With no keyring in the container, gh keeps it in
  plain text in `~/.config/gh/hosts.yml`. Every process in the session can read
  it — Claude through any command, Codex and Antigravity too — and call the
  GitHub API with it directly, past the wrapper: merge, close, push. A session
  can also keep a copy anywhere it can write, `/app` included. `gh auth logout`
  removes the account from `hosts.yml`, and the end of the session removes the
  container's own files, `hosts.yml` among them; a copy on a volume or in
  `/app` survives both. Only revoking the token, or its expiry, ends every copy.
- **`/usr/bin/gh` is still there.** Claude Code refuses gh called by its path,
  but not through `sh -c`, a script, or another agent.
- **The git config is the session's.** `/etc/devenv/gitconfig` is writable in
  the session, so `git push` with gh as its credential helper is one config
  line away.

The limits that hold are the token's own: its repositories, its permissions
and its expiry, and **branch protection** on the repositories. Protect the
default branch of each repository and the branches `devenv-push` refuses —
`main`, `master`, `develop`, `staging`, `production` and the release
branches — with a rule that requires a pull request with an approving review
and refuses force pushes and deletion. With
Contents: write, a token can merge a pull request through the API, and only
such a rule stops it. If your account is an administrator of the repository,
the rule must apply to administrators too (in a ruleset: no bypass for your
role), or the token passes it. Hand a token to a session you are watching, and
take it back when the work is done.

### Claude Code's rules

The add-on installs `/etc/claude-code/managed-settings.d/50-devenv-gh.json`:

- **`ask`** for `gh`, `devenv-push` and `git push`, also with options between
  `git` and `push` (`git -C <path> push`). A rule with a `*` before `push` also
  matches other git commands with the word `push` further on, a commit message
  for one, and asks for those as well.
- **`deny`** for gh called by a path that ends in `/bin/gh`, `/usr/bin/gh`
  among them, so Claude reaches gh only through the wrapper; and for
  `devenv-push` called by a path, so the `ask` rule always sees it. A command
  with `/bin/gh ` or `/devenv-push` in its text, in an argument for one, is
  refused as well.
- **The `PermissionRequest` hook** of the autonomous mode.

The rules prompt in auto mode as well, and "don't ask again" does not lift
them: an allow rule in your own settings does not outrank a managed `ask`.
What they do not cover:

- **The command text only.** `sh -c 'gh ...'`, a script that calls gh, or
  `curl` with the token do not match a rule. The wrapper still checks every
  `gh` call that reaches it.
- **One prompt per Bash call**, however many commands the call holds.
- **A `PermissionRequest` hook in your own settings** can answer the prompt in
  your place, as the add-on's does in autonomous mode.
- **Another managed source.** By default, managed sources are first-wins: if
  your organization delivers server-managed settings that set any policy,
  Claude Code reads those and skips this file, its rules and its hook with it.
  `/status` shows the source in force, `/permissions` the rules.

Codex and Antigravity do not read these rules: their own approval settings
decide whether they run gh. The wrapper and `devenv-push` apply to them as to
Claude, also in a login shell (`bash -lc`) with the startup files the image
ships: `/etc/profile` sets a `PATH` of its own there, and
`/etc/profile.d/devenv-path.sh` puts the image's `PATH` back for the session's
user, so `gh` is still the wrapper and not `/usr/bin/gh`.

**Network.** Besides `uploads.github.com` above, gh needs `github.com` and
`api.github.com`. GitHub's addresses can change during a session, and the
filter refuses them from then on; see [Known limitations](#known-limitations).

---

## Portability

Built and run on WSL2 with Docker CE. This section is what is known about
running it elsewhere, including the parts that have not been tested.

### SELinux (Fedora, RHEL, and relatives)

Whether you need anything here depends on the container engine, not on what
`getenforce` says.

**Docker CE, default configuration: nothing to do.** The daemon's
`--selinux-enabled` is off unless you turn it on — verified against the daemon
binary, whose help prints `(default true)` for options that are on by default
and prints nothing for this one. With labelling off, containers get no SELinux
type or MCS category of their own and bind mounts are not relabelled, so
`DEVENV_MOUNT_SUFFIX` is unnecessary. Reported from a Fedora install running
`Enforcing` with no `/etc/docker/daemon.json`: the sandbox built and ran, and
`/app` was readable and writable. Check your own with:

```bash
getenforce                                         # Enforcing: SELinux is on
docker info --format '{{json .SecurityOptions}}'   # a selinux entry: docker uses it
```

**Where the option is needed:** with `"selinux-enabled": true` in
`daemon.json`, and on Podman, where labelling is on by default — upstream
`containers.conf` ships `label = true`. There an unlabelled bind mount is
unreadable to the container, and the launcher takes a relabel option:

```
DEVENV_MOUNT_SUFFIX=:z
```

`:z` labels the mount as shared, `:Z` as private to a single container. The
value is appended to the project mount and folded into the allowlist mount,
where docker separates options with commas rather than colons (`:ro,z`). It has
to begin with a colon — without one the launcher stops instead of quietly
mounting your project at `/appz`. Empty is the default, and leaves both mount
strings byte-for-byte as they were.

**That path is still untested.** What has been checked is that the launcher
emits the intended mount strings, and that a container starts and can read and
write `/app` with the option set. Whether the relabelling then satisfies an
enforcing policy with labelling switched on, nobody has exercised. If it does
not work, treat it as a bug here rather than as something you configured
wrongly.

**Worth knowing if you came here for the security.** With labelling off —
Docker's default — SELinux is not adding a layer on top of this sandbox. The
boundary is the one this README describes: one bind mount, an unprivileged
user, an egress filter. It is not being reinforced by the host's mandatory
access control, whatever `getenforce` reports. Podman's default labelling would
add that layer, at the cost of needing the option above. That is a fact about
how Docker ships rather than about this tool, and it is an easy one to assume
the other way.

### Podman

Untested here. The launcher calls `docker` by name and nothing abstracts the
engine, so the practical route is the `podman-docker` shim or a `docker`
symlink. Every flag the launcher uses — `--rm -it --init --label --hostname -v
-e --cap-add --cpus --memory --memory-swap --pids-limit` — exists in podman's
CLI, so the command line itself should carry over.

Two things are likely to need attention, both consequences of rootless podman's
user namespace rather than of anything in here:

- **A session runs as uid 1000 inside the container.** Rootless podman maps
  your host user to root in the container and container uid 1000 to a subuid,
  so the files you own look root-owned from inside and the agent cannot write
  to `/app`. `--userns=keep-id:uid=1000,gid=1000` is the flag that lines them
  up, and the launcher does not pass it.
- **The egress filter programs iptables inside the container's network
  namespace.** Whether `--cap-add=NET_ADMIN` is enough for that in a rootless
  netns depends on the network backend; rootful podman is the safer bet if the
  filter refuses to apply.
- **SELinux labelling is on by default**, which is the opposite of Docker, so
  bind mounts need `DEVENV_MOUNT_SUFFIX=:z` — see above.

If you get it working, the launcher change is small — the engine name appears
in one place.

### Kernel modules for the egress filter

`ipset` needs `ip_set` and `xt_set` in the **host** kernel; a container does
not have one of its own. The stock WSL2 kernel carries them — verified on this
setup, where `ip_set`, `xt_set` and `ip_set_hash_net` are all loaded — as do
mainstream desktop distributions. To check, and to load them where they are
built as modules:

```bash
lsmod | grep ip_set
sudo modprobe ip_set xt_set
```

Without them `init-firewall.sh` fails and the entrypoint refuses to start the
session rather than run it unfiltered. `--open` starts without the filter;
rewriting `init-firewall.sh` to use plain iptables rules instead of an ipset is
the other way out.

### A session always runs as uid 1000 — known limitation, not fixed

The image's user is `node`, uid 1000, and that is what a session runs as. If
your host account is not uid 1000, files created in `/app` come out owned by
1000, and the files you own look foreign to the agent — usually readable,
rarely writable.

`entrypoint.sh` reads `DEVENV_UID` and `DEVENV_GID`, which looks like the fix.
It is not one yet, in two separate ways:

- The launcher never passes them, so they are only reachable by running
  `docker run` by hand.
- Even passed, they only work for a uid that already exists in the image.
  `/etc/passwd` holds `root` and `node`, and the entrypoint drops privileges
  with `setpriv --init-groups`, which refuses a uid it cannot resolve —
  `setpriv: uid 1001 not found`. `DEVENV_UID=1000` and `DEVENV_UID=0` work
  because those two exist. Anything else stops the container before it starts.

Doing this properly means deciding who owns `/home/node` as well: the agents
keep their configuration there, and a session that can write `/app` but not its
own config directory is worse than one that refuses to start. That is the next
piece of work here, and it is not being papered over in the meantime.

Until then, run the sandbox from an account with uid 1000 — the first user
account on most Linux installs, and the default on WSL2.

---

## Known limitations

- **Requires `ip_set` and `xt_set` kernel modules** in the host kernel. Present
  in stock WSL2 and most desktop distributions; see
  [Portability](#portability).
- **A session always runs as uid 1000**, and `DEVENV_UID` does not yet make it
  otherwise. If your account is not uid 1000, see [Portability](#portability).
- **`docker exec` into a running session lands as root.** Privileges are
  dropped by the entrypoint, which `docker exec` bypasses, and the image
  carries no `USER` directive because the entrypoint has to start as root to
  apply the egress filter. Use `docker exec -u node <session name> bash`, or
  files you create land in your project owned by root.
- **Podman is untested.** See [Portability](#portability).
- **An agent's own sandbox does not run without `--nested-sandbox`**, because
  docker's seccomp profile denies user namespaces. See
  [An agent's own sandbox](#an-agents-own-sandbox).
- **Agent versions are whatever was latest at the last `--update`**, so builds
  are not reproducible and Antigravity cannot be pinned at all. See
  [Updating agents](#updating-agents).
- **A CPU limit does not change what `nproc` reports**, so a project that
  parallelises from it will over-subscribe a limited session. See
  [Resource limits](#resource-limits).
- **SELinux relabelling is untested**, and is only needed where the engine
  labels containers at all — which Docker does not do by default, even with
  SELinux enforcing. See [Portability](#portability).
- **Browser-based login flows need a device-code path.** There is no browser in
  the container. All three agents support this; for Codex it must be enabled in
  your ChatGPT security settings first.
- **The allowlist is resolved once, at container start.** A host whose
  address changes during the session is refused from then on — seen in
  practice with `github.com`, mid-session. Restarting re-resolves it. For a
  service that publishes its address ranges, listing them as CIDR blocks in
  `allowlist.txt` avoids it altogether; GitHub's are at
  `https://api.github.com/meta`. Take its `web`, `api` and `git` entries:
  `api.github.com` also answers from cloud addresses that meta lists there as
  single addresses and small blocks. Only list ranges the service itself owns:
  a cloud provider's block holds other tenants too. See
  [Seeing what the filter rejected](#seeing-what-the-filter-rejected) to tell
  this apart from a host that was never allowed.
- **`--host-port` opens TCP only, and only to services listening on the
  bridge.** A host service bound to `127.0.0.1` stays unreachable. See
  [Reaching services on the host](#reaching-services-on-the-host).
- **The gh add-on's list of operations is a barrier, not a boundary.** A token
  handed to a session is readable by everything in it, which can call the
  GitHub API past the wrapper and keep a copy. Branch protection is the limit
  that holds, and only revoking the token, or its expiry, ends every copy. See
  [What holds and what does not](#what-holds-and-what-does-not).
- **Add-on images do not follow the base on their own.** After
  `devenv --update` without `--with`, a session with an add-on runs the old
  agents until the add-on is rebuilt; the launcher warns. See
  [Add-ons](#add-ons).
- **IPv6 egress is closed, not filtered.** The allowlist is resolved to IPv4
  addresses only, so outbound IPv6 is rejected wholesale rather than matched
  against the list. IPv6 loopback (`::1`) keeps working and inbound IPv6 is
  untouched, so a dev server in the container is still reachable. Reaching an
  external host over IPv6 requires a deliberate edit to `init-firewall.sh`.
  On a kernel without IPv6 the step is skipped; if IPv6 is present but
  `ip6tables` cannot be programmed, the container refuses to start when it has
  a route out and warns when it does not.

---

## License

MIT — see [LICENSE](LICENSE).
