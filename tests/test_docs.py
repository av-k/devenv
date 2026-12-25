#!/usr/bin/env python3
"""Run with python3 tests/test_docs.py. The documents read as text: their links and headings, that they name what the
launcher accepts, and that code and config point to documents that are there. No network and no Docker."""

import os
from pathlib import Path
import re
import unittest


REPOSITORY = Path(__file__).resolve().parent.parent
ROOT_DOCUMENTS = ("README.md", "SECURITY.md", "CONTRIBUTING.md")
# Where code and config do not live. Folders that start with a dot are left out as well.
NOT_CODE_FOLDERS = ("docs", "agent-notes", "node_modules", "__pycache__")

FENCE = re.compile(r"\s*(`{3,}|~{3,})(.*)")
HEADING = re.compile(r"#{1,6}[ \t]+(.+?)[ \t]*$")
NAMED_ANCHOR = re.compile(r'<a\s+(?:name|id)="([^"]+)"')
CODE_SPAN = re.compile(r"(`+).+?\1")
# The target of [text](target), and of a "[name]: target" line.
LINK_TARGET = re.compile(r"\]\(\s*<?([^)\s>]+)|^\s{0,3}\[[^\]]+\]:\s+<?([^\s>]+)")
URL_SCHEME = re.compile(r"[a-z][a-z0-9+.-]+:")
# A label of a `case` that names an option, such as `--port=*)` or `-h|--help)`.
OPTION_LABEL = re.compile(r"^[ \t]*(-{1,2}[\w=*-]+(?:\|-{1,2}[\w=*-]+)*)\)", re.MULTILINE)
LONG_OPTION = re.compile(r"--[a-z][a-z-]*")
# A variable that the launcher reads: from the host's environment or from .env.local, which it sources. Left out:
# what it only sets for the container (DEVENV_FIREWALL, DEVENV_HOST_PORTS, DEVENV_SESSION_START), which stands there
# without a "$", and what only programs inside a session read (such as DEVENV_ASKED_BY or DEVENV_PROJECT_GITHOOKS),
# which the launcher does not pass on.
VARIABLE_READ = re.compile(r"\$\{?(DEVENV_[A-Z0-9_]+)")
POINTER = re.compile(r"(?<![\w./-])(?:README\.md|SECURITY\.md|CONTRIBUTING\.md|guides/[\w.-]+?\.md)(?!\w)")


def documents():
    return [REPOSITORY / name for name in ROOT_DOCUMENTS] + sorted((REPOSITORY / "guides").glob("*.md"))


def prose_lines(path):
    """(number, line) of the lines outside fenced code blocks."""
    fence = ""
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        mark = FENCE.match(line)
        if fence:
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = ""
        elif mark:
            fence = mark[1]
        else:
            yield number, line


def slug(heading):
    """The anchor that GitHub makes: lower case, punctuation removed, each space a "-". A link counts with its text."""
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", heading)
    return re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")


def heading_slugs(path):
    return [slug(found[1]) for _, line in prose_lines(path) for found in [HEADING.match(line)] if found]


def anchors(path):
    named = [name for _, line in prose_lines(path) for name in NAMED_ANCHOR.findall(line)]
    return set(heading_slugs(path) + named)


def link_fault(document, target):
    """What is wrong with a relative link of `document`, or None."""
    name, _, anchor = target.partition("#")
    linked = (document.parent / name).resolve() if name else document
    if REPOSITORY not in (linked, *linked.parents) or not linked.exists():
        return "no such file in the repository"
    if anchor and (not linked.is_file() or anchor not in anchors(linked)):
        return "no such heading or anchor"
    return None


def launcher_code():
    """The launcher without its comment lines."""
    lines = (REPOSITORY / "devenv").read_text(encoding="utf-8").splitlines()
    return "\n".join(line for line in lines if not line.lstrip().startswith("#"))


def code_files():
    """Every file of code or config: all but Markdown, the local settings and this test."""
    for folder, folders, names in os.walk(REPOSITORY):
        folders[:] = sorted(name for name in folders if not name.startswith(".") and name not in NOT_CODE_FOLDERS)
        for name in sorted(names):
            path = Path(folder) / name
            if path.suffix != ".md" and name != ".env.local" and path != Path(__file__).resolve():
                yield path


class DocumentTests(unittest.TestCase):
    def test_should_link_only_to_files_and_headings_that_exist(self):
        faults = []
        for document in documents():
            for number, line in prose_lines(document):
                for found in LINK_TARGET.finditer(CODE_SPAN.sub("", line)):
                    target = found[1] or found[2]
                    fault = None if URL_SCHEME.match(target) else link_fault(document, target)
                    if fault:
                        faults.append(f"{document.relative_to(REPOSITORY)}:{number}: {target}: {fault}")
        self.assertEqual(faults, [])

    def test_should_give_every_heading_of_a_file_its_own_anchor(self):
        repeated = []
        for document in documents():
            slugs = heading_slugs(document)
            repeated += [f"{document.relative_to(REPOSITORY)}: #{name}"
                         for name in sorted(set(slugs)) if slugs.count(name) > 1]
        self.assertEqual(repeated, [])

    def test_should_name_every_option_and_variable_of_the_launcher(self):
        code = launcher_code()
        options = {name for label in OPTION_LABEL.findall(code) for name in LONG_OPTION.findall(label)}
        variables = set(VARIABLE_READ.findall(code))
        # A change of the launcher's style must not leave these two sets empty without a word.
        self.assertLessEqual({"--with", "--port"}, options)
        self.assertIn("DEVENV_IMAGE", variables)
        text = "\n".join(document.read_text(encoding="utf-8") for document in documents()
                         if document.name == "README.md" or document.parent.name == "guides")
        missing = [name for name in sorted(options | variables)
                   if not re.search(rf"(?<![\w-]){re.escape(name)}(?![\w-])", text)]
        self.assertEqual(missing, [])

    def test_should_point_from_code_only_to_documents_that_exist(self):
        pointers, broken = 0, []
        for path in code_files():
            for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                for name in POINTER.findall(line):
                    pointers += 1
                    if not (REPOSITORY / name).is_file():
                        broken.append(f"{path.relative_to(REPOSITORY)}:{number}: {name}")
        self.assertGreater(pointers, 0)
        self.assertEqual(broken, [])


if __name__ == "__main__":
    unittest.main()
