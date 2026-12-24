# Example files of the owner panel

The formats and limits are in `panel/devenv_panel/cards.py`. The tests of the module, of the panel and of the page
use these files. A card file is read as bytes: an answer names the SHA-256 of them, so a change to a
`card-*.json` file, even a blank, needs the new digest in the answers to it.

`card-<kind>.json` is a valid card, `answer-<kind>*.json` fits the card of its kind, and each `invalid-*` file
breaks one rule. `invalid-answer-<kind>-<rule>.json` answers `card-<kind>.json`.

`addons/*.conf` are the add-on descriptions behind `state-example.json`, which names the SHA-256 of those with a
switch: a change to one needs the new digest there.

## Valid cards

- `card-choice.json`: two options, a recommended one, every optional text
- `card-confirm.json`: two options, not blocking
- `card-text.json`: a question of two lines, `wake: next-message`
- `card-host-run.json`: a script for the host; takes no answer
- `card-stop.json`: a hard stop; takes no answer
- `card-note.json`: takes only "seen"
- `card-choice-html-title.json`: HTML in the title, the question and an option: a page must show it as text
- `card-choice-agent.json`: a card that names its `agent`

## Answers

- `answer-choice.json`: a choice and a text
- `answer-choice-text-only.json`: a text in place of a choice
- `answer-confirm.json`: a choice
- `answer-text.json`: a text
- `answer-note.json`: seen
- `stale-answer-choice-other-digest.json`: right in shape, the digest of another file: `owner-ask` and the panel do not take it

## Closing notes

- `closing-taken.json`: the session took the answer
- `closing-answered-in-chat.json`: answered in the terminal
- `closing-withdrawn.json`: no longer needed

## Invalid: the file

- `invalid-card-not-utf8.json`: not UTF-8
- `invalid-card-broken-json.json`: not JSON
- `invalid-card-two-objects.json`: more than one value
- `invalid-card-not-an-object.json`: a list
- `invalid-card-not-a-json-number.json`: `NaN`
- `invalid-card-number-not-finite.json`: `1e999`, which reads as infinity
- `invalid-card-too-large.json`: over 64 KiB
- `invalid-card-too-deep.json`: nested too deeply
- `invalid-card-key-twice.json`: a key twice
- `invalid-card-option-key-twice.json`: a key twice in an option

## Invalid cards: keys and kinds

- `invalid-card-unknown-key.json`: a key outside the table
- `invalid-card-format-2.json`: another format
- `invalid-card-format-boolean.json`: `true` is not the number 1
- `invalid-card-id-pattern.json`: an id in another form
- `invalid-card-created-pattern.json`: a time in another form
- `invalid-card-created-no-such-day.json`: a month 13
- `invalid-card-kind-unknown.json`: an unknown kind
- `invalid-card-missing-title.json`: no title
- `invalid-card-missing-wake.json`: no `wake`
- `invalid-card-blocking-not-boolean.json`: `blocking` is a number
- `invalid-card-wake-unknown.json`: an unknown `wake`

## Invalid cards: texts

- `invalid-card-title-number.json`: a number in place of a text
- `invalid-card-title-empty.json`: blanks only
- `invalid-card-title-too-long.json`: over 120 characters
- `invalid-card-title-line-feed.json`: a line feed outside `question`
- `invalid-card-title-direction-mark.json`: U+202E
- `invalid-card-title-isolate-mark.json`: U+2067
- `invalid-card-title-half-surrogate.json`: half of a surrogate pair
- `invalid-card-question-too-long.json`: over 2000 characters
- `invalid-card-question-control-character.json`: a tab
- `invalid-card-undo-too-long.json`: over 300 characters
- `invalid-card-why-now-too-long.json`: over 200 characters
- `invalid-card-ticket-too-long.json`: over 80 characters
- `invalid-card-details-too-long.json`: over 300 characters
- `invalid-card-agent-too-long.json`: over 40 characters
- `invalid-card-agent-number.json`: a number in place of a text
- `invalid-card-agent-empty.json`: an empty text
- `invalid-card-agent-direction-mark.json`: U+202E

## Invalid cards: options and `recommended`

- `invalid-card-choice-without-options.json`: a choice without options
- `invalid-card-choice-one-option.json`: one option
- `invalid-card-choice-five-options.json`: five options
- `invalid-card-confirm-three-options.json`: three options on `confirm`
- `invalid-card-options-not-a-list.json`: a text in place of the list
- `invalid-card-option-not-an-object.json`: a text as an option
- `invalid-card-option-unknown-key.json`: a third key in an option
- `invalid-card-option-without-leads-to.json`: no `leads_to`
- `invalid-card-option-label-too-long.json`: over 80 characters
- `invalid-card-option-leads-to-too-long.json`: over 300 characters
- `invalid-card-option-label-line-feed.json`: a line feed in a label
- `invalid-card-text-with-options.json`: options on `text`
- `invalid-card-note-with-options.json`: options on `note`
- `invalid-card-recommended-zero.json`: below 1
- `invalid-card-recommended-out-of-range.json`: over the number of options
- `invalid-card-recommended-boolean.json`: `true` is not a number
- `invalid-card-recommended-not-whole.json`: 1.0
- `invalid-card-recommended-without-options.json`: `recommended` on `text`

## Invalid cards: `script`

- `invalid-card-host-run-without-script.json`: no script
- `invalid-card-text-with-script.json`: a script on another kind
- `invalid-card-script-absolute.json`: an absolute path
- `invalid-card-script-parent-part.json`: a `..` part
- `invalid-card-script-dot-part.json`: a `.` part
- `invalid-card-script-leading-dash.json`: the path starts with `-`
- `invalid-card-script-part-leading-dash.json`: a part starts with `-`
- `invalid-card-script-hidden-part.json`: a part starts with `.`
- `invalid-card-script-not-sh.json`: not a `.sh` file
- `invalid-card-script-space.json`: a blank in the path
- `invalid-card-script-too-long.json`: over 300 characters

## Invalid answers

- `invalid-answer-choice-not-an-object.json`: a text
- `invalid-answer-choice-key-twice.json`: a key twice
- `invalid-answer-choice-format-2.json`: another format
- `invalid-answer-choice-format-boolean.json`: `true` is not the number 1
- `invalid-answer-choice-unknown-key.json`: a key outside the format
- `invalid-answer-choice-other-card.json`: the id of another card
- `invalid-answer-choice-digest-pattern.json`: not 64 hex digits
- `invalid-answer-choice-answered-pattern.json`: not a time
- `invalid-answer-choice-without-answered.json`: no time
- `invalid-answer-choice-nothing-chosen.json`: no choice and no text
- `invalid-answer-choice-out-of-range.json`: no such option
- `invalid-answer-choice-boolean.json`: `true` is not a number
- `invalid-answer-choice-without-label.json`: a choice without its label
- `invalid-answer-choice-label-without-choice.json`: a label without a choice
- `invalid-answer-choice-other-label.json`: the label of another option
- `invalid-answer-choice-with-seen.json`: `seen` on a choice card
- `invalid-answer-choice-text-empty.json`: blanks only
- `invalid-answer-choice-text-too-long.json`: over 2000 characters
- `invalid-answer-choice-text-line-feed.json`: a line feed
- `invalid-answer-choice-text-direction-mark.json`: U+202E
- `invalid-answer-text-with-choice.json`: a choice on a text card
- `invalid-answer-text-without-text.json`: no text on a text card
- `invalid-answer-note-with-text.json`: a text on a note
- `invalid-answer-note-without-seen.json`: no `seen`
- `invalid-answer-note-seen-false.json`: `seen` is false
- `invalid-answer-stop-answered.json`: a `stop` card takes no answer
- `invalid-answer-host-run-answered.json`: a `host-run` card takes no answer

## Invalid closing notes

- `invalid-closing-format-2.json`: another format
- `invalid-closing-unknown-key.json`: a key outside the format
- `invalid-closing-without-reason.json`: no reason
- `invalid-closing-reason-unknown.json`: an unknown reason
- `invalid-closing-card-not-an-id.json`: not a card id
- `invalid-closing-closed-pattern.json`: not a time
