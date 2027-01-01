# Commands, tests and adding your own parts

## Commands

    python3 trio.py pitch ~/my-study                     # let them propose questions
    python3 trio.py run ~/my-study --rounds 3
    python3 trio.py pause ~/my-study                     # let this round finish and pause new rounds
    python3 trio.py say ~/my-study "message" [--to claude]
    python3 trio.py say ~/my-study "reply" --answer ID    # use the ID printed with the question
    python3 trio.py off ~/my-study claude                # and: on
    python3 trio.py jobs ~/my-study                      # experiments that wait for you
    python3 trio.py approve ~/my-study JOB
    python3 trio.py decline ~/my-study JOB [--reason "..."]
    python3 trio.py replace ~/my-study OLD NEW
    python3 trio.py status ~/my-study
    python3 trio.py usage [DIR] YYYY-MM-DD [--ai claude]

Use the test IDs from `jobs` for `replace`. OLD must still be waiting in that study,
with no previous approval, start or result. NEW must come from a later round in the same study.
It can still be waiting under the same conditions or have finished with verified files. Trio refuses the change
if it cannot read the new request or the test needs a correction. The command keeps OLD in the
history and leaves NEW to follow its own approval rules.

`usage` compares averages per AI call before and since local midnight on that date. Omit DIR for
all studies. It reads only Trio's `usage.jsonl`. Minutes count time spent in calls, including calls
that ran together. New input excludes reported cache writes and reads. A dash means no measurement,
and an asterisk means only some calls reported that count. Older calls without a step name appear as
`other`.

If a write is interrupted, Trio shows the complete lines and says that `usage.jsonl`, `.trio/talk.jsonl` or
`.trio/messages.jsonl` is damaged. If the last line is the broken one, Trio saves it beside the file before it adds
anything, with `.damaged` at the end of its name, and a number if there is one already. No new round starts while `usage.jsonl` has a gap. To repair it, stop Trio, keep a
copy, put the missing line back if you can, and move the `.damaged` files out of that folder.

Model names are in `.trio/config.toml` in each study. The defaults are what one person's plans offered in December 2026,
so you may have to change them, there or under Settings.

Before installing, copy the program and all saved state, including every study, Studio and shared settings.
To go back, restore the program and all saved state together from that copy.

## Decisions and next steps

    python3 trio.py answer DIR FAULT "Use both groups."
    python3 trio.py next DIR "Wait for more examples." --rests
    python3 trio.py next DIR "Gemini checks the counts." --nothing-planned
    python3 trio.py next DIR "Gemini repairs the faults, then GPT checks them." --short "Gemini repairs faults"

Use the fault ID from the study. An answer closes just that question and records who answered and when.
It reaches the next round and clean-up without sending a message, starting work or approving a test.
A next step is a note. With `--rests` the study appears under **Resting studies** until a round begins.
Use `--nothing-planned` to show a note under **Nothing planned**. You can use both flags together.
Use `--short` (at most 60 characters) for a shorter line on Home while keeping the full note on Research.
Replace the note without a flag to clear that mark, or give `""` as the text to remove the note entirely.

    python3 trio.py main-result NAME "Can't tell" "Too few seeds grew." --from JOB --checked "Counted again by GPT and Gemini" --open "Only one tray."

The study and Home show the same result until the named test or file changes. Both notes are optional.

    python3 trio.py how-far STUDY                                # show all six steps and their sources
    python3 trio.py how-far STUDY 5 now "Choosing fresh material" --by Helper
    python3 trio.py how-far STUDY 5 auto                         # read the records again

Use `done`, `now`, `again`, `ready` or `later` to fill gaps in the record without approving anything.
Trio can read the main test named in `recount_of`, `second_model_for` or `final_for` in an experiment entry and looks for the shareable write-up in `PAPER.md`.

## Queue notes

`python3 trio.py queue list` shows the queue and studies. A note records a plan. It never gives approval or starts a command.

    python3 trio.py queue add gpt "Check the counts" --study NAME --minutes 20 --from 23:00 --by person
    python3 trio.py queue add card "Try another sample" --after ID --needs yes
    python3 trio.py queue move ID
    python3 trio.py queue move ID --after OTHER_ID
    python3 trio.py queue remove ID
    python3 trio.py planned add --who gpt --where NAME "Count again" --when 23:00 --by-itself
    python3 trio.py row DIR JOB --request REQUEST --starts "once the card is quiet"

Use the printed note ID. Workers are `card`, `gpt`, `gemini`, `claude` and `trio` (including processor work and downloads).
Omit `--study` for Trio itself. A clock time means its next occurrence in local time. You can also give a date
with `YYYY-MM-DDTHH:MM`. After an hour without a start the note says overdue. Moving a note without
`--after` puts it first. Move dependent notes first if you need to remove their predecessor.

When starting work [beside the rounds](research.md#work-beside-the-rounds), put `--entry ID` before `--` in the
usual command. The worker and study must match. The note follows that run through success, failure or interruption.
Use `--now WHO` to name who begins and `python3 trio.py beside-step WHO "what it does now"` inside the running command
to update who works right now, and `--short` (at most 60 characters) for a shorter Home line.
Use `row DIR JOB` to see the request. Record it only after the person approves that exact test.
Without `--starts`, the approved test waits for the person to start it. Use `--starts` or `--by-itself`
only when another program will start the work. Neither option starts or schedules anything.

The authenticated `GET /tables` returns `Home.tables()`. Use text nodes for every string. Each worker has
`now`, `then`, `ask` (needs a yes) and `other` (finished, overdue, blocked or unknown). Dates are Unix seconds,
unknown times and progress are null, and an empty duration means there is no estimate.

## The window on Windows

On Windows, `python3 trio.py shortcut` puts "Trio" with its picture on the desktop and into
the Start menu. It opens the page in a Chrome window without tabs, and brings that window to the front if it is open
already. `python3 trio.py ui --tab` opens it as a normal tab. To pin it, right-click "Trio" in the Start menu and
choose "Pin to taskbar". Don't pin the open window, because its address works only once.

## Tests

The tests use small stand-in programs instead of the real AIs, so they need no plan and no internet. Run them on Linux or WSL2:

    python3 tests/test_trio.py         # Research, the page and its protections
    python3 tests/test_studio.py       # the switcher, Studio's storage, reviews, limits
    python3 tests/test_appearance.py   # the day and night looks
    python3 tests/test_pages.py        # small parts of the pages
    python3 tests/test_records.py      # shared files, limits and approvals
    python3 -m unittest discover -s tests -p 'test_loop*.py'    # the film loop
    python3 tests/test_production.py   # the film loop's making and joining

One test of the film loop needs FFmpeg and is skipped without it. The checks of the pages' own scripts need Node.

Only the optional Claude credit steps need a Python package. Everything else uses the standard library.

## Adding a maker to Studio

A maker is one way to make a picture, clip, sound or scene. Write one small file in `makers/` and name it in
`makers/__init__.py`. That file says how.

## Adding a workspace

Register a trusted mode in `workspaces.MODES`, add its Python module to
`workspaces.FILES` for reload detection and include `{{SWITCHER}}` in the
page. Use the existing nonce and key placeholders. Each mode receives its own
directory, the shared CLI runner, model choices, edit lock, turn and budget
callbacks. Its service implements `get`, `do`, `busy` and `close`, and `front`, which gives its
card for the Home page in the same shape as the others (see `front.py`). Its endpoints
are `/<key>` and `/api/<key>`. Keep user inputs out of paths and shell commands.
