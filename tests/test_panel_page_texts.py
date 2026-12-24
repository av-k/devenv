#!/usr/bin/env python3
"""Run with python3 tests/test_panel_page_texts.py. The files of the panel's page, read as text: both languages have
the same texts, the script and index.html ask only for texts that are there, and nothing goes around the content
policy. What the page does in a browser has no test here."""

import json
from pathlib import Path
import re
import sys
import unittest

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import board, cards, server  # noqa: E402

STATIC = REPOSITORY / "panel" / "devenv_panel" / "static"
STRINGS_START = "const PANEL_STRINGS ="
# What strings.js is made of. Anything else in it fails the test, so that the reader never skips a text.
TOKEN = re.compile(r"(?P<skip>\s+|//[^\n]*)|(?P<string>'(?:[^'\\\n]|\\.)*')|(?P<name>[A-Za-z_]\w*)"
                   r"|(?P<sign>[{}\[\]:,;])")
FIELD = re.compile(r"\{(\w+)\}")
HELP_CODE = re.compile(r"`([^`]+)`")
HELP_KEY = re.compile(r"\[\[([^\]]+)\]\]")
# In the help, {name} is a text of the page, or one of these.
HELP_VALUES = {"maxOptions"}
HOST_RUN_FIELDS = {"script", "workspace"}
FORBIDDEN_IN_SCRIPTS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                        "createContextualFragment", "setAttribute('style'", "setAttribute('on")


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


class LiteralReader:
    """Reads one JavaScript literal of objects, lists and strings in single quotes, with // comments."""

    def __init__(self, text):
        self.tokens = list(self._split(text))
        self.position = 0

    @staticmethod
    def _split(text):
        position = 0
        while position < len(text):
            match = TOKEN.match(text, position)
            if match is None:
                raise ValueError(f"not a plain literal: {text[position:position + 40]!r}")
            position = match.end()
            if match.lastgroup != "skip":
                yield match.lastgroup, match.group()

    def value(self):
        kind, text = self._next()
        if kind == "string":
            return self._string(text)
        if text == "{":
            return self._object()
        if text == "[":
            return self._list()
        raise ValueError(f"a value was expected, not {text!r}")

    def _next(self):
        token = self.tokens[self.position]
        self.position += 1
        return token

    def _take(self, sign):
        """Steps over `sign`, if it is next."""
        is_next = self.tokens[self.position] == ("sign", sign)
        self.position += is_next
        return is_next

    def _expect(self, sign):
        if not self._take(sign):
            raise ValueError(f"{sign!r} was expected, not {self.tokens[self.position][1]!r}")

    def _object(self):
        result = {}
        while not self._take("}"):
            kind, text = self._next()
            key = self._string(text) if kind == "string" else text
            if kind == "sign" or key in result:
                raise ValueError(f"not a key, or a key that stands twice: {text!r}")
            self._expect(":")
            result[key] = self.value()
            if not self._take(","):
                self._expect("}")
                break
        return result

    def _list(self):
        result = []
        while not self._take("]"):
            result.append(self.value())
            if not self._take(","):
                self._expect("]")
                break
        return result

    @staticmethod
    def _string(text):
        return re.sub(r"\\(.)", r"\1", text[1:-1])


def read_strings():
    _, _, literal = read("strings.js").partition(STRINGS_START)
    return LiteralReader(literal).value()


def shape(value):
    """The keys, the ids and the lengths, with the fields of every text in place of the text."""
    if isinstance(value, dict):
        return {key: inner if key in ("id", "control") else shape(inner) for key, inner in value.items()}
    if isinstance(value, list):
        return [shape(inner) for inner in value]
    return sorted(FIELD.findall(value) + HELP_CODE.findall(value) + HELP_KEY.findall(value))


def texts_of(value):
    if isinstance(value, str):
        return [value]
    return [text for inner in (value.values() if isinstance(value, dict) else value) for text in texts_of(inner)]


class PageTextsTest(unittest.TestCase):
    maxDiff = None

    def setUp(self):
        self.strings = read_strings()
        self.english = self.strings["en"]
        self.script = read("app.js")
        self.page = read("index.html")

    def test_should_have_the_same_keys_in_both_languages(self):
        self.assertEqual(set(self.strings), {"en", "ru"})
        self.assertEqual(shape(self.strings["ru"]), shape(self.english))

    def test_should_have_no_empty_text(self):
        for language, strings in self.strings.items():
            self.assertNotIn("", [text.strip() for text in texts_of(strings)], language)

    def test_should_have_every_text_that_the_script_and_the_page_ask_for(self):
        asked = set(re.findall(r"\b(?:t|table|fact|labelledCell)\('(\w+)'", self.script))
        for pair in re.findall(r"\bt\([^()]*\? '(\w+)' : '(\w+)'\)", self.script):
            asked.update(pair)
        asked |= set(re.findall(r"data-(?:text|label)=\"(\w+)\"", self.page))
        self.assertGreater(len(asked), 60)
        self.assertEqual(asked - set(self.english), set())

    def test_should_use_every_text(self):
        used = set(re.findall(r"'(\w+)'", self.script)) | set(re.findall(r"data-(?:text|label)=\"(\w+)\"", self.page))
        self.assertEqual(set(self.english) - used - {"languageName"}, set())

    def test_should_fill_every_field_of_the_help(self):
        for language, strings in self.strings.items():
            fields = {field for text in texts_of(strings["help"]) for field in FIELD.findall(text)}
            known = {key for key, value in strings.items() if isinstance(value, str)}
            self.assertEqual(fields - known, HELP_VALUES | HOST_RUN_FIELDS, language)

    def test_should_name_the_stages_and_the_switch_in_the_help_as_the_page_does(self):
        for language, strings in self.strings.items():
            sections = {section["id"]: "\n".join(texts_of(section["parts"])) for section in strings["help"]}
            for stage in strings["stations"].values():
                self.assertIn(f"{stage}: ", sections["conveyor"], language)
            self.assertIn(strings["builtIn"]["inbox"]["title"], sections["addons"], language)

    def test_should_know_the_words_and_the_limits_of_the_panel(self):
        self.assertEqual(set(self.english["stations"]), set(board.STATION_IDS))
        self.assertEqual(set(self.english["states"]), set(board.STATES))
        self.assertEqual(set(self.english["waiting"]), set(board.WAITING_PARTIES))
        self.assertEqual(set(self.english["closing"]), set(cards.CLOSING_REASONS))
        most_options = max(most for _, most in cards.OPTION_COUNTS.values())
        self.assertIn(f"const MAX_OPTIONS = {most_options};", self.script)
        self.assertIn(f"const MAX_ANSWER_TEXT_CHARS = {cards.MAX_ANSWER_TEXT_CHARS};", self.script)
        kinds = re.search(r"const ANSWERABLE_KINDS = \[(.*)\];", self.script).group(1)
        self.assertEqual(json.loads(f"[{kinds}]".replace("'", '"')), list(cards.ANSWERABLE_KINDS))


class ContentPolicyTest(unittest.TestCase):
    def test_should_write_no_markup_from_a_script(self):
        for path in STATIC.glob("*.js"):
            for word in FORBIDDEN_IN_SCRIPTS:
                self.assertNotIn(word, path.read_text(encoding="utf-8"), path.name)

    def test_should_have_no_inline_style_script_or_handler_in_the_page(self):
        page = read("index.html")
        self.assertNotRegex(page, r"\sstyle\s*=")
        self.assertNotRegex(page, r"\son\w+\s*=")
        self.assertNotIn("<style", page)
        self.assertEqual(re.findall(r"<script(?![^>]*\ssrc=\"/static/)[^>]*>|<script[^>]*>[^<]", page), [])

    def test_should_ask_only_for_files_that_the_server_has(self):
        addresses = set(re.findall(r"(?:src|href)=\"([^\"]*)\"", read("index.html")))
        self.assertGreater(len(addresses), 4)
        self.assertEqual(addresses - set(server.STATIC_FILES), set())


if __name__ == "__main__":
    unittest.main()
