#!/usr/bin/env python3
"""Run with python3 tests/test_panel_page_texts.py. The files of the panel's page, read as text: both languages have
the same texts, the scripts and index.html ask only for texts that are there, a unit (a part of the panel with a script
of its own in static/units/) keeps to its own place, and nothing goes around the content policy. What the page does in
a browser has no test here."""

import inspect
import json
from pathlib import Path
import re
import sys
import unittest

REPOSITORY = Path(__file__).resolve().parent.parent
sys.dont_write_bytecode = True
sys.path.insert(0, str(REPOSITORY / "panel"))

from devenv_panel import allowlist, apply, board, cards, safe_read, state  # noqa: E402

STATIC = REPOSITORY / "panel" / "devenv_panel" / "static"
UNITS = sorted(path.stem for path in (STATIC / "units").glob("*.js"))
# What a literal with texts is made of. Anything else in it fails the test, so that the reader never skips a text.
TOKEN = re.compile(r"(?P<skip>\s+|//[^\n]*)|(?P<string>'(?:[^'\\\n]|\\.)*')|(?P<name>[A-Za-z_]\w*)"
                   r"|(?P<sign>[{}\[\]:,;])")
FIELD = re.compile(r"\{(\w+)\}")
HELP_CODE = re.compile(r"`([^`]+)`")
HELP_KEY = re.compile(r"\[\[([^\]]+)\]\]")
# In the help, {name} is a text of the core that help.js names in CORE_TEXTS, or one of these.
HELP_VALUES = {"maxOptions"}
HOST_RUN_FIELDS = {"script", "workspace"}
# What the state object can say about the data of a unit.
UNIT_PROBLEMS = {"failed", "slow", "too-big", "not-read", "cut"}
# The words of a status file of a session.
REPORT_STATES = {"ok", "warn", "fail", "running"}
# The commands of the helper that a tool of the workspace calls.
HELPER_COMMANDS = ("`panel-addon switch ID`", "`panel-addon report ID STATE [SUMMARY]`")
MARKERS = ("<!-- unit styles -->", "<!-- unit scripts -->")
# Names of the core's script and of the whole page, and the ways out of a node: a unit works in its `root` and with its
# `panel` only.
OUTSIDE_NAMES = re.compile(r"\b(?:document|window|PANEL_STRINGS|byId|view\.|unitTabs|localStorage|sessionStorage|fetch"
                           r"|closest|parentNode|parentElement|ownerDocument|getRootNode)")
FORBIDDEN_IN_SCRIPTS = ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval(", "new Function",
                        "createContextualFragment", "setAttribute('style'", "setAttribute('on")


def read(name):
    return (STATIC / name).read_text(encoding="utf-8")


class LiteralReader:
    """Reads the JavaScript literal of objects, lists and strings in single quotes, with // comments, that starts at
    `position`."""

    def __init__(self, text, position):
        self.text = text
        self.position = position

    def value(self):
        kind, text = self._next()
        if kind == "string":
            return self._string(text)
        if text == "{":
            return self._object()
        if text == "[":
            return self._list()
        raise ValueError(f"a value was expected, not {text!r}")

    def end(self):
        """The position after the `;` that must follow the literal."""
        self._expect(";")
        return self.position

    def _peek(self):
        while True:
            match = TOKEN.match(self.text, self.position)
            if match is None:
                raise ValueError(f"not a plain literal: {self.text[self.position:self.position + 40]!r}")
            if match.lastgroup != "skip":
                return match
            self.position = match.end()

    def _next(self):
        match = self._peek()
        self.position = match.end()
        return match.lastgroup, match.group()

    def _take(self, sign):
        """Steps over `sign`, if it is next."""
        is_next = self._peek().group() == sign
        if is_next:
            self._next()
        return is_next

    def _expect(self, sign):
        if not self._take(sign):
            raise ValueError(f"{sign!r} was expected, not {self._peek().group()!r}")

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


def split_strings(script, name):
    """(the texts in the literal `name` of a script, the script without that literal)."""
    start = f"const {name} ="
    if script.count(start) != 1:
        raise ValueError(f"{start!r} must stand there once")
    before = script.index(start)
    reader = LiteralReader(script, before + len(start))
    strings = reader.value()
    return strings, script[:before] + script[reader.end():]


def read_unit(unit):
    return split_strings(read(f"units/{unit}.js"), "STRINGS")


def asked_texts(script):
    """The keys that a script asks for by name."""
    asked = set(re.findall(r"\b(?:t|text|table|fact|labelledCell)\('(\w+)'", script))
    for pair in re.findall(r"\bt\([^()]*\? '(\w+)' : '(\w+)'\)", script):
        asked.update(pair)
    return asked


def quoted_words(script):
    return set(re.findall(r"'(\w+)'", script))


def selectors_outside(sheet, unit):
    """The selectors of a style sheet that can match something outside the tab of `unit`, and the at-rules that are
    not @media."""
    sheet = re.sub(r"/\*.*?\*/", "", sheet, flags=re.S)
    # Nothing may be glued to the attribute, and no sibling may follow it.
    own = re.compile(rf'\[data-unit="{re.escape(unit)}"\](?=$|\s|>)(?!\s*[+~])')
    heads = [head.strip() for head in re.findall(r"([^{};]+)\{", sheet)]
    selectors = [one.strip() for head in heads if not head.startswith("@") for one in head.split(",")]
    at_rules = [rule for rule in re.findall(r"@[\w-]+", sheet) if rule != "@media"]
    return at_rules + [selector for selector in selectors if not own.match(selector)]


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
        self.strings, _ = split_strings(read("strings.js"), "PANEL_STRINGS")
        self.english = self.strings["en"]
        self.script = read("app.js") + read("ui.js")
        self.units = {unit: read_unit(unit) for unit in UNITS}
        self.page = read("index.html")
        self.page_texts = set(re.findall(r"data-(?:text|label)=\"(\w+)\"", self.page))

    def all_strings(self):
        return {"core": self.strings, **{unit: strings for unit, (strings, _) in self.units.items()}}

    def test_should_have_the_same_keys_in_both_languages(self):
        for part, strings in self.all_strings().items():
            with self.subTest(part):
                self.assertEqual(set(strings), {"en", "ru"})
                self.assertEqual(shape(strings["ru"]), shape(strings["en"]))

    def test_should_have_no_empty_text(self):
        for part, strings in self.all_strings().items():
            for language, texts in strings.items():
                self.assertNotIn("", [text.strip() for text in texts_of(texts)], (part, language))

    def test_should_refuse_texts_that_are_not_a_plain_literal(self):
        for literal in ("{ en: { a: 'x' + y } };", "{ en: { a: `x` } };", "{ en: { a: \"x\" } };", "{ en: { ...x } };",
                        "{ en: { a: 'x', a: 'y' } };", "{ en: { a: f() } };", "{ en: { a: 'x' } }.en;"):
            with self.subTest(literal), self.assertRaises(ValueError):
                split_strings(f"const STRINGS = {literal}\nmore();", "STRINGS")

    def test_should_have_every_text_that_the_script_and_the_page_ask_for(self):
        # `tab` is the name that every unit gives to its tab.
        asked = (asked_texts(self.script) - {"tab"}) | self.page_texts
        self.assertGreater(len(asked), 50)
        self.assertEqual(asked - set(self.english), set())

    def test_should_have_every_text_that_a_unit_asks_for(self):
        for unit, (strings, script) in self.units.items():
            with self.subTest(unit):
                self.assertIn("tab", strings["en"])
                self.assertGreater(len(asked_texts(script)), 0)
                self.assertEqual(asked_texts(script) - set(strings["en"]) - set(self.english), set())

    def test_should_use_every_text(self):
        # More than one unit can show a text of the core.
        used = quoted_words(self.script + "".join(script for _, script in self.units.values())) | self.page_texts
        self.assertEqual(set(self.english) - used - {"languageName"}, set())
        for unit, (strings, script) in self.units.items():
            self.assertEqual(set(strings["en"]) - quoted_words(script) - {"tab"}, set(), unit)

    def test_should_fill_every_field_of_the_help(self):
        strings, script = self.units["help"]
        core_texts, _ = split_strings(script, "CORE_TEXTS")
        self.assertEqual(set(core_texts) - set(self.english), set())
        for language, texts in strings.items():
            fields = {field for text in texts_of(texts["sections"]) for field in FIELD.findall(text)}
            self.assertEqual(fields, set(core_texts) | HELP_VALUES | HOST_RUN_FIELDS, language)

    def test_should_name_the_stages_and_the_switch_in_the_help_as_the_page_does(self):
        for language, texts in self.units["help"][0].items():
            sections = {section["id"]: "\n".join(texts_of(section["parts"])) for section in texts["sections"]}
            for stage in self.units["conveyor"][0][language]["stations"].values():
                self.assertIn(f"{stage}: ", sections["conveyor"], language)
            addons = self.units["addons"][0][language]
            for name in (addons["builtIn"]["inbox"]["title"], addons["positionDefault"], *HELPER_COMMANDS):
                self.assertIn(name, sections["addons"], language)

    def test_should_know_the_words_and_the_limits_of_the_panel(self):
        conveyor = self.units["conveyor"][0]["en"]
        self.assertEqual(set(conveyor["stations"]), set(board.STATION_IDS))
        self.assertEqual(set(conveyor["states"]), set(board.STATES))
        self.assertEqual(set(conveyor["waiting"]), set(board.WAITING_PARTIES))
        self.assertEqual(set(self.english["closing"]), set(cards.CLOSING_REASONS))
        self.assertEqual(set(self.english["unitProblems"]), UNIT_PROBLEMS)
        self.assertLessEqual({"no-such-switch", "description-changed"}, set(self.english["errors"]))
        most_options = max(most for _, most in cards.OPTION_COUNTS.values())
        self.assertIn(f"const MAX_OPTIONS = {most_options};", self.units["help"][1])
        self.assertIn(f"const MAX_ANSWER_TEXT_CHARS = {cards.MAX_ANSWER_TEXT_CHARS};", self.script)
        kinds = re.search(r"const ANSWERABLE_KINDS = \[(.*)\];", self.script).group(1)
        self.assertEqual(json.loads(f"[{kinds}]".replace("'", '"')), list(cards.ANSWERABLE_KINDS))

    def test_should_know_the_agents_in_whose_sessions_claude_can_run(self):
        agents = re.search(r"const AGENTS_WITH_CLAUDE = \[(.*)\];", self.units["addons"][1]).group(1)
        self.assertEqual(set(re.findall(r"'(\w+)'", agents)), state.AGENTS_WITH_CLAUDE)

    def test_should_say_the_state_of_a_report_with_a_sign_of_its_own_and_a_word(self):
        for language, texts in self.units["addons"][0].items():
            states = texts["reportStates"]
            self.assertEqual(set(states), REPORT_STATES, language)
            self.assertEqual(len({text.split()[0] for text in states.values()}), len(REPORT_STATES), language)
            for text in states.values():
                self.assertRegex(text, r"^\W \w", language)

    def test_should_name_the_default_position_where_it_is_the_only_one_left(self):
        for language, texts in self.units["addons"][0].items():
            for key in ("goneWhat", "unreadWhat", "switchGone"):
                self.assertIn(texts["positionDefault"], texts[key], (language, key))

    def test_should_have_a_text_for_every_problem_of_a_refused_file(self):
        own = {"bad-json", "invalid", "bad-name", "too-many", "reserved-id", "newer-format"}
        problems = set(safe_read.PROBLEMS) | own
        for language, texts in self.units["addons"][0].items():
            self.assertEqual(problems - set(texts["problems"]), set(), language)

    def test_should_have_a_text_for_every_word_of_the_allowlist(self):
        rules = {*allowlist.RULES, *allowlist.WARNINGS, allowlist.NO_LINES_ON}
        for language, texts in self.units["addons"][0].items():
            self.assertEqual(set(texts["allowlistReasons"]), set(allowlist.REASONS), language)
            self.assertEqual(set(texts["allowlistRules"]), rules, language)
            self.assertLessEqual(set(allowlist.ERROR_CODES), set(texts["allowlistErrors"]), language)
            for text in (texts["allowlistReasons"]["too-large"], texts["allowlistErrors"]["allowlist-too-large"]):
                self.assertIn(f" {allowlist.MAX_FILE_BYTES // 1024} ", text, language)
            self.assertIn(str(allowlist.KEPT_COPIES), texts["allowlistCopies"], language)

    def test_should_have_a_text_for_every_word_about_the_way_to_the_open_sessions(self):
        refusals = {*apply.ERROR_CODES, "allowlist-changed", "allowlist-not-editable", "allowlist-invalid"}
        for language, texts in self.units["addons"][0].items():
            self.assertEqual(set(texts["applyOutcomes"]), set(apply.OUTCOMES) | set(apply.UNFINISHED), language)
            self.assertEqual(set(texts["applyProblems"]), set(apply.PROBLEMS), language)
            self.assertLessEqual(refusals, set(texts["applyErrors"]), language)

    def test_should_name_the_button_for_the_open_sessions_as_it_is(self):
        for language, texts in self.units["addons"][0].items():
            for key in ("allowlistCounts", "savedCopy", "savedNoAnswer", "applyChanged"):
                self.assertIn(texts["apply"], texts[key], (language, key))
            self.assertIn(texts["allowlistEdit"], texts["applyErrors"]["allowlist-invalid"], language)

    def test_should_have_a_text_for_every_refusal_of_a_write_about_a_session(self):
        writes = (state.Panel.set_gh_auto, state.Panel.clear, state._give_gh_permission, state._clear_start)
        codes = {code for write in writes for code in re.findall(r'"([a-z]+(?:-[a-z]+)+)"', inspect.getsource(write))}
        self.assertLessEqual({"bad-request", "no-such-session", "not-cleared"}, codes)
        for language, texts in self.strings.items():
            known = {*texts["sessionErrors"], *texts["errors"]}
            self.assertEqual({*codes, "no-answer", "busy"} - known, set(), language)

    def test_should_link_only_to_parts_that_are_there(self):
        scripts = self.script + "".join(script for _, script in self.units.values())
        links = re.findall(r"\bopenTab\('(\w+)'(?:, '(\w+)')?\)", scripts)
        self.assertGreater(len(links), 2)
        # `inbox` is the tab of the core.
        self.assertEqual({unit for unit, _ in links} - {*UNITS, "inbox"}, set())
        sections = {section["id"] for section in self.units["help"][0]["en"]["sections"]}
        self.assertEqual({part for unit, part in links if unit == "help" and part} - sections, set())


class UnitFilesTest(unittest.TestCase):
    def test_should_register_each_unit_under_the_name_of_its_script(self):
        self.assertGreater(len(UNITS), 2)
        for unit in UNITS:
            ids = re.findall(r"registerTab\(\{\s*id: '([^']*)'", read(f"units/{unit}.js"))
            self.assertEqual(ids, [unit])

    def test_should_keep_every_name_of_a_unit_out_of_the_other_scripts(self):
        whole = r"\A/\* global devenvPanel \*/\n'use strict';\n\n\(\(\) => \{\n(?:(?:  .*)?\n)*\}\)\(\);\n\Z"
        for unit in UNITS:
            self.assertRegex(read(f"units/{unit}.js"), whole)

    def test_should_use_nothing_of_the_core_but_the_panel_object(self):
        for unit in UNITS:
            self.assertEqual(OUTSIDE_NAMES.findall(read_unit(unit)[1]), [], unit)

    def test_should_find_a_script_that_leaves_its_root(self):
        for script in ("root.closest('main')", "root.parentNode.append(x)", "root.parentElement", "root.ownerDocument",
                       "root.getRootNode()", "document.body", "view.tab = 'help'"):
            with self.subTest(script):
                self.assertNotEqual(OUTSIDE_NAMES.findall(script), [])

    def test_should_style_only_the_own_tab(self):
        sheets = sorted((STATIC / "units").glob("*.css"))
        self.assertGreater(len(sheets), 2)
        for path in sheets:
            self.assertIn(path.stem, UNITS)
            self.assertIn("{", path.read_text(encoding="utf-8"), path.name)
            self.assertEqual(selectors_outside(path.read_text(encoding="utf-8"), path.stem), [], path.name)

    def test_should_find_a_rule_that_reaches_outside_the_own_tab(self):
        for sheet in (".row { margin: 0; }", '[data-unit="a"] p, h2 { margin: 0; }', '[data-unit="b"] p { margin: 0; }',
                      '[data-unit="a"] ~ section { margin: 0; }', '@import "other.css";',
                      '[data-unit="a"]:is(*) ~ section { margin: 0; }', '[data-unit="a"]+p { margin: 0; }',
                      '@media (max-width: 9px) { [data-unit="a"] p { margin: 0; } p { margin: 0; } }'):
            with self.subTest(sheet):
                self.assertNotEqual(selectors_outside(sheet, "a"), [])

    def test_should_have_no_unit_in_the_page_but_the_places_for_their_files(self):
        lines = read("index.html").splitlines()
        self.assertEqual([lines.count(marker) for marker in MARKERS], [1, 1])
        core_files = [index for index, line in enumerate(lines) if "/static/" in line]
        styles, scripts = (lines.index(marker) for marker in MARKERS)
        self.assertGreater(styles, lines.index('<link rel="stylesheet" href="/static/style.css">'))
        self.assertGreater(scripts, max(core_files))
        self.assertNotIn("data-unit", "\n".join(lines))
        self.assertEqual(re.findall(r'data-tab="([^"]*)"', "\n".join(lines)), ["inbox"])

    def test_should_load_the_core_scripts_in_the_order_they_need(self):
        scripts = re.findall(r'<script src="/static/([\w.]+)"( defer)?></script>', read("index.html"))
        self.assertEqual(scripts, [("theme.js", ""), ("ui.js", " defer"), ("strings.js", " defer"),
                                   ("app.js", " defer")])


class ContentPolicyTest(unittest.TestCase):
    def test_should_write_no_markup_from_a_script(self):
        for path in STATIC.rglob("*.js"):
            for word in FORBIDDEN_IN_SCRIPTS:
                self.assertNotIn(word, path.read_text(encoding="utf-8"), path.name)

    def test_should_have_no_inline_style_script_or_handler_in_the_page(self):
        page = read("index.html")
        self.assertNotRegex(page, r"\sstyle\s*=")
        self.assertNotRegex(page, r"\son\w+\s*=")
        self.assertNotIn("<style", page)
        self.assertEqual(re.findall(r"<script(?![^>]*\ssrc=\"/static/)[^>]*>|<script[^>]*>[^<]", page), [])

    def test_should_ask_only_for_files_that_are_there(self):
        addresses = set(re.findall(r"(?:src|href)=\"([^\"]*)\"", read("index.html")))
        self.assertGreater(len(addresses), 4)
        files = {f"/static/{path.name}" for path in STATIC.iterdir() if path.is_file()}
        self.assertEqual(addresses - files, set())


if __name__ == "__main__":
    unittest.main()
