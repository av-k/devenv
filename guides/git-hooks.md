# Shared git hooks

After this guide you can add a check that runs on every commit in a session, and know what it does
not stop.

A project may have a rule that every agent has to follow when it commits, whatever its own settings
do. So the image points git at one hook folder, `/opt/devenv/githooks`, for every repository. It
sets `core.hooksPath` in the environment of the session. This wins over a `core.hooksPath` of the
repository. Nothing is written to any `.git/config`, so git on your machine behaves as before.

## Add a check

Put the check into `.agents/guard/git/` of your project, as an executable file named after its hook.
This example looks at the first line of the commit message only. The line must start with `feat: `,
`fix: `, `docs: ` or `test: `:

```bash
mkdir -p .agents/guard/git
cat > .agents/guard/git/commit-msg <<'EOF'
#!/bin/sh
head -n 1 "$1" | grep -qE "^(feat|fix|docs|test): " || { echo "no type" >&2; exit 1; }
EOF
chmod +x .agents/guard/git/commit-msg
```

Inside a session, the variable `DEVENV_PROJECT_GITHOOKS` names another folder for the checks. The
launcher does not pass it, so setting it on your machine or in `.env.local` has no effect.

## The order of the hooks

For every hook that git calls, the image runs:

1. the hook of the repository, from `.git/hooks` or from its local `core.hooksPath`. It gets the
   same arguments, folder, input, output and environment as from git. If it fails, the call ends
   with its exit code, and the check of your project does not run;
2. then the check of your project with the same name, if there is one. It gets the same arguments
   and no input. It runs last, so it sees the commit message that the hook of the repository left.

A failed hook stops git only where git lets that hook stop it. `pre-commit` and `commit-msg` can
stop a commit, `post-commit` cannot.

A hook can see one difference: its `$0` is the path of its own file, sometimes absolute where git
alone gives a relative one. A hook that asks git for the hook folder
(`git rev-parse --git-path hooks`) gets the shared folder. So a hook installer that runs in a
session may fail.

## Which hooks run

These hook names run:

`applypatch-msg`, `pre-applypatch`, `post-applypatch`, `pre-commit`, `pre-merge-commit`,
`prepare-commit-msg`, `commit-msg`, `post-commit`, `pre-rebase`, `post-checkout`, `post-merge`,
`pre-push`, `pre-auto-gc`, `post-rewrite`, `sendemail-validate`.

A hook of the repository under another name **does not run in a session**: `push-to-checkout`,
`proc-receive`, `pre-receive`, `update`, `post-receive`, `post-update`, `reference-transaction`,
`post-index-change`, `fsmonitor-watchman` and `p4-*`. The comment in the `Dockerfile` says why.

## Differences from plain git

- A hook file without a `#!` line is run by bash. Git alone runs it with `/bin/sh`.
- When the repository has no such hook, `git hook run` for a name in the list above answers with
  the exit code of your check. When no check runs, it answers 0. Git alone answers 1.
- If a program rewrote `GIT_CONFIG_PARAMETERS` so that the entry of the image is not first, the hook
  of the repository is looked up without the `-c` options of the caller.

## Ways into the container

| Way in | Runs as | Project checks |
| --- | --- | --- |
| `devenv` | `node` | yes |
| `docker exec` | root | no |
| `docker exec -u node` | `node` | yes |

Root runs no project check, because a session can write the files of the project.

## What it does not stop

This is a guard against mistakes, not a security boundary. It does not stop:

- `git -c core.hooksPath=...`, an unset variable, or a program that clears the git environment
  (`devenv-push` does so on purpose) or replaces `GIT_CONFIG_PARAMETERS`;
- commits made without the commit hooks: `git commit-tree`, `git stash`, `git subtree`, tags, a
  fast-forward, a library that writes objects itself, a clean merge commit that `git rebase -r`
  makes again;
- a line that you type in the editor of `git commit --no-verify`: no hook runs after the editor.

## Git identity in a login shell

The commands `claude`, `codex` and `agy` set the git identity of each agent, also when you start an
agent from a shell in the container. A login shell (`bash -l`) is the exception: there
`~/.local/bin` comes first in `PATH`, so the real program runs without this step. Its commits then
normally carry the identity of the shell: `devenv`, or `agent-` with your `DEVENV_AGENT`. Start the
agent with `devenv`, or from a shell that is not a login shell. The
[README](../README.md#git-in-a-session) lists the identities.
