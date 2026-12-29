#!/usr/bin/env python3
"""Run with python3 tests/test_panel_page_behaviour.py. What the panel's page does in a browser: its scripts, unchanged,
run in node on a small stand-in for the DOM, in tests/page/. One node process runs all cases there, and each case is
one test here. Without node on PATH the tests are skipped."""

import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import unittest

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel.server import STATIC_FOLDER, PageFiles  # noqa: E402
from devenv_panel.units import UNITS  # noqa: E402

NODE = shutil.which("node")
RUNNER = REPOSITORY / "tests" / "page" / "run.js"
# All cases together take a few seconds, more on a busy machine. Only a page that never stops gets here.
NODE_SECONDS = 60


def run_node(*arguments, stdin=b""):
    return subprocess.run([NODE, str(RUNNER), *arguments], input=stdin, capture_output=True, timeout=NODE_SECONDS)


def case_names():
    result = run_node("--list")
    if result.returncode:
        raise RuntimeError(f"the cases of the page cannot be listed:\n{result.stderr.decode(errors='replace')}")
    return json.loads(result.stdout)


@unittest.skipUnless(NODE, "node is not on PATH, so the page's scripts cannot run")
class PageBehaviourTest(unittest.TestCase):
    """The tests of the cases are added below."""

    @classmethod
    def setUpClass(cls):
        # index.html as the server sends it: it names the scripts of the page in their order, the units' too.
        page = PageFiles(STATIC_FOLDER, UNITS, "en").read("/")[1]
        result = run_node(stdin=page)
        lines = result.stdout.decode(errors="replace").splitlines()
        cls.failures = {line["name"]: line["failure"] for line in map(json.loads, lines)}
        cls.exit_code = result.returncode
        cls.errors = result.stderr.decode(errors="replace")

    def check_case(self, name):
        self.assertIn(name, self.failures, f"node ended before this case:\n{self.errors}")
        if self.failures[name] is not None:
            self.fail(f"{name}\n{self.failures[name]}")

    def test_should_have_cases(self):
        self.assertEqual(sorted(self.failures), sorted(case_names()), self.errors)

    def test_should_end_node_without_an_error(self):
        # An error that comes after the last case has no case to name it: only the end of node tells it.
        self.assertEqual(self.exit_code, 0, self.errors)


def add_case(name):
    method_name = "test_" + re.sub(r"\W+", "_", name).strip("_")
    if not name.startswith("should ") or hasattr(PageBehaviourTest, method_name):
        raise RuntimeError(f"a case needs a name of its own that starts with 'should ': {name}")
    setattr(PageBehaviourTest, method_name, lambda self: self.check_case(name))


if NODE:
    for case_name in case_names():
        add_case(case_name)


if __name__ == "__main__":
    unittest.main()
