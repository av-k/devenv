# Workspace tools on the owner panel

After this guide you can show your own tool on the panel, with a switch and a report.

A *workspace tool* is a tool of your project that has a description file in `.agents/addons/`. The
[owner panel](owner-panel.md) shows it on the **Add-ons** tab. The tab, the folder and the command
`panel-addon` keep the name "addons". They have nothing to do with the image add-ons of `--with`.

Two rules hold for every workspace tool:

- A switch is a wish. The panel turns nothing on or off by itself.
- A report is what a session says. It proves nothing and permits nothing.

## The description file

Each tool has one file, `.agents/addons/<id>.conf`. For example `.agents/addons/selftest.conf`:

```ini
# lines of key=value
title=Session self-test
what=Checks that the rules of a session are in place. It changes nothing.
agents=claude,codex,agy
configured=always there
order=20
```

| Key | Value |
| --- | --- |
| `title`, `what`, `configured` | Free text; each takes a Russian variant, such as `title.ru` |
| `agents` | A list of `claude`, `codex` and `agy` |
| `order` | A number from 0 to 9999; 1000 by default |

The id is made of lowercase letters, digits and `-`, at most 40, and does not start with `-`. The
id `inbox` belongs to the panel. Nothing runs or sources these files. They cannot name a command, a
link or a default value.

Three more keys are optional:

| Key | Value | Meaning |
| --- | --- | --- |
| `switch` | `yes` | The tool gets a switch with three positions: by default, on, off |
| `status` | `session` | The tab shows what each session reports for this id |
| `format` | `1` | The format of the file. The panel does not use a file with another one |

The panel looks at 200 names in the folder at most and uses at most 50 files of 8 KiB, with 400
characters for a value. All descriptions and stored switches together may take 256 KiB. When
something is left out, a notice says that there are too many. A file that breaks a rule is not used
and becomes a notice. An unknown key only gives a warning in the row of the tool.

## The switch

*By default* means that nothing is stored and the tool decides. Only your click stores a value. It
goes to `settings/addons.json` on the host, for all sessions of the project directory. They can read
it. They cannot change it, as long as the project directory and the state folder do not lie in one
another.

*On* and *off* are for the description as the page showed it to you. The page sends its SHA-256 with
the click. When a session changed the file after your look, the panel refuses the click
(`description-changed`), stores nothing and shows the new text. When the file is gone, cannot be
used or asks for no switch any more, it refuses with `no-such-switch`. The panel stores that SHA-256
with the value, so the tab can say that the description changed after your click. A click on *by
default* needs no description.

A stored value stays visible until you set *by default*. It also stays when the description
changes, asks for no switch or is gone, because the tool can still read the value. Without a
description that asks for a switch you can only set *by default*. The panel keeps at most 100
values. The oldest without such a description go first.

## Reports

A session can write any report itself, also without running the tool. A report has one of the
states `ok`, `warn`, `fail` and `running`, a time, and a summary of at most 200 characters.

The panel shows the last report of each session that it lists: a connected one, or one with a card
that waits. Under the reports, the row of a tool names the connected sessions that have no usable
report. The line covers the sessions that the panel shows: those of the agents that the tool names
in `agents` (of every agent when it names none), and shell sessions. The line is missing when all of
them have reported, and when the panel cannot name them all. A session of an older image cannot
send a report, and two starts of one session name look the same.

In one read the panel looks for at most 1000 files, one for each listed session and each tool with
`status=session`. It takes at most 300 of them, of at most 4 KiB each, and at most 96 KiB of
reports together. Over a limit, a notice says that there are too many, and the row of a tool says
when reports of it were left out.

## How a tool reads its switch and reports

The image has the command `panel-addon` for this. `ID` is the name of the description file without
`.conf`.

| Command | What it does |
| --- | --- |
| `panel-addon switch ID` | Prints `on`, `off` or `unset` (by default) |
| `panel-addon report ID STATE [SUMMARY]` | Replaces the last report of this session for `ID` |

| Exit code | `switch` | `report` |
| --- | --- | --- |
| 0 | On | Written |
| 1 | Off | The file could not be written |
| 2 | Unset: use your own default | Wrong arguments, or a bad summary |
| 3 | Cannot tell | No panel here, or too old for reports |

A summary is bad when it is too long or holds a control character. `switch` ends with 3 when there
is no panel, the settings cannot be read or the arguments are wrong.

A guard must stay on when `switch` ends with 3, or with any code that is not in this table. For a
tool that is on by default, `selftest` is an example id:

```bash
status=0
panel-addon switch selftest >/dev/null 2>&1 || status=$?
if [ "$status" -eq 1 ]; then
    exit 0                       # only a clear "off" turns it off
fi
panel-addon report selftest running || true
```

`panel-addon` does not know whether `devenv panel` runs at the moment. It checks no description: a
report for an id without `status=session` is written and not shown. The switch `inbox` belongs to
`owner-ask`; when it is unset, it is on.

A tool can also report from the [start program](../README.md#the-start-program) of the project.
