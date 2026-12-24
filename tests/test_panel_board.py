"""Tests of the Conveyor reader, `panel/devenv_panel/board.py`. Run: python3 tests/test_panel_board.py"""

import datetime
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.dont_write_bytecode = True
TESTS = Path(__file__).resolve().parent
sys.path.insert(0, str(TESTS.parent / "panel"))

from devenv_panel import board, safe_read  # noqa: E402

FIXTURES = TESTS / "fixtures" / "panel" / "board"
NOW = datetime.datetime(2026, 12, 24, 12, 30, tzinfo=datetime.timezone.utc)
ITEM_KEYS = ["kind", "ticket", "file", "title", "state", "waiting", "next", "evidence"]


def status(state="working", waiting="agent: the build", next_step="Build it."):
    return (f"# T\n\n> **Status (2026-12-24)**\n>\n> - **State.** {state}\n"
            f"> - **Waiting for.** {waiting}\n> - **Next.** {next_step}\n")


def work(*rows):
    return "\n## Work\n\n| Item | State | Next | Evidence |\n| --- | --- | --- | --- |\n" + "\n".join(rows) + "\n"


class BoardTestCase(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.docs = self.root / "workspace" / "docs"
        self.docs.mkdir(parents=True)
        self.workspace = safe_read.open_folder(str(self.docs.parent))
        self.addCleanup(os.close, self.workspace)
        self.board = board.Board()

    def ticket(self, name, text):
        (self.docs / name).mkdir(exist_ok=True)
        (self.docs / name / "CONTEXT.md").write_text(text, encoding="utf-8")
        return self.docs / name / "CONTEXT.md"

    def fixture(self, name):
        shutil.copytree(FIXTURES / name, self.docs / name)

    def read(self, seconds_later=0):
        return self.board.read(self.workspace, NOW + datetime.timedelta(seconds=seconds_later))

    def station(self, station_id, value=None):
        stations = (value or self.read())["stations"]
        return next(station for station in stations if station["id"] == station_id)

    def titles(self, station_id):
        return [item["title"] for item in self.station(station_id)["items"]]

    def placed(self):
        """Every item as (station, kind, title)."""
        found = []
        for station in self.read()["stations"]:
            items = station["items"] + [item for group in station.get("groups", []) for item in group["items"]]
            found += [(station["id"], item["kind"], item["title"]) for item in items]
        return found


class Shape(BoardTestCase):
    def test_should_give_the_six_stations_in_order(self):
        ids = [station["id"] for station in self.read()["stations"]]
        self.assertEqual(ids, ["plan", "review", "checks", "owner", "pr-ci", "done"])

    def test_should_give_the_time_of_the_read(self):
        self.assertEqual(self.read()["read_at"], "2026-12-24T12:30:00Z")

    def test_should_give_these_keys(self):
        self.assertEqual(list(self.read()), ["read_at", "tickets_total", "tickets_without_state", "left_out",
                                             "stations"])

    def test_should_give_groups_for_done_only(self):
        self.assertEqual([station["id"] for station in self.read()["stations"] if "groups" in station], ["done"])

    def test_should_give_the_item_keys_of_the_state_object(self):
        self.ticket("a", status())
        self.assertEqual(list(self.station("plan")["items"][0]), ITEM_KEYS)

    def test_should_give_the_board_through_read_board(self):
        self.ticket("a", status())
        self.assertEqual(board.read_board(self.workspace, NOW)["tickets_total"], 1)


class Tickets(BoardTestCase):
    def test_should_give_one_ticket_item_without_a_work_table(self):
        self.fixture("no-work")
        self.assertEqual(self.station("plan")["items"], [{
            "kind": "ticket", "ticket": "no-work", "file": "docs/no-work/CONTEXT.md", "title": "no-work",
            "state": "blocked", "waiting": "host", "next": "The owner runs the integration tests.",
            "evidence": ""}])

    def test_should_put_each_state_word_in_its_station(self):
        stations = {"ready": "plan", "working": "plan", "blocked": "plan", "review": "review",
                    "verifying": "checks", "done": "done"}
        for state, station in stations.items():
            with self.subTest(state=state):
                self.board = board.Board()
                self.ticket("a", status(state=f"**{state.title()}**, {'x' * len(state)}"))
                self.assertEqual(self.placed(), [(station, "ticket", "a")])

    def test_should_count_a_ticket_without_state_and_give_nothing(self):
        self.fixture("no-state")
        value = self.read()
        self.assertEqual((value["tickets_total"], value["tickets_without_state"], self.placed()), (1, 1, []))

    def test_should_count_an_unknown_state_word_as_without_state(self):
        self.ticket("a", status(state="almost there", waiting="owner: x"))
        self.assertEqual((self.read()["tickets_without_state"], self.placed()), (1, []))

    def test_should_count_a_heading_form_block_as_without_state(self):
        self.ticket("a", "## Status\n\n- **State.** working\n\n" + status())
        self.assertEqual(self.read()["tickets_without_state"], 1)

    def test_should_ignore_a_status_block_inside_a_code_fence(self):
        self.fixture("fake-in-fence")
        self.assertEqual(self.placed(), [("review", "ticket", "fake-in-fence")])

    def test_should_ignore_a_work_heading_inside_a_code_fence(self):
        self.ticket("a", status() + "\n```\n## Work\n\n| Item | State |\n| --- | --- |\n| fake | done |\n```\n"
                    + work("| real | review | | |"))
        self.assertEqual(self.placed(), [("review", "row", "real")])

    def test_should_ignore_a_bullet_inside_a_fence_of_the_block(self):
        self.ticket("a", "> **Status**\n>\n> ```\n> - **State.** done\n> ```\n> - **State.** review\n")
        self.assertEqual(self.placed(), [("review", "ticket", "a")])

    def test_should_read_a_file_with_windows_line_ends_and_a_byte_order_mark(self):
        path = self.ticket("a", "")
        path.write_bytes(b"\xef\xbb\xbf" + status().replace("\n", "\r\n").encode())
        self.assertEqual(self.placed(), [("plan", "ticket", "a")])

    def test_should_read_bytes_that_are_not_utf_8(self):
        path = self.ticket("a", "")
        path.write_bytes(status(next_step="").encode() + b"> more \xff\n")
        self.assertEqual(self.station("plan")["items"][0]["next"], "more \ufffd")


class WorkTable(BoardTestCase):
    def test_should_place_each_row_by_its_own_state(self):
        self.fixture("work-table")
        self.assertEqual([(station, title) for station, kind, title in self.placed() if kind == "row"], [
            ("plan", "2. Build"), ("plan", "5. Hook"), ("plan", "6. Fetch"), ("review", "3. Review"),
            ("checks", "4. Checks"), ("done", "1. Plan")])

    def test_should_give_the_cells_of_a_row(self):
        self.fixture("work-table")
        self.assertEqual(self.station("plan")["items"][0], {
            "kind": "row", "ticket": "work-table", "file": "docs/work-table/CONTEXT.md", "title": "2. Build",
            "state": "working", "waiting": "", "next": "Wave 2", "evidence": "69 tests"})

    def test_should_give_the_folder_name_to_a_row_without_an_item(self):
        self.ticket("a", status() + work("| | ready | | |"))
        self.assertEqual(self.titles("plan"), ["a"])

    def test_should_fall_back_to_the_ticket_when_a_row_has_no_leading_bar(self):
        self.fixture("row-without-bar")
        self.assertEqual(self.placed(), [("plan", "ticket", "row-without-bar")])

    def test_should_fall_back_to_the_ticket_when_the_table_has_no_state_column(self):
        self.ticket("a", status() + "\n## Work\n\n| Item | Next |\n| --- | --- |\n| one | two |\n")
        self.assertEqual(self.placed(), [("plan", "ticket", "a")])

    def test_should_fall_back_to_the_ticket_when_the_table_has_no_rows(self):
        self.ticket("a", status() + work("| | | | |"))
        self.assertEqual(self.placed(), [("plan", "ticket", "a")])

    def test_should_take_at_most_a_hundred_rows_of_a_ticket(self):
        self.ticket("a", status() + work(*["| one | ready | | |"] * 101))
        self.assertEqual(len(self.titles("plan")), 100)

    def test_should_end_on_a_long_line_of_dashes_under_a_header(self):
        self.ticket("a", status() + "\n## Work\n\n| Item | State |\n|" + "-" * 500_000 + "x\n")
        self.assertEqual(self.placed(), [("plan", "ticket", "a")])


class Waiting(BoardTestCase):
    def test_should_add_a_card_in_owner_with_the_text_of_the_bullet(self):
        self.fixture("work-table")
        self.assertEqual(self.station("owner")["items"], [{
            "kind": "waiting", "ticket": "work-table", "file": "docs/work-table/CONTEXT.md",
            "title": "work-table", "state": "working", "waiting": "owner",
            "next": "owner: the answer about the old click prices", "evidence": ""}])

    def test_should_add_a_card_in_pr_and_ci(self):
        self.ticket("a", status(state="review", waiting="CI, the build of PR 1"))
        self.assertEqual(self.placed(), [("review", "ticket", "a"), ("pr-ci", "waiting", "a")])


class Done(BoardTestCase):
    def test_should_group_done_items_by_ticket(self):
        self.ticket("b", status(state="done", waiting="none"))
        self.ticket("a", status() + work("| one | done | | |", "| two | done | | |"))
        done = self.station("done")
        self.assertEqual(
            (done["items"], [(g["ticket"], g["file"], g["count"], len(g["items"])) for g in done["groups"]]),
            ([], [("a", "docs/a/CONTEXT.md", 2, 2), ("b", "docs/b/CONTEXT.md", 1, 1)]))


class Order(BoardTestCase):
    def test_should_order_by_folder_name_then_by_row(self):
        self.ticket("b", status() + work("| b1 | ready | | |"))
        self.ticket("a", status() + work("| a2 | ready | | |", "| a1 | working | | |"))
        self.assertEqual(self.titles("plan"), ["a2", "a1", "b1"])


class Texts(BoardTestCase):
    def test_should_cut_a_text_at_400_characters(self):
        self.ticket("a", status() + work(f"| {'t' * 401} | ready | | |"))
        self.assertEqual(self.titles("plan"), ["t" * 400])

    def test_should_remove_control_characters_and_direction_marks(self):
        self.ticket("a", status() + work("| a\x00b\x1bc\u202ed\u2066e | ready | f\tg | |"))
        item = self.station("plan")["items"][0]
        self.assertEqual((item["title"], item["next"]), ("abcde", "f g"))

    def test_should_keep_markdown_as_it_stands(self):
        self.ticket("a", status() + work("| **x** [y](z.md) <img> | ready | | |"))
        self.assertEqual(self.titles("plan"), ["**x** [y](z.md) <img>"])

    def test_should_clean_the_name_of_a_folder(self):
        self.ticket("a\nb\u202e", status())
        item = self.station("plan")["items"][0]
        self.assertEqual((item["ticket"], item["file"]), ("a b", "docs/a b/CONTEXT.md"))

    def test_should_give_a_folder_name_that_is_not_utf_8_as_text_that_can_be_written(self):
        os.mkdir(os.fsencode(self.docs) + b"/a\xff")
        Path(os.fsdecode(os.fsencode(self.docs) + b"/a\xff"), "CONTEXT.md").write_text(status())
        self.station("plan")["items"][0]["ticket"].encode("utf-8")


class RefusedFiles(BoardTestCase):
    def assert_not_a_ticket(self):
        value = self.read()
        self.assertEqual((value["tickets_total"], value["tickets_without_state"], self.placed()), (0, 0, []))

    def outside(self, name="other.md"):
        path = self.root / name
        path.write_text(status(), encoding="utf-8")
        return path

    def test_should_give_an_empty_board_without_docs(self):
        self.docs.rmdir()
        self.assert_not_a_ticket()

    def test_should_give_an_empty_board_when_docs_is_a_link(self):
        self.ticket("a", status())
        self.docs.rename(self.root / "elsewhere")
        self.docs.symlink_to(self.root / "elsewhere")
        self.assert_not_a_ticket()

    def test_should_pass_over_a_ticket_folder_that_is_a_link(self):
        (self.root / "elsewhere").mkdir()
        (self.root / "elsewhere" / "CONTEXT.md").write_text(status())
        (self.docs / "a").symlink_to(self.root / "elsewhere")
        self.assert_not_a_ticket()

    def test_should_pass_over_a_context_that_is_a_link(self):
        (self.docs / "a").mkdir()
        (self.docs / "a" / "CONTEXT.md").symlink_to(self.outside())
        self.assert_not_a_ticket()

    def test_should_pass_over_a_context_that_is_a_fifo(self):
        (self.docs / "a").mkdir()
        os.mkfifo(self.docs / "a" / "CONTEXT.md")
        self.assert_not_a_ticket()

    def test_should_pass_over_a_context_with_a_second_hard_link(self):
        (self.docs / "a").mkdir()
        os.link(self.outside(), self.docs / "a" / "CONTEXT.md")
        self.assert_not_a_ticket()

    def test_should_pass_over_a_context_over_one_mib(self):
        self.ticket("a", status() + "x" * (1024 * 1024))
        self.assert_not_a_ticket()

    def test_should_pass_over_a_folder_whose_name_starts_with_a_dot(self):
        self.ticket(".hidden", status())
        self.assert_not_a_ticket()

    def test_should_pass_over_a_file_in_docs_and_a_folder_without_context(self):
        (self.docs / "README.md").write_text(status())
        (self.docs / "empty").mkdir()
        self.assert_not_a_ticket()

    def test_should_read_at_most_400_ticket_files(self):
        for number in range(401):
            self.ticket(f"t{number:03}", status())
        self.assertEqual(self.read()["tickets_total"], 400)


class Cache(BoardTestCase):
    def reads(self):
        patch = mock.patch.object(safe_read, "read_file", wraps=safe_read.read_file)
        self.addCleanup(patch.stop)
        return patch.start()

    def test_should_not_read_an_unchanged_file_again(self):
        self.ticket("a", status())
        reads = self.reads()
        self.read()
        self.read(seconds_later=10)
        self.assertEqual(reads.call_count, 1)

    def test_should_read_a_file_of_another_size_again(self):
        path = self.ticket("a", status())
        self.read()
        before = path.stat()
        path.write_text(status(state="review"))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        self.assertEqual(self.placed(), [("review", "ticket", "a")])

    def test_should_read_a_file_with_another_time_again(self):
        path = self.ticket("a", status(state="working"))
        self.read()
        before = path.stat()
        path.write_text(status(state="blocked"))
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 1_000_000_000))
        reads = self.reads()
        self.read()
        self.assertEqual(reads.call_count, 1)

    def test_should_read_a_replaced_file_of_the_same_time_and_size_again(self):
        path = self.ticket("a", status(state="working"))
        self.read()
        before = path.stat()
        replacement = path.with_name("replacement")
        replacement.write_text(status(state="blocked"), encoding="utf-8")
        os.utime(replacement, ns=(before.st_atime_ns, before.st_mtime_ns))
        os.replace(replacement, path)
        self.assertEqual(self.station("plan")["items"][0]["state"], "blocked")

    def test_should_not_list_the_folders_again_within_five_seconds(self):
        self.ticket("a", status())
        self.read()
        self.ticket("b", status())
        self.assertEqual(self.read(seconds_later=4)["tickets_total"], 1)

    def test_should_list_the_folders_again_after_five_seconds(self):
        self.ticket("a", status())
        self.read()
        self.ticket("b", status())
        self.assertEqual(self.read(seconds_later=5)["tickets_total"], 2)

    def test_should_drop_a_ticket_that_is_gone_at_once(self):
        path = self.ticket("a", status())
        self.read()
        path.unlink()
        self.assertEqual(self.read(seconds_later=1)["tickets_total"], 0)

    def test_should_not_let_a_caller_change_what_is_kept(self):
        self.ticket("a", status())
        self.station("plan")["items"][0]["title"] = "changed"
        self.assertEqual(self.titles("plan"), ["a"])


class SizeBound(BoardTestCase):
    """The items of one answer have a bound; the test makes it small."""

    def rows(self, state, count):
        return work(*(f"| {state} {number} | {state} | n | e |" for number in range(count)))

    def bound_for(self, items):
        """The size of the first `items` items of ticket `a`, so that exactly these fit."""
        whole = self.read()
        done_items = [item for group in self.station("done", whole)["groups"] for item in group["items"]]
        taken = (self.station("plan", whole)["items"] + done_items)[:items]
        head = {"ticket": "a", "file": "docs/a/CONTEXT.md", "count": 0, "items": []}
        done = any(item["state"] == "done" for item in taken)
        return sum(len(json.dumps(item)) for item in taken) + (len(json.dumps(head)) if done else 0)

    def test_should_leave_nothing_out_of_a_small_board(self):
        self.ticket("a", status() + self.rows("working", 3))
        self.assertEqual(self.read()["left_out"], 0)

    def test_should_count_the_items_over_the_bound_and_send_the_first_ones(self):
        self.ticket("a", status() + self.rows("working", 5))
        with mock.patch.object(board, "MOST_BOARD_BYTES", self.bound_for(3)):
            value = self.read()
        self.assertEqual(value["left_out"], 2)
        self.assertEqual([item["title"] for item in self.station("plan", value)["items"]],
                         ["working 0", "working 1", "working 2"])

    def test_should_take_no_item_after_the_first_one_that_does_not_fit(self):
        self.ticket("a", status() + work("| " + "long " * 60 + "| working | n | e |", "| b | working | n | e |"))
        with mock.patch.object(board, "MOST_BOARD_BYTES", 200):
            value = self.read()
        self.assertEqual((value["left_out"], self.station("plan", value)["items"]), (2, []))

    def test_should_count_the_head_of_a_done_group_in_the_bound(self):
        self.ticket("a", status() + work("| w | working | n | e |", "| d 0 | done | n | e |", "| d 1 | done | n | e |"))
        with mock.patch.object(board, "MOST_BOARD_BYTES", self.bound_for(2) - 1):
            value = self.read()
        self.assertEqual((value["left_out"], self.station("done", value)["groups"]), (2, []))

    def test_should_give_a_done_group_the_count_of_its_sent_items(self):
        self.ticket("a", status() + work("| w | working | n | e |", "| d 0 | done | n | e |", "| d 1 | done | n | e |"))
        with mock.patch.object(board, "MOST_BOARD_BYTES", self.bound_for(2)):
            group = self.station("done", self.read())["groups"][0]
        self.assertEqual((group["count"], [item["title"] for item in group["items"]]), (1, ["d 0"]))

    def test_should_send_a_full_board_within_four_thirds_of_its_bound(self):
        """The panel drops a board over 512 KiB, four thirds of the reader's 384 KiB: frames and commas must fit in."""
        for name in "abcdef":
            self.ticket(name, status() + self.rows("working", 20) + self.rows("done", 20))
        bound = 4000
        with mock.patch.object(board, "MOST_BOARD_BYTES", bound):
            value = self.read()
        self.assertGreater(value["left_out"], 0)
        self.assertLess(len(json.dumps(value)), bound * 4 // 3)


if __name__ == "__main__":
    unittest.main()
