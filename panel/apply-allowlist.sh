#!/bin/sh
# Gives a running session a new allowlist. The owner panel hands this text to `sh -c`
# in the container, as root, so sessions of older images can take it too.
#
# Stdin: the SHA-256 of the list on a line of its own, then the list.
# Stdout: "applied <entries>" and a line "left <name>" for each entry that gave no
# address, or "failed <word>", which means that the old list is still in place.
# The last line is "end".
#
# It changes no rule. The rule of init-firewall.sh names a set, so this fills a second
# set from the list in the same way, and swaps the two in one step. Until then the
# filter has the old list, whatever fails or is killed here.
set -uf

SETNAME="devenv-allow"
NEXT="devenv-allow-next"
# Only root can open it, so the session cannot hold the lock.
LOCK="${DEVENV_APPLY_LOCK:-/etc/devenv/apply-allowlist.lock}"
LOCK_SECONDS=5
NEWLINE='
'
locked=""

give_up() {
    trap '' HUP INT TERM
    # Without the lock, the second set is that of another run.
    [ -z "$locked" ] || ipset destroy "$NEXT" 2>/dev/null
    printf 'failed %s\nend\n' "$1"
    exit 1
}

trap 'give_up slow' HUP INT TERM

# The "x" keeps the line breaks at the end, which $( ) takes off.
IFS= read -r digest
list=$(cat; printf x)
list=${list%x}
# No program below may read from the panel.
exec </dev/null

# When the panel ends in the middle, a piece arrives, and its last name can be another host.
sum=$(printf '%s' "$list" | sha256sum)
[ "${sum%% *}" = "$digest" ] || give_up failed

umask 077
exec 9>"$LOCK"
flock -w "$LOCK_SECONDS" 9 || give_up busy
locked=1

# Both are missing with --open. At the start of a session the rule comes when the set is full.
ipset list "$SETNAME" >/dev/null 2>&1 || give_up no-filter
iptables -C OUTPUT -m set --match-set "$SETNAME" dst -j ACCEPT 2>/dev/null || give_up no-filter

# A run that was killed leaves its set behind.
ipset destroy "$NEXT" 2>/dev/null
ipset create "$NEXT" hash:net 2>/dev/null || give_up failed

applied=0
left=""
# White space inside a line goes too, as at the start. What is left has none, so each word is one line.
for host in $(printf '%s\n' "$list" | sed 's/#.*//' | tr -d ' \t\v\f\r'); do
    found=""
    case "$host" in
        *[!0-9./]*)
            for ip in $(getent ahostsv4 "$host" 2>/dev/null | awk '{print $1}' | sort -u); do
                ipset -exist add "$NEXT" "$ip" 2>/dev/null && found=1
            done ;;
        *)
            ipset -exist add "$NEXT" "$host" 2>/dev/null && found=1 ;;
    esac
    if [ -n "$found" ]; then
        applied=$((applied + 1))
    else
        left="${left}left ${host}${NEWLINE}"
    fi
done
[ "$applied" -gt 0 ] || give_up nothing

# From here on a signal must not turn "applied" into "failed".
trap '' HUP INT TERM
ipset swap "$NEXT" "$SETNAME" 2>/dev/null || give_up failed
ipset destroy "$NEXT" 2>/dev/null
printf 'applied %s\n%send\n' "$applied" "$left"
