#!/usr/bin/env python3
"""Run with python3 tests/test_firewall.py. The network filter script, and the script that gives a running session a new
list: no Docker, no root, no real rule.

init-firewall.sh runs as it is, with the allowlist named by DEVENV_ALLOWLIST, and panel/apply-allowlist.sh as the panel
starts it. PATH holds one folder only, with stand-ins for the programs that change or ask the network and links to the
text tools. So a program that a script starts by name and that is not in the folder is not found, instead of the real
one running.
"""

import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import unittest


REPOSITORY = Path(__file__).resolve().parents[1]
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import allowlist  # noqa: E402

FIREWALL = REPOSITORY / "init-firewall.sh"
APPLY = REPOSITORY / "panel" / "apply-allowlist.sh"
STAND_INS = ("iptables", "ip6tables", "ipset", "getent", "ip")
TEXT_TOOLS = ("awk", "cat", "flock", "sed", "sha256sum", "sort", "tr")
TIMEOUT_SECONDS = 20
# The one name that the stand-in for getent knows.
KNOWN_HOST, KNOWN_ADDRESS = "shop.example.com", "192.0.2.10"
REFUSED = "devenv: could not add address or range:"
NOTHING = "devenv: allowlist resolved to nothing; refusing to apply an empty filter."
RESOLVER = "192.0.2.53"

# Records each call. The sets and the one rule that names a set are in the files `sets` and `rule`. Like ipset with a
# hash:net set, `add` refuses what is no address or range, a range of all addresses, and a repeat unless -exist stands
# before the command. The file `fault` names a call by its number and what happens at it.
STAND_IN = f"""#!{sys.executable} -IS
import ipaddress, json, os, signal, sys, time
from pathlib import Path
program, arguments = Path(sys.argv[0]), sys.argv[1:]
root = program.parent.parent
with open(root / "calls", "a") as calls:
    calls.write(json.dumps([program.name, *arguments]) + "\\n")
fault = json.loads((root / "fault").read_text()) if (root / "fault").exists() else {{}}
if fault.get("call") == len((root / "calls").read_text().splitlines()):
    if fault["what"] == "fail":
        sys.exit(1)
    if fault["what"] == "sleep":
        time.sleep(30)
    if fault["what"] == "kill":
        os.killpg(0, signal.SIGKILL)
    if fault["what"] == "end":
        os.kill(os.getppid(), signal.SIGTERM)
rule = root / "rule"
if program.name == "iptables":
    if arguments[0] == "-F":
        rule.unlink(missing_ok=True)
    if "--match-set" in arguments:
        if arguments[0] == "-A":
            rule.write_text(json.dumps(arguments[1:]))
        elif not rule.exists() or json.loads(rule.read_text()) != arguments[1:]:
            sys.exit(1)
if program.name == "getent":
    if arguments[1] != "{KNOWN_HOST}":
        sys.exit(2)
    print("{KNOWN_ADDRESS} STREAM {KNOWN_HOST}")
repeat_is_fine = arguments[:1] == ["-exist"]
words = arguments[1:] if repeat_is_fine else arguments
if program.name != "ipset":
    sys.exit()
stored = root / "sets"
sets = json.loads(stored.read_text()) if stored.exists() else {{}}
if words[0] == "create":
    if words[1] in sets:
        sys.exit(1)
    sets[words[1]] = []
elif any(name not in sets for name in (words[1:3] if words[0] == "swap" else words[1:2])):
    sys.exit(1)
elif words[0] == "destroy":
    del sets[words[1]]
elif words[0] == "swap":
    sets[words[1]], sets[words[2]] = sets[words[2]], sets[words[1]]
elif words[0] == "add":
    if len(words) != 3:
        sys.exit(1)
    try:
        network = ipaddress.ip_network(words[2], strict=False)
    except ValueError:
        sys.exit(1)
    if network.prefixlen == 0:
        sys.exit(1)
    member = str(network)
    known = sets[words[1]]
    if member in known:
        sys.exit(0 if repeat_is_fine else 1)
    known.append(member)
elif words[0] != "list":
    sys.exit(2)
stored.write_text(json.dumps(sets))
"""


class FirewallTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.programs = self.root / "bin"
        self.programs.mkdir()
        for name in STAND_INS:
            (self.programs / name).write_text(STAND_IN)
            (self.programs / name).chmod(0o755)
        for name in TEXT_TOOLS:
            os.symlink(shutil.which(name), self.programs / name)

    def start(self, *lines, resolv_conf=f"nameserver {RESOLVER}\n"):
        allowlist = self.root / "allowlist.txt"
        allowlist.write_text("".join(f"{line}\n" for line in lines))
        resolvers = self.root / "resolv.conf"
        resolvers.write_text(resolv_conf)
        environment = {"PATH": str(self.programs), "DEVENV_ALLOWLIST": str(allowlist),
                       "DEVENV_RESOLV_CONF": str(resolvers)}
        return subprocess.run([FIREWALL], env=environment, stdin=subprocess.DEVNULL, capture_output=True,
                              text=True, timeout=TIMEOUT_SECONDS)

    def calls(self, program):
        """The arguments of each call of one stand-in, in order."""
        recorded = self.root / "calls"
        lines = recorded.read_text().splitlines() if recorded.exists() else []
        return [call[1:] for call in map(json.loads, lines) if call[0] == program]

    def added(self):
        """The entries that the script gave to `ipset add`."""
        return [call[-1] for call in self.calls("ipset") if "add" in call[:2]]


class FirewallTests(FirewallTestCase):
    def rules(self, resolvers=(RESOLVER,)):
        """All iptables calls of a start without host ports, in their order."""
        return [
            ["-F", "OUTPUT"],
            ["-A", "OUTPUT", "-o", "lo", "-j", "ACCEPT"],
            *(["-A", "OUTPUT", "-d", address, "-p", protocol, "--dport", "53", "-j", "ACCEPT"]
              for address in resolvers for protocol in ("udp", "tcp")),
            ["-A", "OUTPUT", "-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-m", "set", "--match-set", "devenv-allow", "dst", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-m", "limit", "--limit", "10/min", "-j", "LOG", "--log-prefix", "devenv-deny: "],
            ["-A", "OUTPUT", "-j", "REJECT", "--reject-with", "icmp-port-unreachable"]]

    def dns_rules(self):
        """The iptables calls that name port 53."""
        return [call for call in self.calls("iptables") if "53" in call]

    def test_should_add_a_literal_address_and_range_without_a_message(self):
        result = self.start("192.0.2.7", "198.51.100.0/24")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.added(), ["192.0.2.7", "198.51.100.0/24"])
        self.assertIn("egress filter active (2 entries allowed)", result.stdout)

    def test_should_name_an_invalid_literal_and_start_without_it(self):
        result = self.start("300.1.1.1", "192.0.2.7")
        self.assertEqual((result.returncode, result.stderr), (0, f"{REFUSED} 300.1.1.1\n"))
        self.assertIn("egress filter active (1 entries allowed)", result.stdout)

    def test_should_name_all_invalid_entries_in_one_line(self):
        result = self.start("300.1.1.1  # typo", "192.0.2.7", "10.0.0.0/40")
        self.assertEqual(result.stderr, f"{REFUSED} 300.1.1.1 10.0.0.0/40\n")

    def test_should_add_a_repeated_entry_without_a_message(self):
        result = self.start(KNOWN_HOST, KNOWN_ADDRESS, "198.51.100.0/24", "198.51.100.0/24")
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual(self.added(), [KNOWN_ADDRESS, KNOWN_ADDRESS, "198.51.100.0/24", "198.51.100.0/24"])
        self.assertIn("egress filter active (4 entries allowed)", result.stdout)

    def test_should_name_a_range_of_all_addresses_that_the_set_refuses(self):
        result = self.start("0.0.0.0/0")
        self.assertEqual((result.returncode, result.stderr), (1, f"{REFUSED} 0.0.0.0/0\n{NOTHING}\n"))

    def test_should_name_a_domain_that_does_not_resolve_apart_from_refused_entries(self):
        result = self.start("example.invalid", "300.1.1.1", "192.0.2.7")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stderr, f"{REFUSED} 300.1.1.1\ndevenv: could not resolve: example.invalid\n")

    def test_should_refuse_a_list_without_a_usable_entry_and_name_its_entries(self):
        result = self.start("300.1.1.1", "example.invalid", "10.0.0.0/40")
        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertEqual(result.stderr, f"{REFUSED} 300.1.1.1 10.0.0.0/40\n"
                                        f"devenv: could not resolve: example.invalid\n{NOTHING}\n")
        self.assertEqual(self.calls("iptables"), [["-F", "OUTPUT"]])

    def test_should_fill_one_new_set_from_the_list(self):
        self.assertEqual(self.start(KNOWN_HOST, "300.1.1.1").returncode, 0)
        self.assertEqual(self.calls("getent"), [["ahostsv4", KNOWN_HOST]])
        self.assertEqual(self.calls("ipset"), [
            ["destroy", "devenv-allow"],
            ["create", "devenv-allow", "hash:net"],
            ["add", "devenv-allow", KNOWN_ADDRESS],
            ["-exist", "add", "devenv-allow", "300.1.1.1"]])

    def test_should_issue_the_filter_rules_in_their_order(self):
        self.assertEqual(self.start(KNOWN_HOST, "300.1.1.1").returncode, 0)
        self.assertEqual(self.calls("iptables"), [
            ["-F", "OUTPUT"],
            ["-A", "OUTPUT", "-o", "lo", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-d", RESOLVER, "-p", "udp", "--dport", "53", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-d", RESOLVER, "-p", "tcp", "--dport", "53", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-m", "set", "--match-set", "devenv-allow", "dst", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-m", "limit", "--limit", "10/min", "-j", "LOG", "--log-prefix", "devenv-deny: "],
            ["-A", "OUTPUT", "-j", "REJECT", "--reject-with", "icmp-port-unreachable"]])

    def test_should_read_a_line_as_the_editor_of_the_owner_panel_says(self):
        """For each line: what the script hands on, to which program, and the rule of the editor that it breaks."""
        for line, value, program, fault in (
                ("shop.example.com", "shop.example.com", "getent", None),
                ("  shop.example.com\t# the shop", "shop.example.com", "getent", None),
                ("shop.example.com#the shop", "shop.example.com", "getent", None),
                ("a.example b.example", "a.exampleb.example", "getent", "space-inside"),
                ("192.0.2.7\t192.0.2.8", "192.0.2.7192.0.2.8", "ipset", "space-inside"),
                ("a\x0b.exa\x0cmple", "a.example", "getent", "hidden-character"),
                ("shop.example.com\u00a0", "shop.example.com\u00a0", "getent", "bad-name"),
                ("https://shop.example.com/a", "https://shop.example.com/a", "getent", "scheme"),
                ("*.example.com", "*.example.com", "getent", "wildcard"),
                ("2001:db8::1", "2001:db8::1", "getent", "ipv6"),
                ("0x7f000001", "0x7f000001", "getent", "numeric-name"),
                ("192.0.2.7", "192.0.2.7", "ipset", None),
                ("198.51.100.0/24 # range", "198.51.100.0/24", "ipset", None),
                ("198.51.100.7/24", "198.51.100.7/24", "ipset", "host-bits"),
                ("0.0.0.0/0", "0.0.0.0/0", "ipset", "bad-prefix"),
                ("300.1.1.1", "300.1.1.1", "ipset", "bad-address"),
                ("", "", None, None), (" \t", "", None, None), ("# shop.example.com", "", None, None),
                (" # a # b", "", None, None)):
            with self.subTest(line=line):
                (self.root / "calls").unlink(missing_ok=True)
                self.start(line)
                asked = [["getent", call[-1]] for call in self.calls("getent")]
                added = [["ipset", call[-1]] for call in self.calls("ipset") if call[:2] == ["-exist", "add"]]
                self.assertEqual(asked + added, [[program, value]] if program else [])
                self.assertEqual((allowlist.filter_value(line), allowlist.line_fault(line)), (value, fault))

    def test_should_open_port_53_only_to_the_resolvers_of_the_container(self):
        result = self.start("192.0.2.7", resolv_conf=(
            "# made by the container tool\nsearch example.com\nnameserver 192.0.2.53\n"
            "nameserver 2001:db8::53\nnameserver 198.51.100.53 # second\nnameserver 192.0.2.53\n"
            "options ndots:1\nsortlist 203.0.113.9\nnameserver 127.0.0.11"))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.dns_rules(), [
            ["-A", "OUTPUT", "-d", address, "-p", protocol, "--dport", "53", "-j", "ACCEPT"]
            for address in ("192.0.2.53", "198.51.100.53", "127.0.0.11") for protocol in ("udp", "tcp")])
        self.assertIn("devenv: DNS: 192.0.2.53 198.51.100.53 127.0.0.11\n", result.stdout)

    def test_should_leave_out_a_resolver_that_is_no_plain_ipv4_address(self):
        result = self.start("192.0.2.7", resolv_conf=(
            "nameserver 192.0.2.053\nnameserver 192.0.2\nnameserver 192.0.2.53/0\nnameserver 0.0.0.0/0\n"
            "nameserver -j\nnameserver\nnameserver 192.0.2.256\n nameserver 198.51.100.53\n"))
        self.assertEqual(result.returncode, 0)
        self.assertEqual(self.calls("iptables"), self.rules(resolvers=("198.51.100.53",)))

    def test_should_open_no_address_for_dns_without_a_resolver_and_say_so(self):
        for resolv_conf in ("", "nameserver 2001:db8::53\n"):
            with self.subTest(resolv_conf=resolv_conf):
                result = self.start("192.0.2.7", resolv_conf=resolv_conf)
                self.assertEqual((result.returncode, self.calls("iptables")), (0, self.rules(resolvers=())))
                self.assertIn("devenv: no IPv4 resolver in ", result.stderr)
                (self.root / "calls").unlink()


class ApplyTests(FirewallTestCase):
    """panel/apply-allowlist.sh in a session that has a filter with the list OLD."""

    shell = "dash" if shutil.which("dash") else "sh"
    OLD = "198.51.100.0/24"
    NEW = f"{KNOWN_HOST}\n192.0.2.7\n"
    OLD_MEMBERS, NEW_MEMBERS = ["198.51.100.0/24"], ["192.0.2.10/32", "192.0.2.7/32"]

    def setUp(self):
        super().setUp()
        self.start(self.OLD)
        self.at_start = {name: (self.root / name).read_text() for name in ("sets", "rule")}
        self.begin()

    def begin(self):
        """As after the start of the session."""
        for name in ("calls", "fault"):
            (self.root / name).unlink(missing_ok=True)
        for name, content in self.at_start.items():
            (self.root / name).write_text(content)

    def apply(self, text, *, before=(), digest=None):
        """`before` stands before the shell on the command line."""
        given = f"{digest or hashlib.sha256(text.encode()).hexdigest()}\n{text}"
        environment = {"PATH": str(self.programs), "DEVENV_APPLY_LOCK": str(self.root / "lock")}
        shell = shutil.which(self.shell)
        # A session of its own: a stand-in that kills the script kills the whole group, as docker does.
        return subprocess.run([*before, shell, "-c", APPLY.read_text()], env=environment, input=given, cwd=self.root,
                              capture_output=True, text=True, timeout=TIMEOUT_SECONDS, start_new_session=True)

    def sets(self):
        return json.loads((self.root / "sets").read_text())

    def fault(self, call, what):
        (self.root / "fault").write_text(json.dumps({"call": call, "what": what}))

    def test_should_take_the_same_entries_from_a_list_as_the_start_of_a_session(self):
        # The file that the pattern in the list would match in the directory of the script.
        (self.root / "a.example.com").touch()
        text = (f"# --- Shop ---\n{KNOWN_HOST}  # the shop\n\n \t\n  192.0.2.7\t# one\n198.51.100.0/24#range\n"
                f"192.0.2.7\na.example b.example\n192.0.2.8 192.0.2.9\n*.example.com\n300.1.1.1\n0.0.0.0/0\n"
                f"-exist\n$(touch hacked)\n`id`\nexample.invalid\nsho\x0bp.exa\x0cmple.com\r\n"
                f"203.0.113.9 # no line break")
        started = self.start(text)
        at_start = (self.sets()["devenv-allow"], self.calls("getent"), self.added())
        self.begin()
        result = self.apply(text)
        self.assertEqual(self.sets(), {"devenv-allow": at_start[0]})
        self.assertEqual((self.calls("getent"), self.added()), at_start[1:])
        lines = result.stdout.splitlines()
        self.assertIn(f"egress filter active ({lines[0].split()[1]} entries allowed)", started.stdout)
        refused, unresolved = (line.partition(": ")[2].partition(": ")[2].split()
                               for line in started.stderr.splitlines())
        self.assertEqual(sorted(lines[1:]), sorted([*(f"left {name}" for name in refused + unresolved), "end"]))

    def test_should_change_the_list_in_one_step_and_no_rule(self):
        result = self.apply(self.NEW)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "applied 2\nend\n", ""))
        self.assertEqual(self.sets(), {"devenv-allow": self.NEW_MEMBERS})
        self.assertEqual([call for call in self.calls("ipset") if "devenv-allow" in call],
                         [["list", "devenv-allow"], ["swap", "devenv-allow-next", "devenv-allow"]])
        self.assertEqual(self.calls("iptables"), [
            ["-C", "OUTPUT", "-m", "set", "--match-set", "devenv-allow", "dst", "-j", "ACCEPT"]])
        self.assertEqual(self.calls("ip6tables"), [])
        self.assertEqual((self.root / "lock").stat().st_mode & 0o077, 0)

    def test_should_keep_the_old_or_the_new_list_wherever_it_fails_or_ends(self):
        self.apply(self.NEW)
        calls = len((self.root / "calls").read_text().splitlines())
        self.assertGreater(calls, 8)
        for what in ("fail", "kill", "end"):
            for call in range(1, calls + 1):
                with self.subTest(what=what, call=call):
                    self.begin()
                    self.fault(call, what)
                    result = self.apply(self.NEW)
                    members = self.sets()["devenv-allow"]
                    if what == "fail":
                        # An address that the set does not take is left out, as at the start.
                        self.assertIn(members, (self.OLD_MEMBERS, self.NEW_MEMBERS, self.NEW_MEMBERS[:1],
                                                self.NEW_MEMBERS[1:]))
                    else:
                        self.assertIn(members, (self.OLD_MEMBERS, self.NEW_MEMBERS))
                    self.assertEqual([one for one in self.calls("iptables") if one[0] != "-C"], [])
                    if what != "kill":
                        says_applied = result.stdout.startswith("applied ")
                        self.assertEqual(says_applied, members != self.OLD_MEMBERS, result.stdout)
                        self.assertRegex(result.stdout, r"\A(applied|failed) (.|\n)*\nend\n\Z")
                        continue
                    # What it left behind does not disturb the next run.
                    (self.root / "fault").unlink()
                    self.assertEqual(self.apply(self.NEW).stdout, "applied 2\nend\n")
                    self.assertEqual(self.sets(), {"devenv-allow": self.NEW_MEMBERS})

    def test_should_keep_the_old_list_when_nothing_of_the_new_one_can_be_used(self):
        for text in ("", "# nothing\n", "example.invalid\n300.1.1.1\n"):
            with self.subTest(text=text):
                self.assertEqual(self.apply(text).stdout, "failed nothing\nend\n")
                self.assertEqual(self.sets(), {"devenv-allow": self.OLD_MEMBERS})

    def test_should_do_nothing_without_the_whole_list(self):
        whole = hashlib.sha256(self.NEW.encode()).hexdigest()
        for piece in ("", f"{KNOWN_HOST}\n", self.NEW[:-1]):
            with self.subTest(piece=piece):
                self.assertEqual(self.apply(piece, digest=whole).stdout, "failed failed\nend\n")
        self.assertEqual(self.calls("ipset"), [])

    def test_should_say_that_a_session_has_no_filter_or_is_still_starting(self):
        # At the start the set is there first, and the rule comes when it is full.
        for name in ("rule", "sets"):
            (self.root / name).unlink()
            with self.subTest(missing=name):
                self.assertEqual(self.apply(self.NEW).stdout, "failed no-filter\nend\n")
                self.assertNotIn("create", [call[0] for call in self.calls("ipset")])

    def test_should_leave_the_second_set_of_another_run_alone(self):
        sets = {**self.sets(), "devenv-allow-next": ["203.0.113.9/32"]}
        (self.root / "sets").write_text(json.dumps(sets))
        with open(self.root / "lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertEqual(self.apply(self.NEW).stdout, "failed busy\nend\n")
        self.assertEqual(self.sets(), sets)

    def test_should_say_that_it_ran_out_of_time_and_keep_the_old_list(self):
        self.fault(5, "sleep")
        # Long enough for a slow machine to come to the fifth call, which hangs.
        result = self.apply(self.NEW, before=(shutil.which("timeout"), "-k", "2", "5"))
        self.assertEqual((result.returncode, result.stdout), (124, "failed slow\nend\n"))
        self.assertEqual(self.calls("getent"), [["ahostsv4", KNOWN_HOST]])
        self.assertEqual(self.sets(), {"devenv-allow": self.OLD_MEMBERS})


@unittest.skipIf(ApplyTests.shell == "sh", "the first class has run in the only shell")
class ApplyInBashTests(ApplyTests):
    shell = "bash"


if __name__ == "__main__":
    unittest.main()
