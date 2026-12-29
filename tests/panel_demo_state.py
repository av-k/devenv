#!/usr/bin/env python3
"""Builds a demo state folder for a manual look at the owner panel: python3 tests/panel_demo_state.py EMPTY_FOLDER

It makes a small workspace and the state folder of seven fake sessions, holds the locks of five of them, prints the
command that starts the panel on it, and waits until it is stopped. The panel tests build their folders with the
same class, and small stand-ins for the files of the page.
"""

import datetime
import fcntl
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import threading

REPOSITORY = Path(__file__).resolve().parent.parent
OWNER_ASK = REPOSITORY / "panel" / "owner-ask"
PANEL_ADDON = REPOSITORY / "panel" / "panel-addon"
PANEL = REPOSITORY / "panel" / "devenv-panel"
RECORDER = REPOSITORY / "panel" / "devenv-host-run"
# As devenv-panel gives them to the panel.
RECORDER_WORDS = (sys.executable, "-I", "-B", "-S", str(RECORDER))
SLUG = "shop-1a2b3c4d"
PROCESS_TIMEOUT_SECONDS = 30
FIRST_START = datetime.datetime(2026, 12, 24, 12)


class FakeState:
    """The state folder of one workspace as the launcher makes it (devenv: setup_panel), and the workspace."""

    def __init__(self, root):
        self.root = Path(root)
        self.workspace = self.root / "workspace" / "shop"
        self.workspace.mkdir(parents=True)
        self.state = self.root / "state"
        self.folder = self.state / SLUG
        # The path only: `build` writes the file.
        self.allowlist = self.root / "allowlist.txt"
        for folder in (self.state, self.folder, self.folder / "sessions", self.folder / "settings"):
            folder.mkdir(mode=0o700)
        self.sessions = []

    def start_session(self, agent="claude", number=1, role="", connected=True, has_gh_switch=False):
        """The start folders get times one minute apart, in the order of the calls."""
        session = FakeSession(self, agent, number, role, len(self.sessions), has_gh_switch)
        self.sessions.append(session)
        if connected:
            session.connect()
        return session

    def close(self):
        for session in self.sessions:
            session.disconnect()


class FakeSession:
    def __init__(self, state, agent, number, role, position, has_gh_switch):
        self.name = f"devenv-{SLUG}-{agent}-{number}"
        started = FIRST_START + datetime.timedelta(minutes=position)
        self.start = f"{self.name}.{started:%Y%m%dT%H%M%SZ}.{position:08x}"
        self.folder = state.folder / "sessions" / self.start
        self.requests = self.folder / "requests"
        self.cards = self.requests / "cards"
        self.done = self.requests / "done"
        self.status = self.requests / "status"
        self.answers = self.folder / "answers"
        for folder in (self.folder, self.requests, self.cards, self.done, self.status, self.answers):
            folder.mkdir(mode=0o700)
        self.lock = self.folder / "alive.lock"
        self.lock.touch(0o600)
        self._held = None
        (self.folder / "session").write_text(
            f"format=1\nstart={self.start}\nname={self.name}\nagent={agent}\nrole={role}\n"
            f"workdir={state.workspace}\nimage=devenv\nstarted={started:%Y-%m-%dT%H:%M:%SZ}\n"
            + ("gh_auto=1\n" if has_gh_switch else ""), encoding="utf-8")
        # What the container sees under /run/devenv/panel.
        self.panel_dir = state.root / "mounts" / self.start
        self.panel_dir.mkdir(parents=True)
        for name, target in (("requests", self.requests), ("answers", self.answers),
                             ("settings", state.folder / "settings")):
            (self.panel_dir / name).symlink_to(target)

    def connect(self):
        self._held = os.open(self.lock, os.O_RDWR)
        fcntl.flock(self._held, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def disconnect(self):
        if self._held is not None:
            os.close(self._held)
            self._held = None

    def owner_ask_command(self, *arguments):
        return [sys.executable, "-I", str(OWNER_ASK), *arguments, "--panel-dir", str(self.panel_dir)]

    def panel_addon_command(self, *arguments):
        return [sys.executable, "-I", str(PANEL_ADDON), *arguments, "--panel-dir", str(self.panel_dir)]

    def report(self, addon_id, state, summary=""):
        """Reports with panel-addon, which needs a panel that has announced itself."""
        subprocess.run(self.panel_addon_command("report", addon_id, state, summary), check=True,
                       timeout=PROCESS_TIMEOUT_SECONDS)

    def submit(self, **fields):
        """Sends a card with owner-ask and returns its id."""
        run = subprocess.run(self.owner_ask_command("submit"), input=json.dumps(fields), stdout=subprocess.PIPE,
                             text=True, encoding="utf-8", check=True, timeout=PROCESS_TIMEOUT_SECONDS)
        return run.stdout.split("\n", 1)[0]

    def close_card(self, card_id, reason="answered-in-chat"):
        subprocess.run(self.owner_ask_command("close", card_id, "--reason", reason), stdout=subprocess.DEVNULL,
                       check=True, timeout=PROCESS_TIMEOUT_SECONDS)


CHOICE_CARD = {
    "kind": "choice", "title": "How to keep the old click prices",
    "question": "Old campaigns have no fixed click price.\nWhat do we do at the next billing run?",
    "options": [
        {"label": "Fix today's price", "leads_to": "One write per campaign. Customer bills do not change."},
        {"label": "Use the price list", "leads_to": "No write. The price can change with a new price list."},
        {"label": "Ask the product manager", "leads_to": "The task waits for the answer."}],
    "recommended": 1, "undo": "Yes: a separate script can remove the stored price.", "blocking": True,
    "why_now": "Two sessions wait for it.", "ticket": "T-12", "details": "docs/T-12-price-lock/OPTIONS.md",
    "wake": "waiter"}
STOP_CARD = {
    "kind": "stop", "title": "Allow the commit", "question": "The changes are ready and checked. Make the commit?",
    "blocking": True, "why_now": "The commit holds the pull request.", "ticket": "T-9", "wake": "waiter"}
HTML_CARD = {
    "kind": "text", "title": "<img src=x onerror=alert(1)>",
    "question": "Write the German text of the button <b>that extends</b> a campaign.", "blocking": False,
    "ticket": "T-9", "wake": "waiter"}
CONFIRM_CARD = {
    "kind": "confirm", "title": "Remove the temporary collection in the test database",
    "question": "After the check the collection reports_tmp is left, in the test database only. Remove it?",
    "options": [{"label": "Yes, remove it", "leads_to": "The test database is clean."},
                {"label": "No, keep it", "leads_to": "The collection stays until the next load of the test data."}],
    "undo": "No, but the data can be made again.", "blocking": False, "ticket": "T-7", "wake": "next-message"}
HOST_RUN_CARD = {
    "kind": "host-run", "title": "Run the integration tests",
    "question": "The tests need the containers on the host. Run the command in a host terminal.",
    "script": "docs/T-7-reports/logs/itests-reports.sh", "blocking": True,
    "why_now": "Without this run the task does not reach the review.", "ticket": "T-7", "wake": "waiter"}
SEED_CARD = {
    "kind": "host-run", "title": "Load the test data again",
    "question": "The export of yesterday changed the test data. Run the command in a host terminal.",
    "script": "docs/T-7-reports/logs/seed.sh", "blocking": False, "ticket": "T-7", "wake": "waiter"}
CHECK_CARD = {
    "kind": "host-run", "title": "Check that the containers answer",
    "question": "The check needs the containers on the host. Run the command in a host terminal.",
    "script": "docs/T-7-reports/logs/check.sh", "blocking": False, "ticket": "T-7", "wake": "waiter"}
NOTE_CARD = {
    "kind": "note", "title": "The staging check is over",
    "question": "All three staging checks passed. Nothing to decide.", "blocking": False, "wake": "next-message"}

TICKETS = {
    "devenv__workflow-improvements": """\
# Workflow improvements

> **Status (2026-12-24)**
>
> - **State.** working: slice S1 of the owner panel
> - **Waiting for.** none
> - **Next.** The checks of the page

## Work

| Item | State | Next | Evidence |
| --- | --- | --- | --- |
| OP-1. Slice S1 of the owner panel | working | The state module and the server | BUILD-PLAN-S1.md |
| OP-0. Plan after the feedback | review | One decision at a time | PLAN.md section 7 |
| UX-5. Session self-test | verifying | A Codex session started by the launcher | 69 tests |
| 6. Memory clean-up | done | | item 6 below |
| 6a. Ticket summary script | done | | tickets-summary/ |
""",
    "T-12-price-lock": """\
# T-12 Price lock

> **Status (2026-12-24)**
>
> - **State.** review: both pull requests are open
> - **Waiting for.** owner: the answer about the old click prices
> - **Next.** The merge
""",
    "T-7-reports": """\
# T-7 Reports

> **Status (2026-12-24)**
>
> - **State.** blocked: no containers in the session
> - **Waiting for.** ci: the test run
> - **Next.** Read the log of the test run
""",
    "T-1-old-notes": "# T-1\n\nNotes from before the status block.\n",
}
# With one line that the filter reads otherwise than it looks.
DEMO_ALLOWLIST = """\
# Hosts the sessions may reach. One per line.

# --- Shop ---
shop.example.com
api.shop.example.com  # the prices
192.0.2.0/24

# --- Reports ---
reports.example.com
# old-reports.example.com
198.51.100.7 198.51.100.8

# --- Office ---
192.168.10.0/24
reports.example.com
"""
# What the owner starts on the host. The runner is a small stand-in for the one of a real workspace.
HOST_RUN_TEMPLATE = "bash {workspace}/.agents/hostrun/run.sh {script}"
HOST_FILES = {
    ".agents/hostrun/run.sh": 'cd "$(dirname "$0")/../.." && exec bash "$1"\n',
    HOST_RUN_CARD["script"]: "exit 0\n",
    SEED_CARD["script"]: "exit 3\n",
    CHECK_CARD["script"]: "exit 0\n",
}
ADDONS = {
    "selftest": """\
title=Session self-test
title.ru=Самопроверка сессии
what=Shows that the guard rails and the rules of a session are in place. It changes nothing.
what.ru=Показывает, что защита и правила в сессии на месте. Ничего не меняет.
agents=claude,codex,agy
configured=always there
configured.ru=всегда доступно
status=session
order=20
""",
    "baseline": """\
title=Baseline of owner load
what=Counts how much the agents write to the owner. The numbers go into one file.
agents=claude
configured=on request
switch=yes
order=40
""",
    "reports": """\
title=Daily reports
title.ru=Ежедневные отчёты
what=Writes one page about the finished work at the end of a session.
agents=claude,codex
switch=yes
status=session
order=60
""",
}


def write_page_files(folder, registry):
    """Every file that the server wants for these units, with its own name as the text; returns the folder."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(REPOSITORY / "panel"))
    from devenv_panel.server import SCRIPTS_MARKER, STYLES_MARKER, static_files

    for name, _ in static_files(registry).values():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(f"stand-in for {name}\n")
    page = [b'<html lang="__LANG__">', STYLES_MARKER, SCRIPTS_MARKER, b""]
    (folder / "index.html").write_bytes(b"\n".join(page))
    return folder


def write_workspace(workspace):
    for ticket, text in TICKETS.items():
        folder = workspace / "docs" / ticket
        folder.mkdir(parents=True)
        (folder / "CONTEXT.md").write_text(text, encoding="utf-8")
    addons = workspace / ".agents" / "addons"
    addons.mkdir(parents=True)
    for addon_id, text in ADDONS.items():
        (addons / f"{addon_id}.conf").write_text(text, encoding="utf-8")
    for name, text in HOST_FILES.items():
        (workspace / name).parent.mkdir(parents=True, exist_ok=True)
        (workspace / name).write_text(text, encoding="utf-8")


def owners_panel(state):
    """The panel's own code, for what the owner does on the page."""
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(REPOSITORY / "panel"))
    from devenv_panel.state import Panel

    return Panel(str(state.folder), str(state.workspace), units=(), host_run=HOST_RUN_TEMPLATE,
                 recorder=RECORDER_WORDS)


def answer_first_option(panel, session, card_id):
    """The page then shows the card as sent."""
    from devenv_panel.cards import card_digest

    digest = card_digest((session.cards / f"{card_id}.json").read_bytes())
    panel.answer({"start": session.start, "card": card_id, "card_sha256": digest, "choice": 1})


def run_on_host(panel, session, card_id):
    """Pastes the command of the card into a shell, as the owner does. The recorder in it makes the record."""
    entry = next(entry for entry in panel.read_state()["cards"]
                 if (entry["start"], entry["id"]) == (session.start, card_id))
    subprocess.run(["bash", "-c", entry["host_command"]], stdin=subprocess.DEVNULL, timeout=PROCESS_TIMEOUT_SECONDS)


def turn_off(panel, path):
    """The owner's click on "Off" for the description in `path`."""
    from devenv_panel.cards import card_digest

    panel.set_switch({"id": path.stem, "on": False, "seen": card_digest(path.read_bytes())})


def turn_off_and_change(state, panel, addon_id):
    """The page then says that the description changed after the click."""
    path = state.workspace / ".agents" / "addons" / f"{addon_id}.conf"
    turn_off(panel, path)
    with path.open("a", encoding="utf-8") as stream:
        stream.write("what.ru=Считает, сколько агенты пишут владельцу.\n")


def turn_off_and_remove(state, panel, addon_id):
    """The page then shows the stored value without a description."""
    path = state.workspace / ".agents" / "addons" / f"{addon_id}.conf"
    path.write_text("switch=yes\n", encoding="utf-8")
    turn_off(panel, path)
    path.unlink()


def build(root):
    state = FakeState(root)
    write_workspace(state.workspace)
    state.allowlist.write_text(DEMO_ALLOWLIST, encoding="utf-8")
    claude = state.start_session("claude", has_gh_switch=True)
    codex = state.start_session("codex", role="review checkout")
    agy = state.start_session("agy")
    for card in (CHOICE_CARD, STOP_CARD, HTML_CARD):
        claude.submit(**card)
    for card in (HOST_RUN_CARD, CONFIRM_CARD, NOTE_CARD):
        codex.submit(**card)
    agy.submit(**{**CHOICE_CARD, "title": "How often to retry the budget service", "blocking": False})
    panel = owners_panel(state)
    panel.announce()
    claude.report("selftest", "ok", "12 checks passed")
    agy.report("selftest", "fail", "2 of 12 checks failed: the guard of the main branch, the git hooks")
    turn_off_and_change(state, panel, "baseline")
    turn_off_and_remove(state, panel, "old-tool")
    agy.disconnect()
    answered = codex.submit(**{**CONFIRM_CARD, "title": "Keep the old export format"})
    answer_first_option(panel, codex, answered)
    # The first host-run card has no run, this one ended with 3, and the next one ended with 0 and is closed.
    run_on_host(panel, codex, codex.submit(**SEED_CARD))
    checked = codex.submit(**CHECK_CARD)
    run_on_host(panel, codex, checked)
    codex.close_card(checked)
    # Sessions without a card: the Activity tab cannot tell what they do. The first has an image without the switch for
    # `gh`, the switch of the next one is on, and the lost one still has the permission.
    state.start_session("claude", number=2, role="write the docs")
    allowed = state.start_session("claude", number=3, has_gh_switch=True)
    state.start_session("shell", has_gh_switch=True)
    lost = state.start_session("claude", number=4, has_gh_switch=True)
    for session in (allowed, lost):
        panel.set_gh_auto({"start": session.start, "on": True})
    lost.disconnect()
    return state


def panel_command(state):
    return ["python3", "-I", str(PANEL), "--workspace", str(state.workspace), "--state", str(state.state),
            "--slug", SLUG, "--allowlist", str(state.allowlist), "--host-run", HOST_RUN_TEMPLATE]


def main(arguments):
    if len(arguments) != 1 or arguments[0].startswith("-"):
        print(__doc__, file=sys.stderr)
        return 2
    root = Path(arguments[0]).resolve()
    if root.exists() and any(root.iterdir()):
        print(f"not an empty folder: {root}", file=sys.stderr)
        return 2
    state = build(root)
    print("Five sessions are connected until this script is stopped. Start the panel with:")
    print(shlex.join(panel_command(state)), flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print()
    finally:
        state.close()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
