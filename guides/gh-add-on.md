# The gh add-on

After this guide you can give one session a GitHub login, and know what it can do with it.

The add-on puts the GitHub CLI `gh` into the image. An agent can read pull requests and CI runs,
fetch the branches of a repository, push the branch of its task, open a pull request, comment on it
and attach screenshots to it.

The image carries the program and no credentials. A session starts logged out. It acts on GitHub
as you only after you hand that one session a token. Even then, the wrapper allows only the
operations in [What a session may do with gh](#what-a-session-may-do-with-gh). Closing, reviewing
and changing a repository are not on the list.

About pull requests: without a merge file, the wrapper refuses every merge. With a merge file, a
session merges into the base branches that the file lists, and no human reads first. See
[Letting a session merge](#letting-a-session-merge).

> [!WARNING]
> A token that you hand to a session is readable by everything in that session. The wrapper is a
> barrier, not a boundary. See
> [What limits a session with a token](#what-limits-a-session-with-a-token).

## Build and start

```bash
devenv --build --with gh
devenv --with gh claude
```

The image gets the latest `gh` from the apt repository of GitHub at build time, version 2.99.0 or
later. `devenv --versions --with gh` prints it. `devenv --update --with gh` takes a newer release.
`devenv --build --with gh` keeps the cached one.

`/opt/devenv/bin/gh` is a wrapper. It checks each call and then runs `/usr/bin/gh`. Its folder comes
first in the `PATH` of the image, so an agent or a script that calls `gh` normally reaches the
wrapper. A program in the session can put another folder before it, also one that the session can
write. A file with the name `gh`, `devenv-fetch` or `devenv-push` there runs instead. The package's
own `/usr/bin/gh` stays in the image: you hand a session the token with it, and `devenv-fetch` and
`devenv-push` take the credentials from it. The add-on changes nothing in `docker run`.

**Add one host to the allowlist first.** `--attach` uploads to `uploads.github.com`, which the
default `allowlist.txt` does not list. `github.com` and `api.github.com` are listed already. Add
the line to the allowlist that the launcher uses before the session starts, because the list is
read at start. A list of your own can also be
[given to an open session](owner-panel.md#give-the-list-to-open-sessions). Otherwise an attachment
fails with "connection refused". See
[Seeing what the filter rejected](network.md#seeing-what-the-filter-rejected).

## What a session may do with gh

The wrapper runs these operations and refuses every other one before gh starts. `N` is a pull
request or run number, `OWNER/REPO` a repository.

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
| `gh pr create` | `--repo`, `--head`, `--base`, `--title`, `--body`, `--body-file`, `--attach` |
| `gh pr edit N` | `--repo`, `--title`, `--body`, `--body-file`, `--attach` |
| `gh pr comment N` | `--repo`, `--body`, `--body-file`, `--attach` |
| `gh pr merge N` | `--repo`, `--merge`, `--match-head-commit` |

Rules for the last four:

- `gh pr create` needs `--repo`, `--head`, `--base`, `--title` and exactly one of `--body` and
  `--body-file`.
- `gh pr edit` needs `--repo` and at least one of `--title`, `--body`, `--body-file` and `--attach`.
- `gh pr comment` needs `--repo` and at least one of `--body`, `--body-file` and `--attach`.
- Never pass `--body` and `--body-file` together.
- `gh pr merge` needs all three flags, a full commit id, and a repository and base branch that the
  merge file lists. See [Letting a session merge](#letting-a-session-merge).

`gh --version`, `gh --help` and `gh <operation> --help` run as well. Everything else is refused:
`pr merge` without your merge file, `pr close`, `pr reopen`, `pr review`, `pr ready`, `release`,
the `repo` commands that change a repository, `gh api`, `gh auth` other than `status`, aliases,
extensions, and every flag that the table does not list. `--draft` is one of them: a pull request
that a session opens is a normal one, so a review that runs on new pull requests runs on it.

- **Flags.** Write them as in the table, or as the short form of gh: `-R`, `-q`, `-H`, `-B`, `-t`,
  `-b`, `-F`, `-L`, `-s`, `-A`, `-c`, `-j`, `-w`, `-h`, and `-m` for `--merge`. Each is a word of
  its own. `-Rowner/repo` and grouped short flags are refused. So is a flag given twice, except
  `--attach`.
- **Values.** No value may be empty. `--repo` is `OWNER/REPO`, numbers are digits (at most 9 for
  `gh pr merge`), `--hostname` is `github.com`.
- **Files.** The file of `--body-file` and of each `--attach` must exist and, with links followed,
  lie inside `/app` and outside `/app/.secrets`, a folder of the project that the wrapper never
  takes a file from. `-` (standard input), pipes and devices are refused.
- **Attachments.** `--attach` takes a path, or `path#alt text` with one `#`. A relative path counts
  from the current folder. Inside a body file, an image reference relative to the folder of that
  file still finds its upload. You cannot delete an upload from GitHub afterwards.
- **No pager and no prompts.** The wrapper sets `GH_PAGER=cat` and `GH_PROMPT_DISABLED=1`. It sets
  `GH_HOST=github.com` for every call, so `OWNER/REPO` always means github.com. `gh pr edit` and
  `gh pr comment` need the change on the command line, so gh opens no picker or editor.
- **No push.** `gh pr create` needs `--head`, so gh does not push the branch. Push it first with
  `devenv-push`.
- **What you checked is what runs.** The wrapper passes the arguments to gh in one form, so gh
  cannot read them differently.

## Letting a session merge

By default the wrapper refuses every merge. To let one session merge pull requests into chosen base
branches, write a merge file into its container from the host. It has one `OWNER/REPO BASE` per
line. The command replaces an earlier merge file, so write all lines that you want to keep.

Set `id` to the full container ID of your session, see
[Handing a session a token](#handing-a-session-a-token). The ID, the repository and the branch below
are examples.

```bash
id=0f3a9c1e5b7d2468ace13579bdf02468ace13579bdf02468ace13579bdf02468
printf '%s\n' 'my-org/shop develop' \
    | docker exec -i -u root "$id" sh -c 'cat > /etc/devenv/gh-merge'
```

To end it, run `docker exec -u root "$id" rm -f /etc/devenv/gh-merge`. It also ends with the
container. The file is root-owned in the root-owned `/etc/devenv`, so the session cannot write it.

With the file, the wrapper runs this form and nothing else:

```text
gh pr merge N --repo OWNER/REPO --merge --match-head-commit COMMIT
```

- **The repository must be listed.** The name is compared without case. Otherwise the wrapper
  refuses the call before gh starts.
- **The base is checked just before the merge.** The wrapper asks GitHub for the pull request. It
  refuses a pull request that is not open, that is a draft, that gh cannot read, or whose base
  branch the file does not list for that repository. If someone changes the base on GitHub between
  the check and the merge, the wrapper does not see it. The wrapper itself refuses
  `gh pr edit --base`; another program with the token can change the base.
- **Only the checked head is merged.** `--merge` and a full `--match-head-commit` are needed, so
  GitHub refuses the merge when the branch moved after the agent checked it. `--squash`,
  `--rebase`, `--admin`, `--auto`, `--delete-branch`, `--subject` and `--body` are refused.
- **Merge queues.** On a base that needs a merge queue, gh queues the pull request and the queue
  chooses the method. List only bases without a merge queue.
- **Autonomous mode.** Its hook approves a merge call for a listed repository without asking
  GitHub. The base check of the wrapper runs when the call runs.
- **Branch protection still decides.** A rule that needs an approving review stops the merge.
- **Every agent in the container** can merge while the file is there. Which agent merges is a rule
  of your project.

## Pushing a branch: `devenv-push`

`devenv-push` takes two arguments: the folder of the repository and the branch. For example, for
the branch `agent/claude/reports` of the project directory:

```bash
devenv-push /app agent/claude/reports
```

It is the only push that the add-on offers a session. It sends the commit that the local branch
points to. It sends it to the branch of the same name on GitHub, with the token that you handed to
the session. The caller chooses the repository and the branch: the program does not check that
they belong to the task of the session. It refuses:

- `main`, `master`, `develop`, `staging`, `production`, `release`, any branch that starts with
  `release/` or `release-`, and the default branch of the repository as GitHub reports it;
- a folder that is not the top folder of a repository, and a repository whose `origin` is not one
  github.com repository;
- a clone that Git marks as partial (`git clone --filter`): the push needs every object in the
  repository itself. A shallow clone works.

A refusal prints `devenv-push:` with the reason and ends with 1. Otherwise the exit code is the
one of the push.

It never forces: GitHub takes the push only if the new commit contains all commits that the branch
already has there. It sends no tags. It pushes the commit that it read at the start, also if `HEAD`
in the shared worktree moves in the meantime. It does not update `refs/remotes/origin/<branch>`;
[`devenv-fetch`](#fetching-branches-devenv-fetch) does that.

**The repository takes no part in the push itself.** Before the push, the program reads these from
the repository: its top folder, the commit of the branch, the URL of `origin`, whether it is a
partial clone, where its objects are, and where a shallow history ends. These reads use the
repository's own Git settings, which a session can change. The push then runs from an empty bare
repository in a temporary folder that borrows those objects. That repository has no hooks, no
remotes and no refs, and only the settings of a new repository. So after the URL of `origin` is
read, nothing in the config of your repository changes where the push goes or what runs in it: no
`insteadOf` rewrite, no `pushurl`, no remote named like the URL, no proxy, TLS or header setting,
no `core.hooksPath`, no `core.askPass`. When an object is missing, Git does not download it, so the
reads start no program that the config names for that. The `pre-push` hook of the repository does not run. Git
reads no system or global config and nothing from the environment of the caller. It gets the
credentials of `/usr/bin/gh` for `https://github.com`, with `HOME` set to the home of the user.

It does not check pre-commit, tests, the review, or what the commits contain. Those are rules of
your project for the agent. You watch the rest.

`git push` itself stays as it was. Claude Code asks before it, and the session has no credentials
for it unless something sets them up.

## Fetching branches: `devenv-fetch`

`devenv-fetch` gets all branches of `origin` from GitHub into `refs/remotes/origin/*`. It takes the
top folder of a repository or of a linked worktree. For example, for the project directory:

```bash
/opt/devenv/bin/devenv-fetch /app
```

Tell your agents this full path. It is the only form that Claude Code runs without a question, see
[Claude Code's rules](#claude-codes-rules). It needs no autonomous mode. It works in every session
that you gave a login, and the token decides which repositories it can read.

The command prints the address and one line for each branch that differs, or `up to date`:

```text
devenv-fetch: https://github.com/OWNER/REPO
  updated  origin/develop  1a2b3c4..5d6e7f8
  new      origin/reports  9a8b7c6
  gone     origin/old-reports  (kept; --prune removes it)
```

- **Only these refs.** Local branches, tags, the stash, `HEAD`, `origin/HEAD`, the index and your
  files stay as they are. New objects and the logs of the refs are written too. If the session has
  replaced the folder `refs/remotes/origin` with a link to another folder, the refs there change.
- **No tags.** A plain `git fetch` also brings new tags. This command never does, because fetched
  and local tags share one place.
- **Gone branches.** A branch that is gone on GitHub is reported and kept: its ref can be the last
  name of its commits. Add `--prune` after the folder to remove all gone branches.
- **A branch that became a folder.** When `x` is gone and `x/y` is new, or the other way round, Git
  cannot keep both. Without `--prune` nothing changes, and the exit code is 3.
- **A force push on GitHub** needs no option: the refs follow GitHub.
- **A symbolic ref** in the place of a branch of `origin` becomes a plain one, so a local commit
  cannot move it. When the commit stays the same, the line starts with `plain`.
  A symbolic ref that points to no commit is not reported as gone, and `--prune` keeps it.
- **Shallow clones and linked worktrees** work. The Git folder that the worktrees share must be
  in the session. A partial clone is refused, as for a push.

| Exit code | Meaning | What changed |
| --- | --- | --- |
| 0 | Done, or nothing new | Refs of `origin`, as printed |
| 1 | Refused before the network: wrong arguments, not a top folder, `origin` is not one github.com repository, a partial clone | Nothing |
| 2 | The fetch failed: no login, no access, or no network | Nothing |
| 3 | GitHub answered, but the update of the repository failed, for example because another fetch ran | See below |

After exit code 3, new objects can be in the repository. Before Git writes a ref, it locks all refs
of the call and compares them with their values from before the fetch. If one differs, it changes
none. So a slow run does not put an older commit over the result of a newer one. With `--prune`
there can be two calls: the first removes the gone branches that are in the way of new ones. When
only the second fails, the message names the removed branches. A run that is killed while Git writes
can leave a part of the refs changed. In all these cases, run the command again to finish.

**The fetch has the token, and the update has not.** The fetch runs from the same kind of empty
repository as the push, over HTTPS only. The update copies the new objects and changes the refs. It
uses no network, gets no credentials and runs no hooks. Some Git processes do read the config of
your repository, but none of its settings starts a program or changes where the token goes.

**What it does not protect from.** The token is readable in the session, with or without this
command. See [What limits a session with a token](#what-limits-a-session-with-a-token). The session
can also change the URL of `origin` to another GitHub repository that the token can read, and it can
write the refs of `origin` itself. The printed address shows which repository was fetched.

It is also safer than `git fetch` on the host for a repository that a session can change. On the
host, Git follows the config of the repository: a setting such as `core.sshCommand` names a program
that then runs with your rights.

## Autonomous mode

By default Claude Code asks before every `gh` and `devenv-push` call. You can let them run without
a question in two ways. One of them is enough, and each is taken back on its own:

| | The switch on the owner panel | The marker |
| --- | --- | --- |
| Counts for | Every Claude conversation in one container, also after `/clear` | One Claude session ID |
| Ends | When you turn it off, or with the container | At the time that you wrote, or with the container |

> [!WARNING]
> Pushes of task branches, pull requests and comments then go out before you see them. So do merges
> into the branches of your [merge file](#letting-a-session-merge). A text in a repository or in a
> pull request can lead an agent to publish something.

### The switch on the owner panel

The [owner panel](owner-panel.md) has the switch **GitHub without questions** for each session, on
the **Activity** tab and on the **Add-ons** tab. Press it at the session. One more press turns it
off, and the next call is asked again. Every new session starts with "off".

The switch is there for a connected session that you started with `devenv --with gh claude`, or with
`devenv --with gh` and no agent, where you start Claude Code yourself. The image must know it. After
an update of devenv, build the image again with `devenv --build --with gh` and start a new session.

The panel puts the file `gh-auto.json` into the answers of that session. The session has them as a
read-only mount, so it cannot write the file. Another session can write it when its own project
directory holds the state folder of the panel, see
[What the panel does not protect](owner-panel.md#what-the-panel-does-not-protect).

A container can live on after its terminal is gone. The permission lives on with it, so the session
stays on both tabs until you turn the switch off. On the **Activity** tab it stands under "Connection
lost", and **Remove** there takes the permission back too.

"Off" takes back only the permission of the panel. A valid marker still counts until its end.

### A marker for one Claude session

To let one Claude session run the calls until a time that you choose, write a marker into its
container from the host.

Set `id` to the container ID of the session, see
[Handing a session a token](#handing-a-session-a-token).
Set `session` to the ID of the Claude session: ask the agent for `$CLAUDE_CODE_SESSION_ID`. Both
values below are examples. `end` here is eight hours from now.

```bash
id=0f3a9c1e5b7d2468ace13579bdf02468ace13579bdf02468ace13579bdf02468
session=1f0c2b7a-4d3e-4a91-9c55-6e2f8a0b1c2d
end=$(( $(date +%s) + 8 * 3600 ))
printf '%s %s\n' "$end" "$session" \
    | docker exec -i -u root "$id" sh -c 'cat > /etc/devenv/gh-auto'
```

To end it early, run `docker exec -u root "$id" rm -f /etc/devenv/gh-auto`. It also ends at the end
time, and with the container.

The session cannot write the marker: it is a root-owned file in the root-owned `/etc/devenv`.
Another Claude session in the same container has another ID and is asked as usual.

### What runs without a question

While the switch is on or the marker is valid, the `PermissionRequest` hook of the add-on answers
"allow". It does so only for a Bash call that is one of these, written as plain words:

- a `gh` call that the wrapper would run (the wrapper checks it again when it runs);
- `devenv-push <folder> <branch>` (the program checks the folder and the branch when it runs).

In the same time, the hook refuses a call that runs `gh` or `devenv-push` in any other form. It
gives the agent a reason, and the agent runs the call again as one plain call. You are not asked.
This covers:

- a call that the wrapper refuses;
- any of `;` `&` `|` `<` `>` `(` `)` `$` `*` `?` `[` `]` `{` `}` `~`, a backquote, a backslash or
  a new line, quoted or not;
- a `#` outside quotes.

So `sleep 60; gh pr view 12`, a `cd` before the call and a pipe after it are refused. The hook finds
such a call by the first word of each command in the line. A here-document line that starts with
`gh` also counts, which costs the agent one retry and runs nothing.

Everything else is asked as usual, `git push` included. Without the switch and
without a valid marker for the session the hook never answers, and Claude Code asks. Codex and
Antigravity do not run the hooks of Claude Code: their own approval settings decide.

## Handing a session a token

Do this from the host, for one running session.

1. Create a token. The narrowest is a fine-grained personal access token with only the
   repositories that the work needs, **Pull requests: read and write**, **Contents: read and
   write**, and a short expiry. `devenv-push` needs Contents. Leave out **Workflows**: without it,
   GitHub refuses a push that changes `.github/workflows`.

   gh accepts fine-grained, classic and OAuth tokens for `--attach`, and checks that your account
   has write access to the repository. Which token permissions the upload needs is not documented.
   The help of gh names classic tokens for `--with-token`: a classic token with the scopes `repo`,
   `read:org` and `gist` is the documented way, but it reaches every repository that you can reach.
   An organization may have to approve a token first.

   Keep the token file outside the project directory: every session there sees it as `/app`.

2. List the sessions with their full container IDs and take the ID from the row of your session:

   ```bash
   docker ps --no-trunc --filter label=devenv \
       --format '{{.ID}}  {{.Names}}  {{.Label "devenv.role"}}  {{.Label "devenv"}}'
   ```

   Then log in. Set `id` to that ID and `token_file` to your token file. Both values are examples.

   ```bash
   id=0f3a9c1e5b7d2468ace13579bdf02468ace13579bdf02468ace13579bdf02468
   token_file=$HOME/tokens/gh-token
   docker exec -i -u node "$id" /usr/bin/gh auth login --with-token < "$token_file"
   docker exec -u node "$id" gh auth status
   ```

   - The command uses `/usr/bin/gh`, because the wrapper refuses `gh auth login`.
   - Use the ID and not the name. A name is free when its session ends, and the next session in the
     project directory takes it. A command by ID fails instead of reaching another session.
   - `-u node` matters. Without it gh runs as root with `HOME=/home/node`, and leaves files there
     that the session cannot read.

3. Check the login, one `--attach` with a small image on a test pull request, and `gh run list`
   before you rely on the token.

4. To take the token back, run
   `docker exec -u node "$id" /usr/bin/gh auth logout --hostname github.com`. Then revoke the
   token on GitHub or let it expire.

## Where a session can get credentials

devenv gives a session no GitHub credentials: none in the image, no volume for `~/.config/gh`, and
no `GH_TOKEN` from `.env.local`, because the launcher passes the container a fixed set of
variables. Two ways are outside its control:

- a token that is already readable in the project directory;
- a device-code login, which works only if you approve the code in your browser. It gives the
  session a token as well.

## What limits a session with a token

The wrapper, `devenv-push`, the hook and the rules of Claude Code are barriers for an agent that
uses the commands it is given. They do not stop a session that sets out to get round them:

- **The token is readable.** With no keyring in the container, gh keeps it in plain text in
  `~/.config/gh/hosts.yml`. Every process of the session can read it and call the GitHub API with
  it, past the wrapper: merge, close, push. A session can also keep a copy anywhere it can write,
  `/app` included. `gh auth logout` and the end of the session remove the file in the container; a
  copy on a volume or in `/app` survives. Only revoking the token, or its expiry, ends every copy.
- **`/usr/bin/gh` is still there.** Claude Code refuses gh called by its path, but not through
  `sh -c`, a script, or another agent.
- **The git config is writable by the session.** `/etc/devenv/gitconfig` can be changed, so
  `git push` with gh as its credential helper is one line of config away.

The limits that hold are those of the token (its repositories, permissions and expiry) and
**branch protection** on the repositories. Protect the default branch of each repository and the
branches that `devenv-push` refuses. Use a rule that needs a pull request with an approving review,
and that refuses force pushes and deletion. With Contents: write, a token can merge a pull request
through the API, and only such a rule stops it. If your account is an administrator of the
repository, the rule must apply to administrators too (in a ruleset: no bypass for your role).

Hand a token to a session that you are watching, and take it back when the work is done.

## Claude Code's rules

The add-on installs `/etc/claude-code/managed-settings.d/50-devenv-gh.json`:

- **`ask`** for `gh`, `devenv-push` and `git push`, also with options between `git` and `push`
  (`git -C <path> push`). A rule with a `*` before `push` also matches other git commands with the
  word `push` further on, for example in a commit message, and asks for those too.
- **`deny`** for gh called by a path that ends in `/bin/gh`, so that Claude reaches gh only through
  the wrapper. **`deny`** also for `devenv-push` called by a path, so that the `ask` rule always
  sees it. A command with `/bin/gh ` or `/devenv-push` in its text, for example in an argument, is
  refused as well.
- **`allow`** for `/opt/devenv/bin/devenv-fetch` with its arguments. Only this full path is on the
  list, because a bare name can start another file: see [Build and start](#build-and-start). The bare
  name works too, and Claude Code treats it like any other command.
- **The `PermissionRequest` hook** of the autonomous mode.

The rules ask in auto mode too. "Don't ask again" does not lift them: an allow rule of your own does
not outrank a managed `ask`. The `ask` and `deny` rules do not cover:

- **Other forms.** The rules match the command text only. `sh -c 'gh ...'`, a script that calls gh,
  or `curl` with the token do not match. The wrapper still checks every `gh` call that reaches it.
- **Several commands.** You get one question for each Bash call, however many commands it holds.
- **Your own hooks.** A `PermissionRequest` hook in your settings can answer in your place.
- **Another managed source.** By default, the first managed source wins. If your organization
  delivers managed settings from a server that set any policy, Claude Code reads those and skips
  this file, its rules and its hook with it. `/status` shows the source in force, `/permissions`
  shows the rules.

Codex and Antigravity do not read these rules: their own approval settings decide. The wrapper,
`devenv-fetch` and `devenv-push` apply to them as to Claude, also in a login shell (`bash -lc`): the
image puts its `PATH` back there for the session's user, so `gh` is still the wrapper.

## Network

gh needs `github.com` and `api.github.com`, and `uploads.github.com` for `--attach`. The addresses
of GitHub can change during a session. See
[A host that stops answering](network.md#a-host-that-stops-answering).
