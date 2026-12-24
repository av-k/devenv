#!/usr/bin/env python3
"""Run with python3 tests/test_panel_cards.py. The formats of the owner panel, against the example files in
tests/fixtures/panel/."""

import datetime
import hashlib
import json
from pathlib import Path
import sys
import unicodedata
import unittest

REPOSITORY = Path(__file__).resolve().parent.parent
EXAMPLES = REPOSITORY / "tests" / "fixtures" / "panel"

sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import cards, reports  # noqa: E402

BAD_TIME = "must be a UTC time like"
BAD_SCRIPT = "script: must be a relative path"
BAD_NUMBER = "recommended: must be a whole number"
BAD_CHARACTER = "holds a control character or a direction mark"

# Each file breaks one rule, so it gives one error: the one that starts like this.
INVALID_CARDS = {
    "not-utf8": "the file: not JSON in UTF-8",
    "broken-json": "the file: not JSON in UTF-8",
    "two-objects": "the file: not JSON in UTF-8",
    "not-an-object": "the file: must be one JSON object",
    "not-a-json-number": "the file: not JSON in UTF-8",
    "number-not-finite": "the file: not JSON in UTF-8",
    "too-large": "the file: larger than 65536 bytes",
    "too-deep": "the file: nested deeper than",
    "key-twice": "kind: the key stands twice",
    "option-key-twice": "label: the key stands twice",
    "unknown-key": "colour: not a key",
    "format-2": "format: must be the number 1",
    "format-boolean": "format: must be the number 1",
    "id-pattern": "id: must look like",
    "created-pattern": "created: " + BAD_TIME,
    "created-no-such-day": "created: " + BAD_TIME,
    "kind-unknown": "kind: must be one of",
    "missing-title": "title: is missing",
    "missing-wake": "wake: is missing",
    "blocking-not-boolean": "blocking: must be true or false",
    "wake-unknown": "wake: must be one of",
    "title-number": "title: must be a text",
    "title-empty": "title: must be 1 to 120",
    "title-too-long": "title: must be 1 to 120",
    "title-line-feed": "title: " + BAD_CHARACTER,
    "title-direction-mark": "title: " + BAD_CHARACTER,
    "title-isolate-mark": "title: " + BAD_CHARACTER,
    "title-half-surrogate": "title: " + BAD_CHARACTER,
    "question-too-long": "question: must be 1 to 2000",
    "question-control-character": "question: " + BAD_CHARACTER,
    "undo-too-long": "undo: must be 1 to 300",
    "why-now-too-long": "why_now: must be 1 to 200",
    "ticket-too-long": "ticket: must be 1 to 80",
    "details-too-long": "details: must be 1 to 300",
    "agent-too-long": "agent: must be 1 to 40",
    "agent-number": "agent: must be a text",
    "agent-empty": "agent: must be 1 to 40",
    "agent-direction-mark": "agent: " + BAD_CHARACTER,
    "choice-without-options": "options: a choice card needs a list of 2 to 4",
    "choice-one-option": "options: a choice card needs a list of 2 to 4",
    "choice-five-options": "options: a choice card needs a list of 2 to 4",
    "confirm-three-options": "options: a confirm card needs a list of 2 options",
    "options-not-a-list": "options: a choice card needs a list",
    "option-not-an-object": "options[1]: must be an object",
    "option-unknown-key": "options[1].colour: not a key",
    "option-without-leads-to": "options[1].leads_to: is missing",
    "option-label-too-long": "options[1].label: must be 1 to 80",
    "option-leads-to-too-long": "options[1].leads_to: must be 1 to 300",
    "option-label-line-feed": "options[1].label: " + BAD_CHARACTER,
    "text-with-options": "options: must be absent for a text card",
    "note-with-options": "options: must be absent for a note card",
    "recommended-zero": BAD_NUMBER,
    "recommended-out-of-range": BAD_NUMBER,
    "recommended-boolean": BAD_NUMBER,
    "recommended-not-whole": BAD_NUMBER,
    "recommended-without-options": "recommended: only with options",
    "host-run-without-script": "script: is needed",
    "text-with-script": "script: must be absent for a text card",
    "script-absolute": BAD_SCRIPT,
    "script-parent-part": BAD_SCRIPT,
    "script-dot-part": BAD_SCRIPT,
    "script-leading-dash": BAD_SCRIPT,
    "script-part-leading-dash": BAD_SCRIPT,
    "script-hidden-part": BAD_SCRIPT,
    "script-not-sh": BAD_SCRIPT,
    "script-space": BAD_SCRIPT,
    "script-too-long": "script: must be 1 to 300",
}
INVALID_ANSWERS = {
    "choice-not-an-object": "the file: must be one JSON object",
    "choice-key-twice": "choice: the key stands twice",
    "choice-format-2": "format: must be the number 1",
    "choice-format-boolean": "format: must be the number 1",
    "choice-unknown-key": "by: not a key",
    "choice-other-card": "card: must be the id of this card",
    "choice-digest-pattern": "card_sha256: must be 64 hex digits",
    "choice-answered-pattern": "answered: " + BAD_TIME,
    "choice-without-answered": "answered: is missing",
    "choice-nothing-chosen": "choice: a choice, a text or both",
    "choice-out-of-range": "choice: must be the number of an option",
    "choice-boolean": "choice: must be the number of an option",
    "choice-without-label": "choice_label: must be the label",
    "choice-label-without-choice": "choice_label: only with choice",
    "choice-other-label": "choice_label: must be the label",
    "choice-with-seen": "seen: must be absent for a choice card",
    "choice-text-empty": "text: must be 1 to 2000",
    "choice-text-too-long": "text: must be 1 to 2000",
    "choice-text-line-feed": "text: " + BAD_CHARACTER,
    "choice-text-direction-mark": "text: " + BAD_CHARACTER,
    "text-with-choice": "choice: must be absent for a text card",
    "text-without-text": "text: is missing",
    "note-with-text": "text: must be absent for a note card",
    "note-without-seen": "seen: must be true",
    "note-seen-false": "seen: must be true",
    "stop-answered": "kind: a stop card takes no answer",
    "host-run-answered": "kind: a host-run card takes no answer",
}
INVALID_NOTES = {
    "format-2": "format: must be the number 1",
    "unknown-key": "by: not a key",
    "without-reason": "reason: is missing",
    "reason-unknown": "reason: must be one of",
    "card-not-an-id": "card: must be a card id",
    "closed-pattern": "closed: " + BAD_TIME,
}


def example(name):
    return (EXAMPLES / f"{name}.json").read_bytes()


def checked_card(file_bytes):
    data, errors = cards.parse_json_object(file_bytes)
    return (None, errors) if errors else cards.validate_card(data)


def valid_card(name):
    card, errors = checked_card(example(f"card-{name}"))
    assert not errors, errors
    return card


def checked_answer(file_bytes, kind):
    data, errors = cards.parse_json_object(file_bytes)
    return (None, errors) if errors else cards.validate_answer(data, valid_card(kind))


def checked_note(file_bytes):
    data, errors = cards.parse_json_object(file_bytes)
    return (None, errors) if errors else cards.validate_closing_note(data)


def kind_of(name):
    """The kind at the start of the name of an answer file."""
    return next(kind for kind in cards.KINDS if name == kind or name.startswith(kind + "-"))


def changed_card(name, **changes):
    return {**json.loads(example(f"card-{name}")), **changes}


class ValidFileTests(unittest.TestCase):
    def test_should_accept_a_card_of_every_kind(self):
        for kind in cards.KINDS:
            with self.subTest(kind):
                self.assertEqual(checked_card(example(f"card-{kind}"))[1], [])

    def test_should_accept_a_card_that_names_its_agent(self):
        self.assertEqual(valid_card("choice-agent")["agent"], "Codex")

    def test_should_accept_an_agent_name_of_the_greatest_length(self):
        name = "x" * cards.MAX_AGENT_CHARS
        self.assertEqual(cards.check_agent(f" {name} "), (name, []))

    def test_should_accept_html_as_a_plain_title(self):
        self.assertEqual(valid_card("choice-html-title")["title"], "<img src=x onerror=alert(1)>")

    def test_should_accept_each_fitting_answer(self):
        for path in sorted(EXAMPLES.glob("answer-*.json")):
            with self.subTest(path.name):
                kind = kind_of(path.stem[len("answer-"):])
                self.assertEqual(checked_answer(path.read_bytes(), kind)[1], [])

    def test_should_name_the_digest_of_the_card_file_in_each_fitting_answer(self):
        for path in sorted(EXAMPLES.glob("answer-*.json")):
            with self.subTest(path.name):
                kind = kind_of(path.stem[len("answer-"):])
                self.assertEqual(json.loads(path.read_bytes())["card_sha256"],
                                 cards.card_digest(example(f"card-{kind}")))

    def test_should_accept_each_closing_note(self):
        for reason in cards.CLOSING_REASONS:
            with self.subTest(reason):
                self.assertEqual(checked_note(example(f"closing-{reason}"))[1], [])

    def test_should_strip_the_texts_of_a_card(self):
        card, _ = cards.validate_card(changed_card("note", title="  A title  "))
        self.assertEqual(card["title"], "A title")

    def test_should_strip_the_texts_of_an_option(self):
        options = [{"label": " Yes ", "leads_to": "a"}, {"label": "No", "leads_to": "b"}]
        card, _ = cards.validate_card(changed_card("confirm", options=options))
        self.assertEqual(card["options"][0]["label"], "Yes")

    def test_should_count_the_length_of_a_stripped_text(self):
        _, errors = cards.validate_card(changed_card("note", title=" " + "x" * cards.MAX_TITLE_CHARS + " "))
        self.assertEqual(errors, [])

    def test_should_accept_a_line_feed_in_the_question(self):
        self.assertIn("\n", valid_card("text")["question"])


class CharacterRuleTests(unittest.TestCase):
    def test_should_forbid_exactly_the_characters_of_the_rule(self):
        every = "".join(map(chr, range(sys.maxunicode + 1)))
        rule = {character for character in every if character in cards.DIRECTION_MARKS
                or unicodedata.category(character) in cards.FORBIDDEN_CATEGORIES}
        self.assertEqual(set(cards.FORBIDDEN_IN_TEXT.findall(every)), rule)
        self.assertEqual(set(cards.FORBIDDEN_IN_LINES.findall(every)), rule - {"\n"})

    def test_should_refuse_each_mark_of_direction_and_each_separator_of_lines(self):
        for character in "\u061c\u200e\u200f\u2028\u2029\u202e\u2066":
            text = f"a{character}b"
            with self.subTest(character=ascii(character)):
                for key in ("title", "question"):
                    self.assertEqual(cards.validate_card(changed_card("note", **{key: text}))[1],
                                     [f"{key}: {BAD_CHARACTER}"])
                self.assertEqual(
                    reports.validate({"format": 1, "state": "ok", "summary": text,
                                      "reported": "2026-12-24T12:29:00Z"})[1], [f"summary: {BAD_CHARACTER}"])

    def test_should_refuse_a_very_long_title(self):
        _, errors = cards.validate_card(changed_card("note", title="x" * 64000))
        self.assertEqual(errors, [f"title: must be 1 to {cards.MAX_TITLE_CHARS} characters"])


class InvalidFileTests(unittest.TestCase):
    def assert_one_error(self, errors, start):
        self.assertEqual(len(errors), 1, errors)
        self.assertTrue(errors[0].startswith(start), errors[0])

    def test_should_have_a_test_for_every_invalid_file(self):
        tested = {f"invalid-{group}-{name}" for group, table in
                  (("card", INVALID_CARDS), ("answer", INVALID_ANSWERS), ("closing", INVALID_NOTES))
                  for name in table}
        self.assertEqual({path.stem for path in EXAMPLES.glob("invalid-*.json")}, tested)

    def test_should_list_every_example_file_in_the_readme(self):
        readme = (EXAMPLES / "README.md").read_text()
        names = [path.name for prefix in ("card", "answer", "closing", "invalid", "stale")
                 for path in EXAMPLES.glob(f"{prefix}-*.json")]
        self.assertEqual([name for name in names if f"`{name}`" not in readme], [])


def refusal_test(file_name, check, start):
    def test(self):
        self.assert_one_error(check(example(file_name))[1], start)
    return test


for name, start in INVALID_CARDS.items():
    setattr(InvalidFileTests, f"test_should_refuse_card_{name.replace('-', '_')}",
            refusal_test(f"invalid-card-{name}", checked_card, start))
for name, start in INVALID_ANSWERS.items():
    setattr(InvalidFileTests, f"test_should_refuse_answer_{name.replace('-', '_')}",
            refusal_test(f"invalid-answer-{name}",
                         lambda file_bytes, kind=kind_of(name): checked_answer(file_bytes, kind), start))
for name, start in INVALID_NOTES.items():
    setattr(InvalidFileTests, f"test_should_refuse_closing_note_{name.replace('-', '_')}",
            refusal_test(f"invalid-closing-{name}", checked_note, start))


class ErrorTextTests(unittest.TestCase):
    SECRET = "s3cret-value"

    def test_should_not_repeat_a_refused_value(self):
        data = changed_card("choice", kind=self.SECRET, wake=self.SECRET, id=self.SECRET, created=self.SECRET,
                            title=self.SECRET * 20, blocking=self.SECRET, recommended=self.SECRET)
        _, errors = cards.validate_card(data)
        self.assertNotIn(self.SECRET, "\n".join(errors))

    def test_should_not_repeat_a_key_with_unusual_characters(self):
        _, errors = cards.validate_card(changed_card("note", **{"\x1b[31mred": 1}))
        self.assertEqual(errors, ["(a key with an unusual name): not a key of this file"])

    def test_should_name_every_broken_rule(self):
        _, errors = cards.validate_card(changed_card("note", title="", blocking="no"))
        self.assertEqual(len(errors), 2, errors)


class ParseTests(unittest.TestCase):
    def test_should_return_errors_for_very_deep_json(self):
        data, errors = cards.parse_json_object(b'{"a":' * 10000 + b"1" + b"}" * 10000)
        self.assertEqual((data, len(errors)), (None, 1))

    def test_should_return_errors_for_a_very_long_number(self):
        data, errors = cards.parse_json_object(b'{"a":' + b"9" * 10000 + b"}")
        # Python before 3.11 reads such a number, and no key of a format would accept it.
        self.assertEqual(bool(errors), data is None)

    def test_should_refuse_a_byte_order_mark(self):
        self.assertEqual(cards.parse_json_object(b"\xef\xbb\xbf{}")[0], None)

    def test_should_accept_a_file_of_exactly_the_limit(self):
        content = b"{}" + b" " * (cards.MAX_FILE_BYTES - 2)
        self.assertEqual(cards.parse_json_object(content), ({}, []))

    def test_should_refuse_a_card_that_is_not_an_object(self):
        self.assertIsNone(cards.validate_card(["a"])[0])


class IdentifierTests(unittest.TestCase):
    MOMENT = datetime.datetime(2026, 12, 24, 13, 5, 12, tzinfo=datetime.timezone(datetime.timedelta(hours=1)))

    def test_should_make_an_id_from_the_utc_time(self):
        self.assertEqual(cards.new_card_id(self.MOMENT, "3fa9c1d2"), "q-20261224T120512Z-3fa9c1d2")

    def test_should_refuse_to_make_an_id_from_other_than_8_hex_digits(self):
        with self.assertRaises(ValueError):
            cards.new_card_id(self.MOMENT, "../x")

    def test_should_write_a_time_in_utc(self):
        self.assertEqual(cards.utc_time(self.MOMENT), "2026-12-24T12:05:12Z")

    def test_should_take_the_digest_of_the_bytes(self):
        self.assertEqual(cards.card_digest(b"{ }"), hashlib.sha256(b"{ }").hexdigest())


if __name__ == "__main__":
    unittest.main()
