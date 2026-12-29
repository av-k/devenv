# devenv

devenv runs AI coding agents in a throwaway Docker container with a network filter.

It is for developers who use **Claude Code**, **Codex CLI** or **Antigravity CLI** on their own
machine. The more an agent may do, the more useful and the more dangerous it is. An agent that you
start directly can read your SSH keys, your cloud logins and every other file you own.

With devenv, you start the agent in the directory of one project. It sees that directory and not the
rest of your files. It has no root rights. Apart from DNS, it reaches only the hosts and ports that
you allow. When you close it, the container is gone. Your project and the login of the agent stay.

## Contents

- [What it does](#what-it-does)
- [What it protects, and what it does not](#what-it-protects-and-what-it-does-not)
- [What you need](#what-you-need)
- [Quick start](#quick-start)
- [Daily use](#daily-use)
- [Words used here](#words-used-here)
- [Commands and options](#commands-and-options)
- [Settings](#settings)
- [Network](#network)
- [Several agents](#several-agents)
- [The owner panel](#the-owner-panel)
- [The start program](#the-start-program)
- [Git in a session](#git-in-a-session)
- [Add-ons](#add-ons)
- [Resource limits](#resource-limits)
- [When it fails](#when-it-fails)
- [Known limits](#known-limits)
- [Updating and removing](#updating-and-removing)
- [More documentation](#more-documentation)

## What it does

- **Runs three agents, or any command**, with the project directory as `/app` in the container.
- **Filters the network.** Only DNS, `--host-port` ports and `allowlist.txt` hosts are reachable.
- **Keeps your login.** Each agent has a Docker volume with its login and settings.
- **Keeps versions fixed.** The agents belong to root, so they cannot update themselves.
- **Shows the agents' questions in one place.** The [owner panel](#the-owner-panel) is a local web
  page where you answer all sessions of a project.
- **Takes add-ons** for the sessions that need them: a [browser or the GitHub CLI](#add-ons).
- **Runs your own check first**, if you allow it: a [start program](#the-start-program).
- **Limits CPU, memory and processes**, if you [set limits](#resource-limits).

The image has Node.js, Python and the MongoDB shell. You can add other tools in the `Dockerfile`.

## What it protects, and what it does not

It protects against the mistakes of an agent:

- The agent cannot read or change your files outside the project directory.
- The agent runs as the normal user `node`, without root rights. The image has no `sudo`.
- Connections to hosts that are not on the allowlist are rejected, except DNS and `--host-port`.
- The agent has no SSH keys and no GitHub login, unless you give it one.

> [!WARNING]
> devenv makes mistakes harder. It does not stop an attacker. Keep production passwords and keys
> out of the project directory, and read the changes before you merge them.

It does not protect against these:

- **Changes in the project.** The agent can change or delete everything in it, also `.git`. A Git
  hook or a script that it writes there runs with your rights when you use it on the host.
- **Data that leaves.** An agent can send data to every host that you allow, for example to GitHub.
  It can also send data through DNS: the resolvers pass on a question for any name.
- **Secrets in the project.** The agent can read a token or a key file in the project directory.
- **The login and settings of an agent.** A session can read and change them, and all your projects
  share them.
- **A hole in Docker or in the kernel.** The container shares the kernel of the host.

Do not start devenv in your home directory, in the clone that you run devenv from, or in a directory
that holds that clone or the [state folder](#settings). A session there can change your own files,
the launcher that runs on your machine at the next start, or the answers on the panel.

[SECURITY.md](SECURITY.md) has the full list. It also says how to report a security problem.

## What you need

- **Docker**, and an account that may use it.
- **bash 4.4 or newer.** macOS ships bash 3.2, so install a newer one there. The launcher was not
  tested on an old bash.
- **User id 1000** on Linux; `id -u` prints yours. A session always runs as user id 1000. With
  another id it can usually not write your files, see the
  [portability guide](guides/portability.md).
- **The kernel modules `ip_set` and `xt_set`** on the host, for the network filter. Most desktop
  distributions have them.
- **`flock` or `perl`**, to lock the project directory. Linux has `flock`, macOS has `perl`.
- **Python 3.9 or newer**, only for the owner panel.

| System | State |
| --- | --- |
| Linux with Docker | Developed and tested here |
| Windows with WSL2 | Built and run here too. Use Docker CE inside the distribution, not Docker Desktop |
| macOS | Not tested. The launcher has code for it |
| Podman | Not tested. The launcher calls `docker` by name |

## Quick start

**1. Get devenv and build the image.** The build downloads the agents, so it takes some time.

```bash
git clone https://github.com/av-k/devenv.git
cd devenv
./devenv --build
```

At the end it prints `devenv: done` and the versions in the image.

**2. Put the launcher on your `PATH`.** Run this in the clone. Make a link, not a copy: the
launcher finds its other files through the link.

```bash
mkdir -p ~/.local/bin
ln -s "$PWD/devenv" ~/.local/bin/devenv
```

If your shell does not find `devenv` after that, add `~/.local/bin` to your `PATH`.

**3. Start an agent in your project.** The examples use `~/projects/shop`. Use your own project.

```bash
cd ~/projects/shop && devenv claude
```

You see lines like these, and then the agent:

```text
devenv: mounting only the claude credential volume.
devenv: session devenv-shop-1a2b3c4d-claude-1
devenv: owner panel: /home/me/.local/state/devenv-panel/shop-1a2b3c4d/sessions/...
devenv: egress filter active (33 entries allowed)
devenv: IPv6 egress closed (loopback only)
```

"Egress" means outgoing traffic. The egress filter is the network filter.

**4. Log in.** Each agent asks for a login at its first start. The container has no browser, so
open the address that the agent prints in the browser of your machine. If the agent offers a login
with a device code, choose that. For Codex, first allow device codes in the security settings of
your ChatGPT account, then run:

```bash
devenv codex login --device-auth
```

The login stays in a Docker volume. The next session does not ask again.

**5. Work.** Use the agent as usual. When you leave it, the session ends and the container is
removed. To answer questions in a browser, open the [owner panel](#the-owner-panel).

## Daily use

Run devenv in the project directory:

```bash
devenv claude       # Claude Code
devenv codex        # Codex CLI
devenv agy          # Antigravity CLI
devenv              # a shell with the logins of all three agents
devenv bash         # a shell without any login
devenv npm test     # one command, without any login
```

**Options of devenv go before the command.** Everything after the first word that is not an option
belongs to the command:

```bash
devenv --host-port 3005 claude      # right: devenv opens port 3005
devenv claude --host-port 3005      # wrong: Claude Code gets the option
```

**See what runs**, from any directory of the host:

```bash
devenv sessions
```

```text
DIRECTORY               BRANCH   AGENT   ROLE             UPTIME      CONTAINER
/home/me/review/shop    review   codex   review checkout  8 minutes   devenv-shop-1a2b3c4d-codex-1
/home/me/projects/shop  feature  claude  -                26 minutes  devenv-shop-9e8f7a6b-claude-1
```

The role is a free text that you give at the start: `devenv --role "review checkout" codex`.

**Open a second shell in a running session**, or stop the session. Use the name from the list:

```bash
docker exec -it -u node devenv-shop-9e8f7a6b-claude-1 bash
docker stop devenv-shop-9e8f7a6b-claude-1
```

Keep `-u node`. Without it you are root in the container, and the files that you make in the
project belong to root.

A command also works in a pipe, for example `printf 'hello\n' | devenv cat > output.txt`.

## Words used here

| Word | Meaning |
| --- | --- |
| project directory | The directory where you start `devenv`. It is `/app` in the container |
| session | One container, from the start of `devenv` to the end of its command |
| launcher | The program `devenv` on your machine |
| allowlist | The file with the hosts that a session may reach |
| network filter | The firewall rules in the container that apply the allowlist |
| owner | You: the person who starts the sessions and answers them |
| card | One question or note of a session on the owner panel |
| add-on | Extra programs in a layer on top of the image, chosen with `--with` |
| workspace tool | A tool of your project that the panel describes. It is not an add-on |
| start program | A program of your project that runs at the start of a session, if you allow it |
| state folder | The folder on the host with the cards, the answers and the settings of the panel |

## Commands and options

| Command | What it does |
| --- | --- |
| `devenv` | Opens a shell with the logins of all three agents |
| `devenv claude`, `devenv codex`, `devenv agy` | Starts this agent with its own login only |
| `devenv COMMAND ...` | Runs any other command, without a login |
| `devenv -- COMMAND ...` | Takes `COMMAND` as it is, also when devenv has a command of that name |
| `devenv sessions` | Lists the running sessions |
| `devenv panel [--port N] [--lang CODE]` | Serves the owner panel. Port 8377 by default; `en` or `ru` |
| `devenv session-start [status\|on\|off]` | Shows, gives or takes back your permission for the start program |

These options are for one start. None of them can be set in a file, so nothing stays open by
accident:

| Option | What it does |
| --- | --- |
| `--with NAME` | Uses the add-on `NAME`. Can be repeated. With `--build` or `--update` it builds the add-on |
| `--host-port PORT` | Lets the session reach this TCP port of the host. Can be repeated |
| `--open` | Starts without the network filter |
| `--shared` | Starts although a session already runs in this directory |
| `--role TEXT` | Gives the session a description for `devenv sessions` and the panel |
| `--no-session-start` | Does not run the start program, also when you allowed it |
| `--nested-sandbox` | Turns off Docker's seccomp filter for the session, so that the sandbox of Codex works, see below |
| `--build` | Builds the image, then exits |
| `--update` | Builds the image with the latest agents, then exits |
| `--versions` | Prints the versions in the image, then exits |
| `-h`, `--help` | Prints a short help |

`--with`, `--host-port` and `--role` also take the form `--with=NAME`. `--build`, `--update` and
`--versions` cannot be combined.

### Let Codex use its own sandbox

Codex can put each of its shell commands into a sandbox of its own. Docker blocks what this sandbox
needs, so Codex asks you to approve the commands and then runs them without its sandbox. With
`devenv --nested-sandbox codex` the sandbox works.

This has a price: it turns off Docker's seccomp filter for this session, so the session can use more
functions of the kernel. The network filter stays on. The sandbox of Codex limits writes and
network, not reads. Claude Code and Antigravity CLI do not sandbox their commands, so they gain
nothing from the option. The seccomp filter is still off for them.

## Settings

Put settings in `.env.local` in the clone, next to the launcher. If you have none yet, run
`cp .env.example .env.local` in the clone and change the copy. The file explains each setting.

You can also set a variable in your shell. But the launcher runs `.env.local` as shell code, so a
value there replaces the value of your shell. A change counts from the next start.

| Variable | Default | What it sets |
| --- | --- | --- |
| `DEVENV_IMAGE` | `devenv:local` | The name of the image that devenv builds and runs |
| `DEVENV_ALLOWLIST_FILE` | `allowlist.txt` in the clone | Another allowlist. Give the full path |
| `DEVENV_AGENT` | empty: each agent uses its own name | The name in commits, see [Git in a session](#git-in-a-session) |
| `DEVENV_CPUS` | no limit | CPU time as a number of CPUs, for example `4`, see [Resource limits](#resource-limits) |
| `DEVENV_MEMORY` | no limit | Memory, for example `8g` |
| `DEVENV_MEMORY_SWAP` | the value of `DEVENV_MEMORY` | Memory and swap together. It needs `DEVENV_MEMORY` |
| `DEVENV_PIDS` | no limit | Number of processes and threads |
| `DEVENV_MOUNT_SUFFIX` | empty | An SELinux option such as `:z`, see the [portability guide](guides/portability.md) |
| `DEVENV_PANEL` | on | `off` starts sessions without the panel |
| `DEVENV_PANEL_STATE` | `~/.local/state/devenv-panel` | The state folder. The default follows `XDG_STATE_HOME` if it is set |
| `DEVENV_PANEL_LANG` | `en` | The language of the panel: `en` or `ru`. A choice on the page wins |
| `DEVENV_PANEL_HOST_RUN` | empty | The command that a card shows for a script on the host |

- **The state folder** must belong to you and be closed to others (mode 700). Its path must not
  hold `..` or `:`. The state folder and the project directory must not lie in one another. If one
  of these is wrong, sessions start without the panel, and `devenv panel` does not start.
- **`DEVENV_PANEL_HOST_RUN`** must contain `{script}` and may contain `{workspace}`, the project
  directory. The panel escapes both values for the shell, so write no quotes around them:
  `DEVENV_PANEL_HOST_RUN='cd {workspace} && bash {script}'`.
- **Other variables do not reach a session.** The launcher passes a fixed set. Two more names count
  only when they are set inside a session: `DEVENV_ASKED_BY`
  ([owner panel guide](guides/owner-panel.md)) and `DEVENV_PROJECT_GITHOOKS`
  ([Git hooks guide](guides/git-hooks.md)).

These files and places belong to devenv:

| Where | What |
| --- | --- |
| `.env.local` in the clone | Your settings. Git ignores it |
| `allowlist.txt` in the clone | The hosts that a session may reach |
| `addons/<name>/` in the clone | An add-on: a `Dockerfile`, and `run.conf` for what it needs from Docker |
| `.agents/session-start` in the project | The start program |
| `.agents/guard/git/` in the project | Checks that run with the Git hooks |
| `.agents/addons/*.conf` in the project | Descriptions of workspace tools for the panel |
| `docs/<folder>/CONTEXT.md` in the project | Tasks that the panel shows on its Conveyor tab |
| the state folder | Cards, answers, switches, and your permissions for the start program and for GitHub |
| Docker volumes `devenv-claude`, `devenv-codex`, `devenv-gemini` | The login, settings and history of each agent, for all projects |

## Network

The network filter looks up the hosts of `allowlist.txt` when a session starts. It lets the session
reach these addresses and rejects other connections. The default list has the hosts of the three
agents, GitHub, and the package registries of npm, Yarn, Python, Go, Rust, Debian and Ubuntu.

**Allow a host.** Write it on a line of its own in `allowlist.txt`, then start a new session. You
do not need a build. This adds `reports.example.com`; run it in the clone:

```bash
echo 'reports.example.com' >> allowlist.txt
```

- A line is a host name, an IPv4 address or a block like `203.0.113.0/24`. `#` starts a comment.
- [On the owner panel](guides/owner-panel.md#edit-the-allowlist) you can edit your own list and give
  it to open sessions.
- There are no wildcards: `example.com` does not include `www.example.com`.
- The filter checks addresses, not names or ports. A site that shares an address with an allowed
  host can be reached too, on every port.
- If the address of a host changes during a session, the filter rejects the new one. Start the
  session again. The [network guide](guides/network.md) shows how to allow address blocks.

**Reach a service on your machine**, for example a development server or a database. Open its port
for one session:

```bash
devenv --host-port 3000 --host-port 27017 claude
```

In the session, the host has the name `host.docker.internal`, for example
`http://host.docker.internal:3000`. Apart from DNS, only these TCP ports are open. Do not put the
address of the host in `allowlist.txt`: that would open every service on it.

A service that listens only on `127.0.0.1` cannot be reached. Start your own server with `0.0.0.0`;
then your local network can reach it too. The [network guide](guides/network.md) shows a narrower
way for a service in Docker.

**Look for a problem.** The [network guide](guides/network.md) shows how to see what the filter
rejected. `devenv --open claude` starts without the filter, but still needs the file.

## Several agents

**One project directory, one agent.** Two agents that edit the same files lose each other's work.
So devenv refuses a second session in the same directory.

**Give each agent its own clone.** This works without a GitHub login in the container:

```bash
git clone ~/projects/shop ~/projects/shop-claude &&
    cd ~/projects/shop-claude && devenv claude
```

When the agent has made commits on a branch, get the branch into your own checkout. Here the branch
is `agent/claude/prices`:

```bash
cd ~/projects/shop
git fetch ../shop-claude agent/claude/prices:agent/claude/prices
```

The `origin` of such a clone is a path outside the project directory, so the agent cannot push
there. A `git worktree` usually does not work in a session: its data is in the main repository, also
outside the project directory.

**Two sessions in one directory** are possible, for example when one agent writes and the other one
only reads. Add `--shared` to the session that joins, for example `devenv --shared codex`. This
does not make it safe: both agents have the same files, the same branch and the same Git index.
Tell each agent which files are its own, and let only one of them commit.

`AGENTS.md.example` in the clone is a template with working rules for agents. Copy it into your
project as `AGENTS.md` and change it. Claude Code reads `CLAUDE.md`; one line `@AGENTS.md` in that
file is enough.

## The owner panel

With several sessions, each question waits in its own terminal. The owner panel is one local web
page with the questions of all sessions of one project directory.

![The Questions tab of the owner panel, with a card and its options](media/panel-questions-en.png)

```bash
cd ~/projects/shop && devenv panel
```

It prints an address such as `http://127.0.0.1:8377/#t=...`. Open it in your browser. Leave it
running, and start your sessions in other terminals. Ctrl-C stops it. Each start makes a new
address. Each project directory has its own panel; a second one needs another port: `--port 8378`.

| Tab | What it shows |
| --- | --- |
| Questions | The cards of the sessions. A card that blocks a session comes first |
| Activity | For each session its open cards, which of them you answered, and its last closed cards |
| Conveyor | A board of your tasks, read from files in `docs/` |
| Add-ons | The switches for questions and for GitHub, the tools of your project, and notices about refused files |
| Help | How the page works, and its keys |

The table of the Add-ons tab does not list the add-ons of `--with`. It lists workspace tools, from the
description files in `.agents/addons/`. A switch there is a wish that the tool reads, and a report
is only what a session says. The [workspace tools guide](guides/workspace-tools.md) shows how to
describe a tool.

**How to answer.** Choose an option or type your own text. Then press the send button. You cannot
change an answer after that. Some cards only tell you something, ask you to run a script on the
host, or send you to the terminal. Read a script before you run it: a session can write it, and it
runs with your rights.

**An answer is not a permission.** It is a choice inside the task that the agent already has. It is
told to ask in the terminal for a commit, a push, a merge or an install, but nothing enforces it.
Only [GitHub without questions](guides/owner-panel.md#github-without-questions) is a permission.

**Tell your agents to use it.** Agents do not know the panel by themselves. Add a rule to the
`AGENTS.md` of your project, for example:

```markdown
When you need a decision from me, put a card on the owner panel with `owner-ask submit`.
Then run `owner-ask wait ID` as a background task. `owner-ask --help` lists the commands.
If `owner-ask` says that there is no panel, ask in the terminal.
```

The smallest card that an agent can send looks like this:

```bash
owner-ask submit <<'EOF'
{"kind": "text", "title": "Name of the report", "question": "What name should the new report have?",
 "blocking": true, "wake": "waiter"}
EOF
```

The switch **Questions on the panel** on the Add-ons tab turns new cards off (tools know it as
`inbox`). Agents then ask in the terminal. When the page is closed, nothing tells you about a card.
When it is open, its title shows the number of waiting cards. You can turn on desktop notifications
in the help.

The [owner panel guide](guides/owner-panel.md) has all kinds of cards, their limits, the exit codes
of `owner-ask`, the format of the Conveyor files and the state folder.

## The start program

A project can have one program that runs at the start of every session, for example a check that the
tools work. It is the executable file `.agents/session-start` in the project directory. It is off
until you allow it, on the host, for each project directory:

```bash
cd ~/projects/shop && devenv session-start on    # allow it
devenv session-start                             # show whether it is allowed
devenv session-start off                         # take the permission back
```

`devenv session-start` is the command for your permission, `.agents/session-start` is the program
of your project, and a helper in the image runs it.

> [!WARNING]
> Every session of the project directory can change this program. So one session can leave code that
> runs in all later sessions, also in one with more access, such as a GitHub login. If you do not
> want that, leave it off.

- The program runs before the agent, and before the agent asks for any permission. It has the user,
  the network and the login of the session.
- It needs a `#!` line. If the file is not executable, or if it or `.agents` is a link, nothing
  runs and nothing is said.
- After 5 seconds it is killed. If it fails, the session starts anyway.
- Nothing that it prints is shown. It can report on the Add-ons tab with `panel-addon`, see the
  [workspace tools guide](guides/workspace-tools.md).
- The permission is for the directory, not for the content of the file. `off` counts for new
  sessions; it does not stop what already runs.

## Git in a session

**Who commits.** Each agent has its own name in commits, so the history shows who did what:

| Started | Commits as |
| --- | --- |
| `claude` | `agent-claude <agent-claude@devenv.local>` |
| `codex` | `agent-codex <agent-codex@devenv.local>` |
| `agy` | `agent-agy <agent-agy@devenv.local>` |
| a plain shell | `devenv <devenv@devenv.local>` |

Set `DEVENV_AGENT` to tell two sessions of one agent apart. A session that you start with
`DEVENV_AGENT=claude-review devenv claude` commits as `agent-claude-review`.

An agent that you start from a shell in the container also gets its name, but not from a login shell
(`bash -l`). There it normally commits with the name of a plain shell.

**Who pushes.** The launcher gives a session no SSH agent and no GitHub token, so it normally cannot
push. You push from the host, after you have read the changes. The exception is a session with the
[gh add-on](#add-ons) and a token that you handed to it.

**Checks for every commit.** A project can have checks that run for every agent. Put an executable
file with the name of a Git hook in `.agents/guard/git/`, for example
`.agents/guard/git/commit-msg`. In a session, the hook of the repository runs first. If it succeeds,
your check runs. A check can stop a commit only under a hook name that Git lets stop it, such as
`pre-commit` or `commit-msg`.

- This is a guard against mistakes. An agent can get round it, for example with
  `git -c core.hooksPath=...`.
- A few rare hooks of a repository do not run in a session. The
  [Git hooks guide](guides/git-hooks.md) has the list, and the differences from plain Git.
- Git on the host does not change.

## Add-ons

An add-on puts more programs on top of the image, for the sessions that you start with it. Build it
once, then name it at each start:

```bash
devenv --build --with playwright
devenv --with playwright claude
```

`devenv --with gh --with playwright claude` uses two add-ons. Build the same set first. You can also
[write your own add-on](guides/writing-add-ons.md).

**`playwright`: a browser for the agent.** The agent can open pages, click, fill in forms and take
screenshots, through an MCP server. The browser reaches what the session reaches. For Claude Code,
put this in `.mcp.json` in your project. More is in the
[playwright guide](guides/playwright-add-on.md).

```json
{"mcpServers": {"playwright": {"command": "playwright-mcp", "args": []}}}
```

**`gh`: the GitHub CLI with a short list of allowed operations.** The agent can read pull requests
and CI runs, fetch branches, push its branch, open a pull request and comment on it.

- A session starts without a login. You hand a token to one running session, from the host.
- Everything in that session can read the token and use it past the list. The limits that hold are
  the rights of the token and the branch protection on GitHub.
- Without a merge file from you, `gh` refuses every merge. With a merge file, the session merges
  into the branches that the file lists, and no human reads the change first.
- The push program refuses the main branches of a repository. The guide has the list.

Read the [gh guide](guides/gh-add-on.md) before you hand over a token.

### What the image has already

The base is `node:26`, with Node.js and npm. On top of it are the three agents, `mongosh`, Python 3
with `pip`, `git`, `curl`, `jq`, `zstd`, `less`, tools for processes and the network (`ps`, `ip`,
`dig`), and `owner-ask` and `panel-addon` for the owner panel.

`pip install` works in a session, but the packages are gone when it ends. For packages that should
stay, make a virtual environment in the project: `python3 -m venv .venv`.

## Resource limits

By default a session can use all of the CPU and memory. Set limits in `.env.local` when several
sessions run, or when your machine must stay fast. For example:

```bash
DEVENV_CPUS=4
DEVENV_MEMORY=8g
DEVENV_PIDS=1024
```

- `DEVENV_CPUS` limits CPU time. `nproc` still shows all cores, so `make -j$(nproc)` starts too
  many jobs.
- When a session needs more than `DEVENV_MEMORY`, a process in it is killed (exit code 137). To
  allow swap, set `DEVENV_MEMORY_SWAP` to the total of memory and swap, or to `-1` for no limit.
- `DEVENV_PIDS` stops a program that starts more and more processes.

The [resource limits guide](guides/resource-limits.md) shows how to check that a limit works.

## When it fails

Look for the first line that starts with `devenv:`. It usually names the cause.

**The session does not start:**

| Message, or its start | Likely cause | What to do |
| --- | --- | --- |
| `devenv: cannot reach the docker daemon. It reports:` | Docker does not run, or your account may not use it | Start Docker. On Linux, check that you are in the group `docker` |
| `devenv: image devenv:local not found.` | The image was not built, or not with this add-on | Run the `devenv --build` command from the message |
| `devenv: a session is already running for`, or `... is starting or running for` | Another session uses this directory | Use a clone, or `--shared`. See [Several agents](#several-agents) |
| `devenv: no allowlist at` | The file is not there, or `DEVENV_ALLOWLIST_FILE` is wrong | Correct the path |
| `devenv: allowlist resolved to nothing; refusing to apply an empty filter.` | The list is empty, DNS does not work, or no entry gives a valid IPv4 address | Check the list and the network of the host |
| `devenv: egress filter failed to apply; refusing to start.` | The lines above it name the cause. Often a kernel module is missing | Run `sudo modprobe -a ip_set xt_set` on the host. `--open` starts without the filter |
| `unbound variable` | Probably a bash older than 4.4 | Check `bash --version` and install a newer bash |

**Something fails in the session:**

| Message, or its start | Likely cause | What to do |
| --- | --- | --- |
| `devenv: could not resolve:` and a host | The name is wrong, DNS failed, or the host has no IPv4 address. It is left out | Check the name, then start again |
| `devenv: could not add address or range:` and entries | The filter cannot take the entry, mostly an IPv4 address or a CIDR block that is not valid. It is left out | Correct the entry, then start again |
| "Connection refused" for a host | It is not on the allowlist, its address changed, or nothing listens there | Add it, or start the session again. See [Network](#network) |
| No connection to a service on the host | Its port is not open, it listens on `127.0.0.1`, or a firewall of the host blocks it | See [Network](#network) |
| The session cannot write files in the project | Your user id is not 1000 | See the [portability guide](guides/portability.md) |
| `sh: 0: Cannot fork` | The limit `DEVENV_PIDS` is reached | Set a higher limit |
| `Killed`, or exit code 137 | The memory limit | Set a higher `DEVENV_MEMORY`, or allow swap |
| `bwrap: No permissions to create a new namespace` | Docker blocks the sandbox of Codex | See [Let Codex use its own sandbox](#let-codex-use-its-own-sandbox) |
| `fatal: not a git repository`, in a worktree | The data of a worktree is outside the project directory | Use a clone |
| `devenv: the start program of this workspace failed or took too long.` | It could not start, ended with an error, or needed more than 5 seconds | Look at the Add-ons tab, or run the program by hand in a session |

**The owner panel:**

| Message, or its start | Likely cause | What to do |
| --- | --- | --- |
| `devenv: owner panel off for this start:` | The rest of the line names the cause, often the state folder | Correct it and start again. The session works, but without cards |
| `devenv panel: cannot listen on port 8377:` | Another program uses the port, often another panel | Use `devenv panel --port 8378` |
| `Open the address that "devenv panel" printed in the terminal.` | The browser does not have the key of this panel | Open the full address from the terminal |
| `owner-ask: this session has no owner panel; ask in the terminal.` | The session started with the panel off | Look at the first lines of the session |

**Exit codes.** When devenv itself refuses, it ends with 1, and the message says why. It ends with 2
when the host has no tool to lock the directory, or when the panel server refuses to start, for
example on a taken port. A session ends with the code of `docker run`, which is normally the code of
your command. Commands without a session, such as `--build`, end with the code of the step that
failed.

## Known limits

- **DNS can carry data.** The rule for DNS opens port 53 only to the resolvers of the container,
  but a question for any name passes them, past the allowlist. See [SECURITY.md](SECURITY.md).
- **The allowlist is read once**, at the start, unless you press **Apply to open sessions**.
- **Outgoing IPv6 is closed**, and `--host-port` opens TCP only. When `ip6tables` cannot clear the
  IPv6 rules and there is no way out over IPv6, a session starts with a warning.
- **A session always has user id 1000.** `DEVENV_UID` does not help. See the
  [portability guide](guides/portability.md).
- **Two installs can have different agent versions**, because a build takes the latest ones. You
  can [fix a version](#updating-and-removing), but not for Antigravity CLI: its installer takes
  none.
- **Old session folders of the panel are never removed.** The panel reads the newest 1000.
- **SELinux options are not tested**, and neither are the systems marked so in
  [What you need](#what-you-need).

## Updating and removing

**Update the agents.** Name your add-ons too: an add-on image keeps the old agents until it is
built again.

```bash
devenv --update                        # without add-ons
devenv --update --with playwright      # if you use this add-on
```

**Update devenv itself.** Run this in the clone. The image has copies of files from the clone, so
build it again after each `git pull`:

```bash
git pull
./devenv --build                       # add your --with options
```

Running sessions keep the old image. Start them again, and start `devenv panel` again too.

`--build` keeps the agent versions as long as Docker has them in its build cache. Without the
cache, it installs the latest ones. `devenv --versions` shows what you have.

**Fix the version of an agent.** Build the image with Docker, in the clone:

```bash
docker build --build-arg CLAUDE_CODE_VERSION=2.1.263 \
             --build-arg CODEX_VERSION=0.153.4 -t devenv:local .
```

The next `devenv --build` or `devenv --update` does not know these versions and replaces them.

**Remove devenv.** End all sessions first. This deletes more than the program:

- The volumes hold the whole configuration of each agent for **all** your projects: login, settings,
  history and memory.
- The state folder holds the cards, answers, switches and permissions of all projects. Its place is
  `DEVENV_PANEL_STATE`, else `devenv-panel` in `XDG_STATE_HOME`, else the default below.
- The clone holds your `.env.local`, your allowlist and your own add-ons.

Look at the images first with `docker image ls devenv`, or with your own `DEVENV_IMAGE`. If you need
none of this any more:

```bash
docker image ls --format '{{.Repository}}:{{.Tag}}' devenv | xargs docker image rm
docker volume rm devenv-claude devenv-codex devenv-gemini
rm -rf ~/.local/state/devenv-panel
rm ~/.local/bin/devenv
```

Then delete the clone.

## More documentation

| Document | Read it to |
| --- | --- |
| [Owner panel](guides/owner-panel.md) | Know every kind of card, the Conveyor and the state folder |
| [Workspace tools](guides/workspace-tools.md) | Show a tool of your project on the Add-ons tab |
| [gh add-on](guides/gh-add-on.md) | Let an agent work with GitHub |
| [playwright add-on](guides/playwright-add-on.md) | Give an agent a browser |
| [Writing add-ons](guides/writing-add-ons.md) | Make your own add-on |
| [Network](guides/network.md) | See what the filter rejected, and reach services on the host |
| [Git hooks](guides/git-hooks.md) | Add checks for commits, and know what does not run |
| [Resource limits](guides/resource-limits.md) | Choose and check limits |
| [Portability](guides/portability.md) | Run devenv on another system or with another user id |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Change devenv and run its tests |
| [SECURITY.md](SECURITY.md) | Know the security limits, and report a problem |

## License

MIT, see [LICENSE](LICENSE).
