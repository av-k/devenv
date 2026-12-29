# syntax=docker/dockerfile:1
#
# GitHub CLI add-on: gh for an agent that opens pull requests, comments on them
# and attaches screenshots to them. Built on top of the base by
# `devenv --build --with gh` and used with `devenv --with gh <agent>`.
#
# The image carries the program and no credentials. A session starts logged
# out, and the owner hands one running session a token from the host - see
# guides/gh-add-on.md. Nothing here, in the launcher or in a volume
# gives a session a token.
#
# Sessions run behind the egress filter, so everything is installed here, at
# build time.

# The launcher always passes the image to build on. The default only gives a
# plain `docker build` of this directory a valid FROM.
ARG BASE_IMAGE=devenv:local
FROM ${BASE_IMAGE}

# The first release whose `gh pr create`, `gh pr edit` and `gh pr comment`
# take --attach, the flag that uploads a screenshot. The build fails below it.
ARG GH_MIN_VERSION=2.99.0

# SHA-256 of githubcli-archive-keyring.gpg, as published in docs/install_linux.md
# of cli/cli. When GitHub rotates the key, the build fails at this check: take
# the new value from that page, never from the downloaded file.
ARG GH_KEYRING_SHA256=6084d5d7bd8e288441e0e94fc6275570895da18e6751f70f057485dc2d1a811b

# The version is fixed by the image, as the agents' are, so gh has no update to
# announce. Set before the RUN, so the checks there do not look for one either.
ENV GH_NO_UPDATE_NOTIFIER=1

# gh comes from GitHub's own apt repository, the source GitHub documents for
# Debian, whose packages are signed with the keyring checked above. It takes the
# latest release there at build time, like the agents in the base: the layer is
# rebuilt with the base (`devenv --update --with gh`), and `devenv --build`
# keeps the cached one.
#
# Debian has a gh package of its own. Only GitHub's index is fetched, into an
# emptied lists directory, so Debian's package is never a candidate: without
# GitHub's gh the install fails instead of falling back. --error-on=any fails
# the update itself when the index cannot be fetched, where by default it can
# succeed without it. `apt-cache policy gh` is printed for the build log: the
# installed version and where it came from.
#
# The base ends as root, so this runs as root - with HOME pointed at root's own,
# for the reason the playwright add-on gives: the base sets HOME=/home/node for
# every later stage.
#
# The checks fail the build rather than the first session. gh runs on its own
# first and its output is read afterwards: RUN's /bin/sh runs without pipefail,
# so in `gh ... | grep` a failing gh would go unnoticed.
#  - the version must be a plain release, X.Y.Z. dpkg alone would rank
#    "2.99.0-rc.1" above 2.99.0;
#  - it must not be below GH_MIN_VERSION;
#  - each of the three commands must declare --attach in the FLAGS section of
#    its help, on a line that starts with the flag, so neither a mention in a
#    description or an example nor a later --attachments passes for it.
#
# The version is appended to the base's record, so
# `devenv --versions --with gh` shows what this image added.
RUN export HOME=/root \
    && keyring=/etc/apt/keyrings/githubcli-archive-keyring.gpg \
    && install -d -m 0755 /etc/apt/keyrings /etc/apt/sources.list.d \
    && curl -fsSL -o "${keyring}" https://cli.github.com/packages/githubcli-archive-keyring.gpg \
    && echo "${GH_KEYRING_SHA256}  ${keyring}" | sha256sum -c - \
    && chmod 0644 "${keyring}" \
    && echo "deb [arch=$(dpkg --print-architecture) signed-by=${keyring}] https://cli.github.com/packages stable main" \
        > /etc/apt/sources.list.d/github-cli.list \
    && rm -rf /var/lib/apt/lists/* \
    && apt-get update --error-on=any \
        -o Dir::Etc::sourcelist=sources.list.d/github-cli.list \
        -o Dir::Etc::sourceparts=- \
    && apt-get install -y --no-install-recommends gh \
    && apt-cache policy gh \
    && rm -rf /var/lib/apt/lists/* \
    && out="$(/usr/bin/gh --version)" \
    && version="$(printf '%s\n' "${out}" | sed -n '1s/^gh version \([^ ]*\).*/\1/p')" \
    && if ! echo "${version}" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'; then \
           echo "gh: no release version in 'gh --version' (read '${version}')" >&2; \
           exit 1; \
       fi \
    && if ! dpkg --compare-versions "${version}" ge "${GH_MIN_VERSION}"; then \
           echo "gh ${version} is older than ${GH_MIN_VERSION}, the first release with --attach" >&2; \
           exit 1; \
       fi \
    && for cmd in create edit comment; do \
           out="$(/usr/bin/gh pr "${cmd}" --help 2>&1)" || exit 1; \
           if ! printf '%s\n' "${out}" \
                   | awk '/^(FLAGS|Flags:)/ { f = 1; next } /^[^[:space:]]/ { f = 0 } f' \
                   | grep -Eq -- '^[[:space:]]+(-[[:alnum:]], )?--attach[[:space:]]'; then \
               echo "gh ${version}: 'gh pr ${cmd}' has no --attach" >&2; \
               exit 1; \
           fi; \
       done \
    && echo "gh:     ${version}" >> /opt/devenv/versions.txt

# The gh wrapper with the list of allowed operations, devenv-fetch and
# devenv-push go where the base puts the agents' wrappers: first in the image's
# PATH, root-owned and unwritable, so nothing in a session can replace them. A
# program in a session can still put a folder of its own ahead of them in PATH;
# only the full path always means these files. devenv-fetch loads devenv-push
# from its own folder, so the two stay together.
# The PermissionRequest hook of the autonomous mode is not a command for the
# session, so it goes to /opt/devenv/lib. All four run with the system Python
# in isolated mode, so nothing in the session's writable virtualenv is loaded.
COPY --chown=0:0 --chmod=0555 gh devenv-fetch devenv-push /opt/devenv/bin/
COPY --chown=0:0 --chmod=0555 gh-auto-approve /opt/devenv/lib/

# Says that the hook in this image knows the switch of the owner panel. The
# launcher passes it on, and the panel shows the switch only then. An add-on
# image that is built on top of this one inherits the label.
LABEL devenv.gh-auto="1"

# Claude Code asks before `gh`, `devenv-push` and `git push` calls, in every
# project and in auto mode too, refuses gh called by an absolute path, runs
# devenv-fetch by its full path without a question, and runs the
# autonomous-mode hook; guides/gh-add-on.md says which forms of a command
# the rules match. A drop-in file rather than managed-settings.json, so it
# merges with a policy file the base or another add-on may bring. JSON has no
# comments, so the rules and their limits are in guides/gh-add-on.md. Root-owned
# and read-only, like everything else the session must not change; set on this
# file alone, so other policy files keep their own owner and mode.
COPY --chown=0:0 --chmod=0444 managed-settings.json /etc/claude-code/managed-settings.d/50-devenv-gh.json

# The four programs start in the image, not first in a session: the wrapper
# runs gh for an allowed operation and refuses a forbidden one with its own
# message, devenv-fetch and devenv-push refuse a call without arguments, and
# the hook answers "allow" only while a marker names the session (a build has no
# mount for the switch of the owner panel). The test marker is removed in the
# same step, so the image carries none. A login shell
# of the session's user must find the commands as well: /etc/profile sets a PATH
# of its own, and the base puts the image's PATH back in /etc/profile.d.
# Without that file `gh` in `bash -lc` is /usr/bin/gh, past the list of allowed
# operations. Checked as node, in bash and in sh.
RUN /opt/devenv/bin/gh --version >/dev/null \
    && refusal="$(/opt/devenv/bin/gh pr merge 1 2>&1 >/dev/null || true)" \
    && case "${refusal}" in *"is not allowed in a devenv session"*) ;; \
           *) echo "gh wrapper: 'gh pr merge' was not refused: ${refusal}" >&2; exit 1 ;; esac \
    && for name in devenv-fetch devenv-push; do \
           status=0; usage="$("/opt/devenv/bin/${name}" 2>&1)" || status=$?; \
           case "${status} ${usage}" in "1 ${name}: usage:"*) ;; \
               *) echo "${name}: a call without arguments was not refused with 1: ${status} ${usage}" >&2; \
                  exit 1 ;; esac; \
       done \
    && event='{"tool_name": "Bash", "session_id": "build", "tool_input": {"command": "gh pr view 1"}}' \
    && without_marker="$(echo "${event}" | /opt/devenv/lib/gh-auto-approve)" \
    && echo "$(( $(date +%s) + 600 )) build" > /etc/devenv/gh-auto \
    && with_marker="$(echo "${event}" | /opt/devenv/lib/gh-auto-approve)" \
    && rm /etc/devenv/gh-auto \
    && if [ -n "${without_marker}" ]; then \
           echo "gh-auto-approve: answered without a marker: ${without_marker}" >&2; exit 1; \
       fi \
    && case "${with_marker}" in *'"allow"'*) ;; \
           *) echo "gh-auto-approve: no allow with a marker: '${with_marker}'" >&2; exit 1 ;; esac \
    && for shell in bash sh; do \
           for name in gh devenv-fetch devenv-push; do \
               if ! setpriv --reuid=node --regid=node --init-groups -- \
                       "${shell}" -lc 'test "$(command -v "${0##*/}")" = "$0"' "/opt/devenv/bin/${name}"; then \
                   echo "login ${shell}: ${name} is not /opt/devenv/bin/${name}" >&2; \
                   exit 1; \
               fi; \
           done; \
       done
