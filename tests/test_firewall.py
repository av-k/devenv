#!/usr/bin/env python3
"""Run with python3 tests/test_firewall.py. The network filter script: no Docker, no root, no real rule.

init-firewall.sh runs as it is, with the allowlist named by DEVENV_ALLOWLIST. PATH holds one folder only, with
stand-ins for the programs that change or ask the network and links to the text tools. So a program that the script
starts by name and that is not in the folder is not found, instead of the real one running.
"""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


REPOSITORY = Path(__file__).resolve().parents[1]
FIREWALL = REPOSITORY / "init-firewall.sh"
STAND_INS = ("iptables", "ip6tables", "ipset", "getent", "ip")
TEXT_TOOLS = ("awk", "sed", "sort", "tr")
TIMEOUT_SECONDS = 20
# The one name that the stand-in for getent knows.
KNOWN_HOST, KNOWN_ADDRESS = "shop.example.com", "192.0.2.10"
REFUSED = "devenv: could not add address or range:"
NOTHING = "devenv: allowlist resolved to nothing; refusing to apply an empty filter."

# Records each call. Like ipset with a hash:net set, `add` refuses what is no address or range, a range of all
# addresses, and a repeat unless -exist stands before the command.
STAND_IN = f"""#!{sys.executable} -IS
import ipaddress, json, sys
from pathlib import Path
program, arguments = Path(sys.argv[0]), sys.argv[1:]
root = program.parent.parent
with open(root / "calls", "a") as calls:
    calls.write(json.dumps([program.name, *arguments]) + "\\n")
if program.name == "getent":
    if arguments[1] != "{KNOWN_HOST}":
        sys.exit(2)
    print("{KNOWN_ADDRESS} STREAM {KNOWN_HOST}")
repeat_is_fine = arguments[:1] == ["-exist"]
words = arguments[1:] if repeat_is_fine else arguments
if program.name == "ipset" and words[0] == "add":
    if len(words) != 3:
        sys.exit(1)
    try:
        network = ipaddress.ip_network(words[2], strict=False)
    except ValueError:
        sys.exit(1)
    if network.prefixlen == 0:
        sys.exit(1)
    member = str(network)
    members = root / "members"
    known = members.read_text().split() if members.exists() else []
    if member in known and not repeat_is_fine:
        sys.exit(1)
    members.write_text(" ".join(known + [member]))
"""


class FirewallTests(unittest.TestCase):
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

    def start(self, *lines):
        allowlist = self.root / "allowlist.txt"
        allowlist.write_text("".join(f"{line}\n" for line in lines))
        return subprocess.run([FIREWALL], env={"PATH": str(self.programs), "DEVENV_ALLOWLIST": str(allowlist)},
                              stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)

    def calls(self, program):
        """The arguments of each call of one stand-in, in order."""
        recorded = self.root / "calls"
        lines = recorded.read_text().splitlines() if recorded.exists() else []
        return [call[1:] for call in map(json.loads, lines) if call[0] == program]

    def added(self):
        """The entries that the script gave to `ipset add`."""
        return [call[-1] for call in self.calls("ipset") if "add" in call[:2]]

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
            ["-A", "OUTPUT", "-p", "udp", "--dport", "53", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-p", "tcp", "--dport", "53", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-m", "conntrack", "--ctstate", "ESTABLISHED,RELATED", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-m", "set", "--match-set", "devenv-allow", "dst", "-j", "ACCEPT"],
            ["-A", "OUTPUT", "-m", "limit", "--limit", "10/min", "-j", "LOG", "--log-prefix", "devenv-deny: "],
            ["-A", "OUTPUT", "-j", "REJECT", "--reject-with", "icmp-port-unreachable"]])


if __name__ == "__main__":
    unittest.main()
