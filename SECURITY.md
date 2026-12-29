# Security

devenv makes the mistakes of an AI coding agent harder and smaller. It does not stop an attacker.
This file says how to report a problem, what devenv protects and what it does not.

## Report a problem

Please report a security problem in private, not in a public issue:

1. Open the repository on GitHub: <https://github.com/av-k/devenv>.
2. Open the **Security** tab.
3. Press **Report a vulnerability**.

Write what you did, what happened, and what you expected. Do not put real passwords or tokens in the
report.

Fixes go to the latest `main` only. There is no fixed time for an answer.

## What it protects

- **Your files outside the project.** A session gets the project directory and the volume with the
  login and settings of its agent. It can write both. It also gets the allowlist (read-only) and
  three folders of the [owner panel](guides/owner-panel.md), of which it can write one. It gets
  nothing else of the host. A shell that you start with `devenv` alone gets the volumes of all three
  agents.
- **Root rights.** The container starts as root to set up the network filter, and then runs the
  command as the user `node`. The image has no `sudo`.
- **The network.** The session reaches DNS, the addresses of the allowlist and the ports of your
  machine that you open with `--host-port`. Other connections are rejected, with the exceptions
  below. If the filter cannot be applied, the session does not start. One case is different: when
  `ip6tables` cannot clear the IPv6 rules and the container has no way out over IPv6, the session
  starts with a warning.
- **The programs in the image.** The installed agents, the filter and the wrappers belong to root,
  so the session cannot change them. It can install and run other programs.
- **The allowlist.** A session gets it read-only. You can change it on the owner panel, which is on
  the host, and give it to open sessions there. The key in the address of the page is enough for
  both. So whoever has the key can change the network of the open sessions of every project that
  uses this file. Another program of your user can write the file without the panel anyway.
- **The answers on the owner panel.** A session can read its answers and cannot write them, as long
  as the project directory and the state folder do not lie in one another. The page listens on
  `127.0.0.1` only and needs the key in its address. The same holds for the permission of the switch
  **GitHub without questions**.

## What it does not protect

- **The project directory.** The session can change or delete everything in it. It can write a Git
  hook, a script or a build file that runs with your rights when you use it on the host.
- **DNS.** The rule for DNS opens port 53 (UDP and TCP) only to the resolvers of the container.
  They pass on a question for any name, so a program can send data out in such questions, past
  the allowlist.
- **Data for an allowed host.** An allowlist with GitHub does not stop an agent that sends your code
  to another repository on GitHub.
- **Other sites on an allowed address.** The filter checks addresses, not names or ports. Large
  services share addresses.
- **The login and settings of an agent.** Everything in a session can read and change them, and all
  your projects share them. So a session can change how the agent works in later sessions, also in
  other projects.
- **What goes to GitHub without a question.** The switch **GitHub without questions** on the owner
  panel lifts the question of Claude Code before a push of a task branch, a pull request or a
  comment, and before a merge where you wrote a merge file. It is off at the start of each session.
  While it is on, a text that the agent reads can lead it to publish something, and you see it only
  later. The key in the address of the page is enough to turn it on.
- **Tokens in a session.** Everything in a session can read and copy a token that you hand to it.
- **Holes in Docker or in the kernel.** The container shares the kernel of the host.
- **A session in the wrong directory.** In your home directory, the session has your keys. In the
  clone that you run devenv from, or in a directory that holds it, the session can change the
  launcher or `.env.local`, and they run on your machine at the next start. When the project
  directory holds the state folder of the panel, the session can write the answers of all other
  sessions, and give them the permission for GitHub. When it holds the allowlist, the session can
  open the network for every later session.
- **Other programs of your user on the host.** They can read and change the state folder and the
  allowlist.

## Boundary or barrier

A boundary should hold also when the agent tries to get round it. A barrier only stops mistakes: an
agent that wants to can get round it.

| Guard | What it is |
| --- | --- |
| Only these are mounted: the project, the volumes of the agent, the allowlist and folders of the panel | Boundary, as strong as Docker and the kernel |
| No root rights in the session | Boundary, as strong as Docker and the kernel |
| Network filter | Barrier: DNS and every allowed host are ways out |
| Read-only allowlist | Boundary, if the allowlist does not lie in the project directory of a session |
| Read-only answers and settings of the owner panel | Boundary, if the project directory and the state folder do not lie in one another |
| "An answer is not a permission" on the owner panel | Barrier: the agent is told so, nothing enforces it |
| Question of Claude Code before a `gh` call, which **GitHub without questions** lifts | Barrier: the token can be used without it |
| Shared Git hooks and project checks | Barrier: one Git option turns them off |
| Name of the agent in commits | Barrier: a session can set any name |
| Permission for the start program | Boundary, if the project directory and the state folder do not lie in one another. The program itself is not protected: every session can change it |
| List of operations of the `gh` add-on, and its push program | Barrier: the token can be used without them |
| Rights of the token, and branch protection on GitHub | Boundary, kept by GitHub and not by devenv |

## What is not a bug

These are known and wanted, or known and not solved. Please do not report them as security problems:

- Everything under [What it does not protect](#what-it-does-not-protect), and a way round a guard
  that the table calls a barrier.
- The effect of an option that you choose yourself: `--open` turns the network filter off,
  `--nested-sandbox` turns Docker's seccomp filter off for the whole session, and `--host-port` lets
  the session reach a port of the host.
- `docker exec` without `-u node` gives you root in the container. Only somebody who may use Docker
  on the host can do that.
- The start program runs code that a session could change. That is why it is off until you allow it.
- Merges by a session after you wrote a merge file. See the [gh guide](guides/gh-add-on.md).
- Calls without a question after you turned on **GitHub without questions**, or wrote a marker.

A way to break a guard that the table calls a boundary is a security problem. So is a host that the
filter lets through although nothing above explains it. Please report both.

## How to stay safe

- Keep production passwords and keys out of the project directory.
- Read the changes before you merge them, and read a script before you run it on the host.
- Give a session a token with few rights and a short life, and take it back after the work.
- Protect the important branches on GitHub with a rule that asks for a review.
- Keep the allowlist short.
