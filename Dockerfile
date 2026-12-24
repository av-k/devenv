# syntax=docker/dockerfile:1
#
# Sandboxed environment for coding agents: Claude Code, Codex CLI,
# Antigravity CLI. Agents run unprivileged; the only writable window into the
# host is the project directory bind-mounted at /app.

FROM node:26

# Pinned tool version. Override at build time with --build-arg. The agents'
# versions are declared with the agents below.
ARG MONGOSH_VERSION=2.10.0

ENV DEBIAN_FRONTEND=noninteractive

RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates \
        curl \
        git \
        jq \
        zstd \
        less \
        procps \
        util-linux \
        iptables \
        ipset \
        iproute2 \
        dnsutils \
    && rm -rf /var/lib/apt/lists/*

# MongoDB shell. Node is already present in the base image, so npm is the
# lightest route; no extra apt repository needed.
RUN npm install -g "mongosh@${MONGOSH_VERSION}" \
    && npm cache clean --force

# Codex installs its runtime under CODEX_HOME. At build time that points into
# the image so the binary is baked in; at run time CODEX_HOME is redirected to
# the credential volume. The launcher symlink stores an absolute path, so it
# keeps resolving into the image after the variable changes.
RUN mkdir -p /opt/codex /opt/devenv /etc/devenv \
    && chown -R node:node /opt/codex

# ---------------------------------------------------------------------------
# Agents, installed as the unprivileged user
# ---------------------------------------------------------------------------
USER node
ENV HOME=/home/node
ENV PATH=/home/node/.local/bin:${PATH}

# Each agent installs its latest release at build time. Override with
# --build-arg to pin one, e.g. CLAUDE_CODE_VERSION=2.1.263; Claude Code also
# takes "stable", a week-old release that skips ones with major regressions.
# Antigravity takes no version at all: its installer only fetches the
# manifest's current build. What landed is recorded in /opt/devenv/versions.txt.
#
# With the version left at "latest" nothing here changes between builds, so the
# cached layers would be reused indefinitely. AGENTS_REFRESH is what moves them:
# `devenv --update` passes a fresh value, which misses the cache from this point
# on and leaves the layers above it alone. `devenv --build` passes the value of
# the image it replaces, read back from the label, so it reuses that image's
# agent layers rather than whichever older ones are still in the cache.
#
# Declared here rather than at the top: a changed ARG invalidates every RUN
# after its declaration, and at the top that would include apt-get.
ARG AGENTS_REFRESH=
ARG CLAUDE_CODE_VERSION=latest
ARG CODEX_VERSION=latest
LABEL devenv.agents-refresh="${AGENTS_REFRESH}"

# Fail the build if either the download or the installer exits with an error.
SHELL ["/bin/bash", "-o", "pipefail", "-c"]

RUN curl -fsSL https://claude.ai/install.sh | bash -s -- "${CLAUDE_CODE_VERSION}"

RUN export CODEX_HOME=/opt/codex \
           CODEX_INSTALL_DIR=/home/node/.local/bin \
           CODEX_NON_INTERACTIVE=true \
           CODEX_RELEASE="${CODEX_VERSION}" \
    && curl -fsSL https://chatgpt.com/codex/install.sh | sh

RUN curl -fsSL https://antigravity.google/cli/install.sh | bash

SHELL ["/bin/sh", "-c"]

# ---------------------------------------------------------------------------
# Runtime configuration
# ---------------------------------------------------------------------------
USER root

# Record what actually landed in the image. The agents install whatever is
# latest at build time, so this file is the only record of which builds a given
# image contains. A failed version check must stop the build before it is tagged.
RUN built="$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
    && claude_version="$(su node -c 'claude --version')" \
    && codex_version="$(su node -c 'codex --version')" \
    && agy_version="$(su node -c 'agy --version')" \
    && node_version="$(node --version)" \
    && printf 'built: %s\nclaude: %s\ncodex:  %s\nagy:    %s\nnode:   %s\n' \
        "${built}" "${claude_version}" "${codex_version}" "${agy_version}" "${node_version}" \
        > /opt/devenv/versions.txt

# Agents self-update by writing into their own install directory. Making it
# read-only pins the versions to the image, which is the point of baking them
# in. DISABLE_AUTOUPDATER stops Claude Code from trying in the first place.
RUN chown -R root:root /home/node/.local /opt/codex \
    && chmod -R a-w /home/node/.local /opt/codex

ENV DISABLE_AUTOUPDATER=1
ENV CODEX_HOME=/home/node/.codex

# UTF-8. The slim base ships no locales package and falls back to
# ANSI_X3.4-1968, where non-ASCII breaks in ways that are hard to attribute:
# `wc -m` counts bytes, case conversion and sorting mangle text, and anything
# that asks the locale for an encoding gets ASCII. C.UTF-8 is built into glibc,
# so this costs no package and no image size.
#
# Deliberately set here rather than before the installs: an earlier ENV would
# invalidate every layer after it, and since the agents install their latest
# release, rebuilding those layers silently changes which versions are in the
# image. The build steps themselves are ASCII either way.
ENV LANG=C.UTF-8

COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY init-firewall.sh /usr/local/bin/init-firewall.sh
RUN chmod 0755 /usr/local/bin/entrypoint.sh /usr/local/bin/init-firewall.sh

# Per-agent git identity. The wrappers shadow the real binaries in PATH, so an
# agent started from a shell inside the container is attributed the same way as
# one started by the launcher. The directory is root-owned and unwritable for
# the same reason ~/.local is: a writable wrapper would be a way around the
# pinned versions.
COPY agent-identity.sh /opt/devenv/bin/agent-identity
RUN chmod 0555 /opt/devenv/bin/agent-identity \
    && for agent in claude codex agy; do \
           ln -s agent-identity "/opt/devenv/bin/${agent}"; \
       done \
    && chown -R root:root /opt/devenv/bin \
    && chmod a-w /opt/devenv/bin

# git has no per-user config in this image and the home directory's owner
# varies with DEVENV_UID, so the global config lives outside it. entrypoint.sh
# regenerates the file on every start.
ENV GIT_CONFIG_GLOBAL=/etc/devenv/gitconfig

# ---------------------------------------------------------------------------
# Python
#
# Agents reach for Python for throwaway scripts. An interpreter that cannot
# install a library is worse than none at all - it sends them looking for a way
# around - and on Debian that is what a bare python3 gives you: pip is not
# installed (`No module named pip`), and the interpreter is marked
# externally-managed, so pip would refuse anyway. The usual escape hatch,
# `pip install --user`, writes to ~/.local, which is read-only here on purpose.
#
# A virtualenv avoids all of it: pip inside one is not externally-managed, and
# `pip install` works with no flags and no environment variables.
#
# Installed in a layer of its own, after the agents, for the same reason the
# locale is: an earlier layer would invalidate the agent installs, which would
# then silently pick up whatever versions are latest.
# ---------------------------------------------------------------------------
RUN apt-get update && apt-get install -y --no-install-recommends \
        python3 \
        python3-venv \
    && rm -rf /var/lib/apt/lists/*

# The venv is writable by the runtime user - it has to be, for pip to work.
# /opt/devenv and /opt/devenv/bin around it stay root-owned and unwritable.
RUN python3 -m venv /opt/devenv/venv \
    && chown -R node:node /opt/devenv/venv

# Precedence, and it matters. The agent wrappers and the pinned agent binaries
# come first, so a package that installs a console script into the writable
# venv cannot shadow them. The venv still precedes /usr/bin, so python3 and pip
# are the venv's rather than the system's.
ENV PATH=/opt/devenv/bin:/home/node/.local/bin:/opt/devenv/venv/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin

# A login shell does not keep that PATH: /etc/profile sets one of its own, and
# an agent may run its commands in a login shell (`bash -lc`). There the
# wrappers were not found: `gh` was /usr/bin/gh, without the list of allowed
# operations of the gh add-on, and python3 was the system's. /etc/profile reads
# profile.d after it sets its PATH, so this file puts the line above back for
# the session's user. It holds the PATH as it is at this point of the build: an
# image on top that changes PATH has to write the file again. root keeps the
# PATH of /etc/profile, without the venv that the session can write. Root-owned
# and read-only, like the wrappers.
#
# ~/.profile runs after it and puts ~/.local/bin in front again, so in a login
# shell `claude`, `codex` and `agy` are the real binaries, without the identity
# wrapper; the wrappers of the add-ons have other names.
#
# The checks run as node, in bash and in sh, and compare inside the login
# shell, so a line that a startup file prints cannot pass for a path. They fail
# the build rather than the first session.
RUN printf 'if [ "$(id -u)" -ne 0 ]; then\n    PATH="%s"\n    export PATH\nfi\n' "${PATH}" \
        > /etc/profile.d/devenv-path.sh \
    && chmod 0444 /etc/profile.d/devenv-path.sh \
    && for shell in bash sh; do \
           for want in /opt/devenv/bin/agent-identity \
                       /opt/devenv/venv/bin/python3 \
                       /opt/devenv/venv/bin/pip; do \
               if ! setpriv --reuid=node --regid=node --init-groups -- \
                       "${shell}" -lc 'test "$(command -v "${0##*/}")" = "$0"' "${want}"; then \
                   echo "login ${shell}: ${want##*/} is not ${want}" >&2; \
                   exit 1; \
               fi; \
           done; \
       done

# One git hook folder for every repository, so that a project's rule about
# commits holds for any agent, without a hook of that agent's own. The
# dispatcher is linked under each hook name; it runs the repository's own hook,
# which git no longer runs itself, and then the project check of the same name -
# see "Shared git hooks" in README.md. Root-owned and unwritable, like the
# wrappers.
#
# Some names are left out on purpose, and a repository's own hook under one of
# them does not run in a session:
#  - push-to-checkout and proc-receive: a hook file under these names changes
#    what git does, even when it only passes the call on;
#  - pre-receive, update, post-receive, post-update: the rest of the receiving
#    side of a push;
#  - reference-transaction, post-index-change: they would run on every write of
#    a ref or of the index;
#  - fsmonitor-watchman: git takes its path from core.fsmonitor;
#  - p4-*: for git p4 alone.
COPY githooks/dispatch /opt/devenv/githooks/dispatch
RUN chmod 0555 /opt/devenv/githooks/dispatch \
    && for hook in applypatch-msg pre-applypatch post-applypatch pre-commit \
                   pre-merge-commit prepare-commit-msg commit-msg post-commit \
                   pre-rebase post-checkout post-merge pre-push pre-auto-gc \
                   post-rewrite sendemail-validate; do \
           ln -s dispatch "/opt/devenv/githooks/${hook}" || exit 1; \
       done \
    && chown -R root:root /opt/devenv/githooks \
    && chmod a-w /opt/devenv/githooks

# Through the environment rather than a config file: this wins over a
# core.hooksPath that a repository sets for itself, and writes nothing into any
# repository, so the host never sees it. GIT_CONFIG_PARAMETERS is the variable
# `git -c` writes, and one variable on purpose: an agent that filters variables
# by name ("KEY") would leave git a GIT_CONFIG_COUNT without its
# GIT_CONFIG_KEY_0, and git then fails every command.
ENV GIT_CONFIG_PARAMETERS="'core.hooksPath'='/opt/devenv/githooks'"

# One commit, as node, must run the repository's own hook and then the project
# check. Git runs both at the top of the work tree, so each writes one level up.
# It fails the build rather than the first session.
RUN setpriv --reuid=node --regid=node --init-groups -- sh -c '\
    dir="$(mktemp -d)" \
    && git init -q "${dir}/repo" \
    && mkdir -p "${dir}/checks" "${dir}/repo/.git/hooks" \
    && printf "#!/bin/sh\necho own >> ../order\n" > "${dir}/repo/.git/hooks/commit-msg" \
    && printf "#!/bin/sh\necho project >> ../order\n" > "${dir}/checks/commit-msg" \
    && chmod +x "${dir}/repo/.git/hooks/commit-msg" "${dir}/checks/commit-msg" \
    && GIT_AUTHOR_NAME=build GIT_AUTHOR_EMAIL=build@devenv.local \
       GIT_COMMITTER_NAME=build GIT_COMMITTER_EMAIL=build@devenv.local \
       DEVENV_PROJECT_GITHOOKS="${dir}/checks" \
       git -C "${dir}/repo" commit -q --allow-empty -m build \
    && order="$(tr "\n" " " < "${dir}/order")" \
    && if [ "${order}" != "own project " ]; then \
           echo "githooks: a commit ran \"${order}\", not the own hook and then the project check" >&2; \
           exit 1; \
       fi \
    && rm -rf "${dir}"'

# owner-ask: how an agent puts a question on the owner panel of the host and
# takes the answer. panel-addon: how a tool reads its switch on that panel and
# reports its state to it. cards.py and reports.py hold the limits and checks of
# a card and of a report. The panel loads the same files from the clone, so after
# a change to them the image has to be built again. session_side.py is what the
# two programs share. Root-owned and unwritable, like the wrappers: a session
# must not change the checks it is held to. The modes are set here, not taken
# from the clone, where they depend on the umask.
#
# After the git hooks and not beside the other tools above, so that a change to
# the panel rebuilds no earlier layer.
COPY panel/owner-ask panel/panel-addon /opt/devenv/bin/
COPY panel/devenv_panel/__init__.py panel/devenv_panel/cards.py \
     panel/devenv_panel/reports.py panel/devenv_panel/session_side.py \
     /opt/devenv/lib/devenv_panel/
RUN chmod 0555 /opt/devenv/bin/owner-ask /opt/devenv/bin/panel-addon \
       /opt/devenv/lib /opt/devenv/lib/devenv_panel \
    && chmod 0444 /opt/devenv/lib/devenv_panel/*.py \
    && chown -R root:root /opt/devenv/bin/owner-ask /opt/devenv/bin/panel-addon \
       /opt/devenv/lib

# The build mounts no panel, so a working install answers 3, "no panel". Any
# other status means that a program or its modules cannot be read or do not run
# as node: fail the build rather than the first session.
RUN status=0; \
    setpriv --reuid=node --regid=node --init-groups -- /opt/devenv/bin/owner-ask status || status=$?; \
    if [ "${status}" -ne 3 ]; then \
        echo "owner-ask: 'owner-ask status' ended with ${status}, not with 3" >&2; \
        exit 1; \
    fi
RUN status=0; \
    setpriv --reuid=node --regid=node --init-groups -- /opt/devenv/bin/panel-addon switch inbox || status=$?; \
    if [ "${status}" -ne 3 ]; then \
        echo "panel-addon: 'panel-addon switch inbox' ended with ${status}, not with 3" >&2; \
        exit 1; \
    fi

# The start program of the workspace: entrypoint.sh puts this helper before the
# command when the owner allowed it on the host; see "A start program of the
# workspace" in README.md. Not on PATH: nobody has to call it. Root-owned and
# unwritable, like the wrappers.
COPY session-start /opt/devenv/lib/session-start
RUN chmod 0555 /opt/devenv/lib/session-start \
    && chown root:root /opt/devenv/lib/session-start

# As node, by its first line, as entrypoint.sh starts it. A helper that cannot
# start would keep every session with the permission from starting.
RUN setpriv --reuid=node --regid=node --init-groups -- /opt/devenv/lib/session-start --help

WORKDIR /app

# Starts as root only long enough to apply the egress filter, then drops to
# the node user for the actual session.
ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
CMD ["bash"]
