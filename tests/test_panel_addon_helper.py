#!/usr/bin/env python3
"""Run with python3 tests/test_panel_addon_helper.py. The panel-addon command as a tool in a session runs it, against a
panel folder in a temporary folder; no image is needed."""

import datetime
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import cards, reports  # noqa: E402

PANEL_ADDON = REPOSITORY / "panel" / "panel-addon"
# A command that opens a FIFO to read waits for ever.
PROCESS_TIMEOUT_SECONDS = 15

ON, OFF, UNSET = ("on\n", 0), ("off\n", 1), ("unset\n", 2)
CANNOT_TELL = ("", 3)
WRONG_ARGUMENTS = 2
NO_PANEL = 3
BAD_IDS = ("", "Tool", "a_b", "a/b", "../a", "a" * 41, "tool\n", "tool.json")


class HelperTestCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.panel = self.root / "panel"
        self.status = self.panel / "requests" / "status"
        for path in (self.status, self.panel / "answers", self.panel / "settings"):
            path.mkdir(parents=True)
        self.settings = self.panel / "settings" / "addons.json"
        self.capabilities = self.panel / "settings" / "capabilities.json"
        self.capabilities.write_text('{"format": 1, "card_keys": ["agent"], "addons": ["switch", "status"]}')

    def run_helper(self, *arguments, panel=None):
        return subprocess.run([sys.executable, "-I", str(PANEL_ADDON), *arguments, "--panel-dir",
                               str(panel or self.panel)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL, text=True, encoding="utf-8", timeout=PROCESS_TIMEOUT_SECONDS)

    def assert_one_line(self, text):
        self.assertRegex(text, r"\Apanel-addon: [^\n]+\n\Z")


class SwitchTest(HelperTestCase):
    def switch(self, addon_id="tool", **options):
        done = self.run_helper("switch", addon_id, **options)
        if done.returncode == NO_PANEL:
            self.assert_one_line(done.stderr)
        else:
            self.assertEqual(done.stderr, "")
        return done.stdout, done.returncode

    def store(self, switches):
        self.settings.write_text(json.dumps({"format": 1, "switches": switches, "described": {"tool": "0" * 64}}))

    def test_should_say_on_off_or_unset(self):
        self.store({"inbox": False, "tool": True, "other": False})
        self.assertEqual([self.switch(addon_id) for addon_id in ("tool", "other", "inbox", "new")],
                         [ON, OFF, OFF, UNSET])

    def test_should_say_unset_without_a_settings_file_or_without_switches(self):
        without_a_file = self.switch()
        self.settings.write_text('{"format": 1}')
        self.assertEqual((without_a_file, self.switch()), (UNSET, UNSET))

    def test_should_not_need_a_panel_that_takes_reports(self):
        self.capabilities.unlink()
        self.store({"tool": False})
        self.assertEqual(self.switch(), OFF)

    def test_should_end_with_3_without_a_panel(self):
        self.assertEqual(self.switch(panel=self.root / "none"), CANNOT_TELL)

    def test_should_end_with_3_when_one_mount_is_missing(self):
        (self.panel / "answers").rmdir()
        self.assertEqual(self.switch(), CANNOT_TELL)

    def test_should_end_with_3_when_the_settings_say_nothing_that_can_be_used(self):
        for content in ("", "{", "[]", '{"switches": ["tool"]}', '{"switches": {"tool": 0}}',
                        '{"switches": {"tool": null}}', '{"switches": {"tool": "off"}}', " " * 70000):
            with self.subTest(content=content[:40]):
                self.settings.write_text(content)
                self.assertEqual(self.switch(), CANNOT_TELL)

    def test_should_end_with_3_when_the_settings_file_is_a_fifo_or_a_folder(self):
        for make in (os.mkfifo, os.mkdir):
            make(self.settings)
            self.assertEqual(self.switch(), CANNOT_TELL)
            if self.settings.is_dir():
                self.settings.rmdir()
            else:
                self.settings.unlink()

    def test_should_end_with_3_when_the_settings_file_is_a_link(self):
        self.store({"tool": False})
        self.settings.rename(self.root / "elsewhere.json")
        for target in ("elsewhere.json", "nowhere.json"):
            with self.subTest(target=target):
                self.settings.symlink_to(self.root / target)
                self.assertEqual(self.switch(), CANNOT_TELL)
                self.settings.unlink()

    def test_should_end_with_3_for_an_id_that_breaks_the_rule(self):
        self.store({addon_id: False for addon_id in BAD_IDS})
        for addon_id in BAD_IDS:
            with self.subTest(addon_id=addon_id):
                self.assertEqual(self.switch(addon_id), CANNOT_TELL)

    def test_should_end_with_3_for_a_command_line_that_it_cannot_read(self):
        """With 2 of argparse it would say "unset"."""
        for arguments in ((), ("tool", "other"), ("tool", "--now"), ("-a",)):
            with self.subTest(arguments=arguments):
                done = self.run_helper("switch", *arguments)
                self.assertEqual((done.stdout, done.returncode), CANNOT_TELL)


class ReportTest(HelperTestCase):
    def report(self, *arguments, code, **options):
        """Returns stderr."""
        done = self.run_helper("report", *arguments, **options)
        self.assertEqual((done.returncode, done.stdout), (code, ""), done.stderr)
        return done.stderr

    def assert_not_reported(self, *arguments, code=NO_PANEL):
        self.assert_one_line(self.report(*(arguments or ("tool", "ok")), code=code))
        self.assertEqual(self.files(), [])

    def files(self):
        return sorted(path.name for path in self.status.iterdir())

    def test_should_write_a_file_that_the_panel_takes(self):
        before = datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)
        for state in reports.STATES:
            with self.subTest(state=state):
                self.assertEqual(self.report("tool", state, " 12 Prüfungen \U0001f600 ", code=0), "")
                data, errors = cards.parse_json_object((self.status / "tool.json").read_bytes())
                self.assertEqual(errors, [])
                self.assertEqual((data["format"], sorted(data)), (1, ["format", "reported", "state", "summary"]))
                report, errors = reports.validate(data)
                self.assertEqual((errors, report["state"], report["summary"]), ([], state, "12 Prüfungen \U0001f600"))
                reported = datetime.datetime.strptime(report["reported"], cards.TIME_FORMAT)
                self.assertLess(abs(reported.replace(tzinfo=datetime.timezone.utc) - before),
                                datetime.timedelta(minutes=1))

    def test_should_leave_one_file_for_an_id_and_no_temporary_one(self):
        for arguments in (("tool", "running"), ("tool", "ok", "done"), ("other", "warn")):
            self.report(*arguments, code=0)
        self.assertEqual(self.files(), ["other.json", "tool.json"])
        self.assertEqual(json.loads((self.status / "tool.json").read_bytes())["state"], "ok")

    def test_should_replace_a_link_or_a_fifo_and_write_through_neither(self):
        outside = self.root / "outside"
        outside.write_text("stays")
        (self.status / "tool.json").symlink_to(outside)
        os.mkfifo(self.status / "other.json")
        for addon_id in ("tool", "other"):
            self.report(addon_id, "ok", code=0)
            self.assertFalse((self.status / f"{addon_id}.json").is_symlink())
            self.assertTrue((self.status / f"{addon_id}.json").is_file())
        self.assertEqual(outside.read_text(), "stays")

    def test_should_take_the_longest_summary(self):
        self.report("tool", "ok", "\U0001f600" * 200, code=0)
        self.assertLessEqual((self.status / "tool.json").stat().st_size, reports.MAX_FILE_BYTES)

    def test_should_refuse_a_summary_that_breaks_a_rule(self):
        for summary in ("a\nb", "a\x1b[31m", "a\u202eb", "x" * 201):
            with self.subTest(summary=summary):
                self.assert_not_reported("tool", "ok", summary, code=WRONG_ARGUMENTS)

    def test_should_refuse_an_id_that_breaks_the_rule(self):
        for addon_id in BAD_IDS:
            with self.subTest(addon_id=addon_id):
                self.assert_not_reported(addon_id, "ok", code=WRONG_ARGUMENTS)

    def test_should_refuse_a_command_line_that_it_cannot_read(self):
        for arguments in ((), ("tool",), ("tool", "good"), ("tool", "ok", "12", "checks"), ("tool", "ok", "--now")):
            with self.subTest(arguments=arguments):
                self.report(*arguments, code=WRONG_ARGUMENTS)
                self.assertEqual(self.files(), [])

    def test_should_end_with_3_without_a_panel(self):
        self.assert_one_line(self.report("tool", "ok", code=NO_PANEL, panel=self.root / "none"))
        self.assertFalse((self.root / "none").exists())

    def test_should_end_with_3_when_the_panel_does_not_name_status(self):
        for content in ("{", '{"format": 1, "card_keys": ["agent"]}', '{"format": 1, "addons": ["switch"]}',
                        '{"format": 1, "addons": "status"}', '{"format": 1, "addons": {"status": 1}}',
                        '{"format": 2, "addons": ["status"]}', '{"addons": ["status"]}'):
            with self.subTest(content=content):
                self.capabilities.write_text(content)
                self.assert_not_reported()

    def test_should_end_with_3_when_the_capabilities_are_missing_or_a_fifo_or_a_link(self):
        self.capabilities.rename(self.root / "elsewhere.json")
        self.assert_not_reported()
        os.mkfifo(self.capabilities)
        self.assert_not_reported()
        self.capabilities.unlink()
        self.capabilities.symlink_to(self.root / "elsewhere.json")
        self.assert_not_reported()

    def test_should_end_with_3_and_make_no_folder_for_a_session_of_an_older_launcher(self):
        self.status.rmdir()
        self.report("tool", "ok", code=NO_PANEL)
        self.assertFalse(self.status.exists())

    def test_should_end_with_3_when_the_folder_is_a_link(self):
        self.status.rename(self.root / "elsewhere")
        self.status.symlink_to(self.root / "elsewhere")
        self.assert_not_reported()

    def test_should_end_with_1_and_leave_no_temporary_file_when_it_cannot_write(self):
        (self.status / "tool.json").mkdir()
        self.assert_one_line(self.report("tool", "ok", code=1))
        self.assertEqual(self.files(), ["tool.json"])


class ImageTest(unittest.TestCase):
    """What can be checked of the image without a build."""

    def setUp(self):
        text = (REPOSITORY / "Dockerfile").read_text(encoding="utf-8").replace("\\\n", " ")
        copies = [[word for word in line.split()[1:] if not word.startswith("--")]
                  for line in text.split("\n") if line.startswith("COPY ")]
        self.places = {source: target + Path(source).name if target.endswith("/") else target
                       for *sources, target in copies for source in sources}

    def test_should_send_every_file_that_the_image_copies_to_the_build(self):
        lines = (REPOSITORY / ".dockerignore").read_text(encoding="utf-8").split("\n")
        self.assertEqual(sorted(self.places), sorted(line[1:] for line in lines if line.startswith("!")))

    def test_should_copy_the_programs_and_their_modules_to_where_they_are_looked_for(self):
        self.assertEqual({source: place for source, place in self.places.items() if source.startswith("panel/")}, {
            "panel/owner-ask": "/opt/devenv/bin/owner-ask",
            "panel/panel-addon": "/opt/devenv/bin/panel-addon",
            **{f"panel/devenv_panel/{name}.py": f"/opt/devenv/lib/devenv_panel/{name}.py"
               for name in ("__init__", "cards", "reports", "session_side")}})

    def test_should_run_both_programs_with_only_the_modules_that_the_image_has(self):
        with tempfile.TemporaryDirectory() as folder:
            for source, place in self.places.items():
                if source.startswith("panel/"):
                    copy = Path(folder + place)
                    copy.parent.mkdir(parents=True, exist_ok=True)
                    # The programs name their library by its full path in the image.
                    copy.write_text((REPOSITORY / source).read_text(encoding="utf-8")
                                    .replace('"/opt/devenv/lib"', repr(f"{folder}/opt/devenv/lib")), encoding="utf-8")
            for command in (("owner-ask", "status"), ("panel-addon", "switch", "inbox")):
                done = subprocess.run([sys.executable, "-I", f"{folder}/opt/devenv/bin/{command[0]}", *command[1:],
                                       "--panel-dir", f"{folder}/none"], stdout=subprocess.PIPE,
                                      stderr=subprocess.PIPE, text=True, timeout=PROCESS_TIMEOUT_SECONDS)
                self.assertEqual(done.returncode, NO_PANEL, done.stderr)


class CommandTest(HelperTestCase):
    def test_should_refuse_another_command(self):
        for arguments in ((), ("status",), ("swi", "tool")):
            with self.subTest(arguments=arguments):
                self.assertEqual(self.run_helper(*arguments).returncode, WRONG_ARGUMENTS)


if __name__ == "__main__":
    unittest.main()
