# Commands, tests and adding your own parts

## Commands

    python3 trio.py pitch ~/my-study                     # let them propose questions
    python3 trio.py run ~/my-study --rounds 3
    python3 trio.py say ~/my-study "message" [--to claude]
    python3 trio.py say ~/my-study "reply" --answer ID    # use the ID printed with the question
    python3 trio.py off ~/my-study claude                # and: on
    python3 trio.py jobs ~/my-study                      # experiments that wait for you
    python3 trio.py approve ~/my-study JOB
    python3 trio.py decline ~/my-study JOB [--reason "..."]
    python3 trio.py status ~/my-study
    python3 trio.py usage [DIR] YYYY-MM-DD [--ai claude]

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
