# Trio

One local app, two workspaces. **Trio Research** investigates questions and checks
experiments. **Trio Studio** helps plan a film, compare alternative cuts and review
local video and audio. The same Python server runs both. Switch at the top of each
page while work continues in the other workspace.

Run `python3 trio.py ui` for the shared app. **Home** opens first: what waits for you, one card for
each workspace, what is left of each plan, what happened last and what this PC does. Existing study
folders, links and commands still work. For a first look at Studio, select **Trio
Studio → Try an example → Shot list**. This example needs no AI requests.

![A study's page during an audit. The study, the findings and the numbers in this picture are invented.](docs/screenshot.png)

*The study, the plan limits and everything the AIs say in this picture are invented.*

This is a personal project and an early version. It is not affiliated with, or endorsed by,
Anthropic, OpenAI or Google.

## How a Research round works

1. **Propose.** Each AI proposes the next step alone.
2. **Criticise.** Each attacks the others' proposals, without being told who wrote them.
3. **Discuss** (optional). Authors answer their critics, who may then change their scores. The
   best-scored proposal goes ahead, led by its author. When plans are within half a point of the best
   and all eligible authors have current five-hour readings, Trio favors those less than 10 percentage
   points behind the fullest window. Among those, or when readings are missing, the AI that has led
   least in all your studies goes first. A fix stays with the AI
   that did the work. The page says why an AI leads.
4. **Work.** The lead does it in its own copy of the study, with the objections in hand.
5. **Audit.** The others try to break it. Trio asks once more if an auditor names nothing it checked.
   An empty audit does not count. The page says when only one auditor checked the work.
   A fault stops the work if, in normal use, it could change
   a result, mislead you, lose data or touch safety. An unlikely one goes on the list of known faults.
   If the only fault is a sentence that says more than was shown, the author writes just that sentence again
   and Trio puts it in, without any other change. Who objected checks it. The summary of the round shows
   the old and the new sentence. Code, data, numbers and the plan never change this way.
   **Small first checks** get a gentler rule. Such a check only shows if something works or can be read. It
   gets audit objections only for harm, for a wrong description of what you approve, or for a likely fault that gives a wrong
   go-ahead nobody would notice. Everything else goes on the list of known faults, and has to be
   answered as soon as a pilot or a main run is handed in. A round is a small check only if you chose "Try again,
   smaller" and it hands in nothing but checks. If an auditor doubts it, the full rule holds. The
   page says which rule was used, and the numbers of such a check never count as a result.
6. **Fix.** Blocked work goes back to the lead, twice at most.
7. **Done.** Work that passes is merged. Work that does not is set aside on its own branch, and
   the page asks how to go on: try again smaller, one more fix of the same work, or something
   else. Accepting work with open notes takes a pass and only minor objections. Each blocking auditor
   must explicitly rule out harm or lost data.

Each study task starts with a short guide made from that copy and its commit. The AIs can
search `_trio/files.txt` and open the sources they judge. In `results/` and `data/`, the map
groups more than 12 files with the same extension in one folder. It lists up to 600 lines
and goes three folders deep under `results/`. The last line counts any files left out.

If a step needs an experiment, the AIs write a script for it. You read it and approve
or decline it. Trio runs the exact version the auditors checked and keeps its log.
The page says who passed it, who blocked it and whether you accepted the round with open notes.
It reads the original request even for an old round. If the record is missing or unreadable,
Trio refuses approval. If the request changes while you read it, Trio asks you to read it again.
If you decline, the AIs read your reason in the next round.

**Known faults** on a study's page lists what is not fixed: unlikely faults that did not stop the work,
and faults that were left when a round was set aside. "Fix it in the next round" hands one to the AIs as
your wish, and "Leave it" takes it off their list of things to fix. A fault counts as fixed only when an
auditor has checked it. One that becomes realistic later stops the work then. The approval of an
experiment names the known faults in its script.

**Clean up this list** works through the list without a round. One AI sorts the faults and another checks
that. What no longer matters is closed with a reason that can be checked, and you can open it again.
What only you can decide is marked for you. The rest is repaired in batches, first what could change a
conclusion, and an audit checks only these repairs. A repair that fails the check twice is taken back.
The others from its batch stay if they share no file with it and pass one more check on their own.
Otherwise the whole batch goes back. It adds no features and leaves the question, the design and the files of a running or waiting experiment
alone. If a repair changes how replies are counted, the saved replies are counted again beside the old
count, and the page says whether a result changes. It ends when the list is empty, after three passes, or
after a pass that closes less than it adds. While it runs, the list shows one state for each fault: waiting, being
fixed, repaired but not checked yet, being checked, fixed, no longer matters, or couldn't be fixed and why. On top
are how many are done, who works on them, and when it may end, from the steps of earlier clean-ups. **Also the small
remarks** lets it go on with what the auditors called minor, after the known faults, in up to six passes. By day it only takes a place that no round needs. You can also switch
it on for the studies you choose under "While I'm away". There, one place is kept for it if two or more
studies work at the same time, so that rounds do not crowd it out. The code is in `clean.py`.

**Let GPT repair now, others check later** is off by default. Switch it on for a paused study and press
**Clean up this list**, or let GPT use a free place while studies run by themselves.
GPT can repair up to eight faults in one step when they name separate files. Trio checks the actual
changed paths and tries the repairs individually if it cannot separate them. Repairs sharing a file
get separate checks. Each repair stays on `repairs-to-check` in the study's own repository. Even a fault GPT says is gone
stays open. Switching the option off or pressing **Go on** leaves the repairs there for checking.
Press **Check them now**, or let the next clean-up with two available AIs check them. Only what another
AI passes goes into the study. If a round has already fixed the fault, Trio drops the waiting repair.
If a repair no longer fits, the list says why.

**Keep fixing rounds that are set aside**, also under "While I'm away" and off by default, gives such a round
up to two extra fixes, one after another, until the time that you set. The same AI repairs what the auditors
named and the others check it again. Trio stops with that when an auditor says that harm or lost data is
possible, or does not say, and when an extra fix leaves an earlier fault unrepaired. Then the choice is yours,
and the report says why. It never accepts a round and never approves an experiment.

**A small first look instead.** A round can also try out one question before anybody builds a whole test for it. Such a
test takes at most 60 minutes, runs only in the protected area and is checked by one other AI. That auditor blocks
only for harm or lost data, a bug that would make the result wrong or unreadable, or a limit that it exceeds. Everything
else goes to the known faults, and there is one repair at most. Trio decides by itself what may count as a first look,
and if the auditor doubts it, the full rule holds. The page marks it "First look, not proof". It still needs your approval
to run. After three first looks at the same gap, the AIs have to fix the plan, change the question or drop the claim.

**The paper page and the logbook.** Each study keeps one page, `PAPER.json`: the question and why it matters, the claims
with their state (idea, seen in a first test, shown, ruled out) and evidence, other explanations, limits, and what is still
missing. The AI that leads a round keeps it, the others check it, and Trio compares its numbers with the saved results.
For "shown" or "ruled out", every cited test needs a finished main run, a plan fixed in `PLAN.md` beforehand,
two independent checkers and identifiable data unused by any earlier test. A failed test can document failure.
An inconclusive test can document that it could not tell. Changed or missing results need restoring.
The logbook has one entry for each test and each finished round, also for those that failed. Trio writes it,
and never changes an entry. On the page both are closed at first, with one line on what is new; a click opens them.
The code is in `paper.py`.

**Trio looks first.** Before an audit, Trio checks required files, Python compilation, the study's tests and the
entry for each new or changed script. A file that ran no test gets its own finding. Missing or unreadable required
files, compilation errors and missing entries block a pass even after repair. If fixes run out, Trio sets the round aside.
After a repair, an auditor sees what changed and checks its own earlier problems. If the
repairs were large, it gets the whole work again. The code is in `precheck.py`.

**Ask in the Gemini app**, under "Settings" and off by default, lets you do some of Gemini's steps by hand, because the
app has a limit of its own. When a check, a review of ideas or an idea comes up, Trio packs one text file with the
task, the study's texts and the changes. One click saves it, copies the question and opens gemini.google.com. You add
the file, ask, copy the answer and press "Take the answer". Trio checks its form and gives you a sentence to paste
back if something is missing. If you don't answer in the time you set, the step goes the usual way, or on without
Gemini. The file goes to Google, so look at what is in it before the first time. Trio takes out home folders, addresses,
keys and every line with a name that you list. The app can only read, so such a check is marked "couldn't run
anything", and it never counts alone. What it objects to is first tried by an AI that can run the work, and only what holds there
blocks. The report keeps the rest, with how it was tried. Trio never opens or clicks that page by itself. The code is in `byhand.py`.

**An app of its own.** On Windows, `python3 trio.py shortcut` puts "Trio" with its picture on the desktop and into
the Start menu. It opens the page in a Chrome window without tabs, and brings that window to the front if it is open
already. `python3 trio.py ui --tab` opens it as a normal tab. To pin it, right-click "Trio" in the Start menu and
choose "Pin to taskbar". Don't pin the open window, because its address works only once.

## What you need

- Linux, or Windows with WSL2. It was written and used on Ubuntu 24.04 under WSL2 only.
- Python 3.11 or later. Only the optional Claude credit steps need a Python package.
- `git`, `bubblewrap` and `socat`.
- The command-line tools `claude`, `codex` and `agy`, each signed in to an account that may
  use them. A round needs at least two of the three.

Before you start, check each company's current terms for using its tool from a script, and what
your plan allows. That is your responsibility, and the terms change. Rounds can use up a plan's
limits quickly. Trio removes environment variables that hold API keys before it starts the
tools. Also check saved credentials and paid overage settings in the providers'
own tools. Environment filtering alone cannot enforce a billing ceiling.

## Set up

    sudo apt-get install -y git bubblewrap socat
    git clone https://github.com/AldanaBRZ/trio.git
    cd trio

Install the three tools as their makers describe, open each once and sign in. Then:

    python3 trio.py doctor                 # gives each AI one tiny task
    python3 trio.py init ~/my-study        # makes a study
    python3 trio.py ui ~/my-study          # opens the page

Write your question in the study's `BRIEF.md`; [examples/brief.md](examples/brief.md) shows the
shape. Model names are in `.trio/config.toml` in the study. The defaults are what one person's
plans offered in December 2026, so you may have to change them, there or under Settings.

## Trio Studio

1. **Brief.** Start a new film. Choose a running time, format, languages and audience.
   Save it. You can write your own shots or choose two or three collaborators.
2. **Pitches.** Plan with Trio requests one timed cut per selected writer and
   one critique of the other writers' anonymised plans per participating reviewer.
   A round uses at most six text requests, with no automatic retry. Read the reasons
   as well as the scores. These are editorial opinions. A draft needs a peer review
   before you can try it. You decide which changes to save.
3. **Shot list.** Edit and reorder pictures, dialogue, sound and timings. Copy a
   direction for one tool or save all directions. Use the subscription apps you
   already have for generation. Links open their home pages with no film information.
   The four text fields of `handoff.json` are `shot`, `fx`, `music` and `question`.
4. **Screening.** Load two local takes, switch at the same timestamp and audition
   another audio layer. Mark the current time in your notes. The browser releases
   the media when you leave. Save your notes before switching. Export film saves
   a portable JSON copy of the brief, team, current cut and notes. Import film
   makes a separate film. Keep the actual media and past rounds separately.

**Projects.** Studio opens with your projects. Each holds films that belong together, in the order of their numbers.
A film can move to another project at any time, and films without one are under "Other films". "The same in every film"
is for the look, the characters, the voices, the music, the audience, the format and the languages: new films in the
project start with it, and the AIs get it when they plan one. Films that you have already stay as they are. Removing a
project deletes no film. The projects are in `studio/projects.json` in Trio's home folder.

Studio uses the models that you last chose under Settings, or those in `CONFIG` in `trio.py`.
Claude planning needs Claude Code 2.1.248 or later for restricted mode. The two workspaces share a
login and your saved reserves, and otherwise stay apart: a film is not a study, and "Stop all" in
Research does not stop it. Studio never starts an overnight plan, experiment, paid media API call or
purchase.

If a research round works when you press "Plan with Trio", you choose: work beside it now, if every AI
has enough left for both, or wait until the round ends. A plan that waits goes before the next research
round, also after a restart, and you can stop the waiting. If Trio is closed while a plan works, the
plan is shown as stopped.

**Keep spending off.** Use personal subscription sign-ins. Turn off usage credits
in Claude, automatic reload in ChatGPT and AI credit overages in Antigravity.
Studio requires confirmation before each round. Before planning and again before review, each AI
needs more than 20% of every limit that its plan reports, or more than your saved reserve if that is
higher. A limit that a plan does not have is left out, but at least one must have been read. So a plan
stops before it could use paid credits, also if you have some. An AI that has less, or whose reading
failed, is left out and named, if two others can work. Drafts that have already returned remain available.
Trio cannot verify every provider-side setting or predict how much one request
will consume. Use the manual editor if your sign-in or billing is uncertain.
The Research scheduler retains its own existing limit decisions.

**Pictures and sounds.** Every shot in the shot list has a line for a picture (ChatGPT or Gemini) and one
for a sound (ChatGPT). Nothing is made by itself: you press the button, see whose plan it uses, and can stop
it. A request is sent once. If its outcome is not known, Trio says so and does not send it again. Each AI
works in an empty folder of its own. "Make the missing pictures" (or sounds) asks once and then makes them one
after the other: one that goes wrong does not stop the others, and "Stop" ends the rest. Trio takes only the one file that it asked for, checks what it is and
keeps it in the film's folder. A sound's original is kept too; if `ffmpeg` is found, you hear a copy that is
as loud as the others. For sounds, only the Sound app of your ChatGPT is on. All other GPT steps in Trio run
without any connected app.

**What you make by hand.** Some tools have no way in for Trio here, such as Google's Flow, Project Genie and
Flow Music. "Make in Flow" on a shot copies its direction, links to the website, and lets you save the shot's
picture to add there. You make and download the clip yourself: Trio reads nothing from those websites and
presses nothing in them. Studio asks once where your browser saves downloads. While you make something, it looks
in that one folder for new videos, pictures or sounds, shows what it finds, and puts it into the film only when
you say so. Files that were there before are left alone, and the original stays where it is. You can also drop a
file on a shot. `hand.py` holds the list of websites.

**A draft film on your own computer.** If you have the programs below, "Make a draft film" makes a rough
version of the whole film without using a plan: a picture for each shot, a moving clip of it (or a slow zoom),
the voices, subtitles and quiet music, joined into one video. It asks once and says about how long it takes.
Pictures and sounds that fit their text are kept, also those from ChatGPT or Gemini. You see each step, can
stop it, and after a restart it goes on where it was. An experiment of a study always goes first on the
graphics card: a film waits, and gives way between two steps.

| Name in the file | Program | What it makes | It looks for |
|---|---|---|---|
| `comfyui` | [ComfyUI](https://github.com/comfyanonymous/ComfyUI) | pictures, clips | the models Z-Image Turbo and Wan 2.2 5B, in its `models` folder |
| `chatterbox` | [Chatterbox](https://github.com/resemble-ai/chatterbox) | English voice | its model, already downloaded |
| `kokoro` | [Kokoro](https://github.com/hexgrad/kokoro) | Spanish voice | its model, already downloaded |
| `whisper` | [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | times for the subtitles | `large-v3` in its `models` folder |
| `acestep` | [ACE-Step](https://github.com/ace-step/ACE-Step) | music | its model, already downloaded |

Install them yourself, each in a folder of its own with a `.venv`. Then say where they are in
`.home/local.json`. Trio never searches your disk, and offers only what it finds there:

```json
{"comfyui": "/mnt/c/tools/ComfyUI", "kokoro": "/mnt/c/tools/kokoro"}
```

Joining also needs `ffmpeg`. Trio runs a fixed script from `pc/` for each program. An AI's text for a shot goes
in as data, never as a command or a path. Programs are told to stay offline, are opened when they are needed
and closed afterwards. Except for Blender and Remotion, they run as you and not in a sandbox, so use only versions that you trust.

**Scenes for Blender.** With `"blender"` in that file, naming the folder of
[Blender for Linux](https://www.blender.org/download/), each shot has "3D scene with Blender". One of the three AIs
writes the scene as a program, which uses one request of its plan. You read what one will see, and the program if
you like. Only when you press "Draw a picture" or "Draw a clip" does it run, and only in a sealed place (`bubblewrap`):
no internet, no home folder, no Windows, none of your studies or other films, and one empty folder to write in. The
graphics card can be used from there. Trio sets the size, the length (up to 10 seconds) and the quality, takes the one
file that it asked for, and closes Blender. If the scene has a fault, you see what Blender said and can let the AI repair
it, or write what should change. Blender on Windows is not used for this, because nothing would seal it.

**Moving text with Remotion.** For titles, words that move and diagrams, each shot can have "Moving text with Remotion".
It works like a Blender scene: an AI writes it, you read what one will see, and it is drawn in the same kind of sealed
place. It needs no graphics card, so it does not wait for an experiment. `"remotion"` in `.home/local.json` names a
folder with three things in it (links are fine): `node`, which is [Node.js](https://nodejs.org/) for Linux; `remotion`,
a folder where you installed `remotion`, `@remotion/bundler`, `@remotion/renderer`, `@remotion/paths`,
`@remotion/shapes`, `@remotion/transitions`, `@remotion/noise`, `@remotion/layout-utils`, `react` and `react-dom` with
npm; and `chrome`, which is
[Chrome Headless Shell](https://googlechromelabs.github.io/chrome-for-testing/) for Linux.
[Remotion's licence](https://www.remotion.dev/docs/license) is its own: free for one person and for small companies, paid
for larger ones. Read it before you use it.

**Google, paid for each use.** With your own key from [Google AI Studio](https://aistudio.google.com/), Gemini Omni
makes clips with sound and Lyria makes music. Open "Google, paid for each use" at the side of Studio, paste the key and
choose the most that a month may cost. The page shows the price before each use, and stops at your limit. What a use costs
is written down before the one request goes out. If Google refuses it, it is taken off again; if nobody knows how it
ended, it stays counted, and nothing is ever sent twice by itself. The prices are in `makers/google.py`, so your bill at
Google is what counts: set a limit there too.
The key is only in the memory of the page's program, because the AIs can read files here. It is in no file and no log,
other programs can't read that memory, and after a restart of the computer you paste it again. "Load it" keeps it.
Google gets the text of the shot, the film's title and, for a clip, the picture of the shot. Trio asks Google to delete a
finished clip once it is here. Google makes clips in 16:9 and 9:16, from 3 to 15 seconds.

To add a maker, write one small file in `makers/` and name it in `makers/__init__.py`. That file says how.

"Delete film" moves its files to `studio-trash/` beside `studio/`. Nothing is erased.

Films and saved rounds live under `studio/` inside `TRIO_HOME` (by default
`.home/studio/`). They stay out of Research's study list, library and scout.
Only the written brief and cut go into planning tasks. Reviewers receive the
brief and other plans. The CLI sandbox limitations below still apply.

### Adding a workspace

Register a trusted mode in `workspaces.MODES`, add its Python module to
`workspaces.FILES` for reload detection and include `{{SWITCHER}}` in the
page. Use the existing nonce and key placeholders. Each mode receives its own
directory, the shared CLI runner, model choices, edit lock, turn and budget
callbacks. Its service implements `get`, `do`, `busy` and `close`, and `front`, which gives its
card for the Home page in the same shape as the others (see `front.py`). Its endpoints
are `/<key>` and `/api/<key>`. Keep user inputs out of paths and shell commands.

## Trio Research

- **The scene** shows who works, who sleeps, who looks at whose work, and a raised
  hand when something needs you.
- **The columns** show what each AI does in plain words, the tightest limit of its plan if
  its tool reports that, and a switch. Two AIs must stay on.
- **Every decision** starts with the same short block: what happened, up to three plain sentences on
  what is wrong or uncertain, a suggestion with its reason, and what each choice costs in time and in
  the plans. The auditors write the sentences and the suggestion in their normal audit. If they
  disagree, nothing is suggested.
- **Colours.** Plum opens something or goes on. Red with a small square stops or ends something.
  Before running work is stopped, a window asks, and the safe answer has the focus.
- **"Needs you"** comes to the top when an experiment, a question or a round that was set aside
  waits for you.
- **Tell them something** opens the message box, which nudges one or all of them at any time. An AI in the
  middle of a step is stopped, reads your message and carries on. The page says who has read it.
- **The links at the bottom** open the conversation and scores, a map of the claims, the experiments
  and their charts, pitched topics, the brief, and the raw log.
- **Settings** has the models, the discussion step, cheaper models for routine work, and
  notifications.

Keep the terminal window open while they work: closing it stops them.

### Optional Claude credit

In **Home → Settings → Claude credit**, enter a Claude API key from the linked organization,
the expiry day and a limit no higher than your remaining credit ($90 by default, $100 maximum).
Trio stops at the start of that day, local time. Set the next date when new credit arrives.
Only the page process keeps the key. **Load it** carries it over. Closing Trio forgets it.
Saving makes no request. **Try it with one tiny question** sends one Haiku API request
(up to 50 output tokens). Check **Promotional credits** in the Console afterwards.

Both switches start off. They work with the [Python Agent SDK](https://code.claude.com/docs/en/agent-sdk/python)
for work started from the page, including scheduled work. If the scheduler has lost its private
link to the page or started without one, the page starts a new scheduler to take over.
Running rounds keep going. The key stays with the page.

- **Check GPT's repairs** uses Claude credit first when another AI checks the work GPT prepared
  alone, including a claim that a fault is gone. These checks need no part of Claude's five hours
  or week. GPT still makes any further repair and never checks its own work.
- **Research steps** uses credit only when Claude's five hours are used up, for proposals,
  critiques, replies, scoring again and audits.

Paid web search is disabled. Other steps use the plan. If credit cannot be used, Trio says so
and uses an available plan or waits. Home shows the amount used beside Claude's plan.
The round or clean-up says when it uses credit. Trio records the exact model and counts new
input, five-minute and one-hour cache writes, cache reads and output separately for credit steps.
Use [claude-agent-sdk 0.2.205](https://pypi.org/project/claude-agent-sdk/0.2.205/#files)
in Trio's Python, or in the folder `tools/claude-agent-sdk-0.2.205` of Trio's home, which can simply be
deleted again (Linux/WSL x86-64 wheel 158.4 MB, ARM64 160.6 MB, plus dependencies).

[Anthropic covers the API and Agent SDK](https://platform.claude.com/docs/en/about-claude/api-credits-for-subscribers)
and excludes Claude Code. The docs do not confirm how an individual relayed SDK call is classified.
Other apps can spend the same credit. Purchased funds or invoicing can take over. Disable auto-reload
and check your workspace limit. Trio counts only its own requests in `credit.sqlite3` in Trio's home.
At the start of each step it sets aside $3, or 25% above the most expensive previous step
of that kind. Before each request it checks that the maximum charge fits alongside other steps.
For plain text it allows one input token per byte sent plus 32,768 for what the service adds,
up to the full context. For other content it allows the full context. It prices all that input
as one-hour cache writes and allows for the maximum output requested. An interrupted request
keeps its maximum charge. [Prices](https://platform.claude.com/docs/en/about-claude/pricing)
and the exact model IDs for each shortcut are in `credit_book.py`.

## Several studies

The page of all studies shows what happens now and what comes next, one "Needs you" list for all studies, how
they should work, and a card for each study with a picture and one short question. With only one study,
the page opens it directly.

One study works at a time, one round each: when a round ends, the next study that you started
takes over. A study that waits for you, or for a plan limit, does not hold up the others.
Approved experiments run beside that, one after another, because they share the graphics card.
If another program is using the card, the experiment waits and the page says so. Trio never
stops other programs. An experiment's results go into its study before its next round.

- **Your limits.** You keep a part of each week for yourself, 20% unless you change it. The 5-hour limit is
  used in full, because it is soon full again. When less of the week is left, no new round starts: "Needs you" asks whether to use that AI for this round, leave it
  out of this round, or use it down to 1% until it resets. A round also waits when a 5-hour limit has less left than a round usually takes.
- **How should they work?** One study until it ends, one round each in your order, or a few rounds each.
  Rounds then start by themselves until you pause. With one main study, the others may work while it waits
  for an experiment or for you. Changing this never breaks a round that is running. It stops by itself
  when the main study has done its last stage, and asks you which study is next.
  **Pause automatic starts** leaves current rounds to finish. **Stop all** also asks rounds to
  stop after their current step. You decide separately whether to stop a running experiment.
- **Shares.** If you choose shares instead of equal turns, the study that is furthest below its share works next, counted by the time the AIs worked in the last seven days.
- **An AI that cannot open its files** is shown under "Needs you". A round that needs its audit waits and tries
  it again after an hour, so that a missing check never looks like a passed one. Switch that AI off to go on without it.
- **While I'm away** starts rounds one after another until a time that you choose, also after each reset.
  You choose the studies, how far each AI may be used, and what happens when one gets that
  low. They work in the way that you set on the page of all studies. The main study gets the next round whenever it can use one. The others work when it waits for you,
  or for an experiment that takes longer than a round. Your saved limits hold again afterwards. It says
  why each study waits, and ends with a short report. You can close the window at any time: a running plan goes on, a line on the page
  opens it again, and a report that you closed stays there under "Last report". It keeps the PC awake while it runs, never approves an
  experiment and never uses a free reset. A study that needs an experiment's result first stops there.
  If you end time away early, rounds keep going when automatic starts are on for the day.
  Otherwise the rounds from this plan stop after their current step.
  If you allow it, two to six studies work at the same time while every AI has clearly enough left for all of them.
  More than four only work while the PC has 3 GB of memory free and no experiment uses the graphics card.
  If one has a little less, the study's card says so with the numbers and offers **Start it anyway**, as long
  as each AI has enough for a whole round, and of its week also what you keep for yourself. A round that you start yourself takes
  a free place by the same rule, and goes before the resting studies.
- **A limit in the middle of a round.** When the lead runs out, the round waits for the reset and
  goes on from the same step, also after a restart. Such a round is not a failed one.
- **The stop rule.** After two failed audits in a row, a study stops and asks how to go on.
- **Pause**, on each study's card and on its page. The current round finishes. Until you press **Go on**,
  no new round starts, and Pause also stops clean-ups you didn't choose. Even when studies run by themselves,
  a paused study is cleaned up only if you start a clean-up, turn on **Always clean up one paused study**,
  or choose **Let GPT repair now, others check later** for it. What you chose for the next round stays saved.
- **Names.** Each study has a name of its own, apart from its folder. If you leave it empty, a cheaper
  model suggests a topic of two to five words from the question. Until then it is called "New study"
  and the date. Rename and the choice of a picture are in the study's Settings. A name you typed is never replaced.
- **Run 1 round.** In one round they agree on one step, do it, and check it. "Rounds in a row" in Settings is the
  number of rounds before it stops by itself. Experiments still wait for your approval. If another study
  has the turn, this one waits in line.
- **The brief** is shown as text, with an Edit button. Trio asks before a round starts with a brief that
  still has empty parts from the template.
- **What is left** of each plan is on the Home page, with the part that you keep.
- **A study's page** starts with the question and the answer so far. The round giving an answer must have
  started after the main test it cites finished. An answer you accepted with open notes is provisional.
  Below are at most three findings and the stages. A completed stage needs a study file. A measurement
  needs an unchanged result file, from a finished main test if the step calls for one.
  Earlier rounds and their unchanged entries keep their original rules. To see the differences without
  changing anything or running the study's tests, use `python3 tools/stricter.py STUDY...`.
- **Rounds** are one line each: what the round did and what became of its faults. "Fixed" stands there
  only when one more fix of that round passed. Open a line for the full account.
- **Since you were last here** lists on the page of all studies what ended while you were away for more than ten minutes.
- **Who works** switches one AI on or off in all studies at once. Shares always add up to 100%.
- **The end time** of a round is a range, worked out from the lengths of the same kind of step in all
  studies: of the same AI, or of any AI while there are few. A step past that range is "longer than usual".
- **Experiments** show what they do, why, how long they take, what they may touch and what each result
  would mean. The full description and the script are one click away. Long texts are folded everywhere.
- **The library.** When a round ends, Trio passes on what other studies can use: papers, tools and a
  plain finding from rounds that passed, and the auditors' objections from all rounds. Each entry
  names its study, round and source, and says whether it was audited. The AIs of other studies get
  a copy. A finding needs a new check in the study that uses it. You can take entries out.
- **The scout** is off until you turn it on. Then the cheaper models look for new topics once a
  week, on the day you choose, or at the next start if Trio was closed. Its card says whether it waits,
  searches or has ideas, what each AI does, and when something last happened. It works beside a round
  if every AI it uses has enough left for both. Otherwise it waits and says why. If an AI is low, it asks
  whether to use it. Without an answer it goes ahead without that AI. It never uses a free reset.
- **Ideas** come as short cards, with the full text one click away and a table to compare them. Nobody
  has checked them yet. Start a study puts all that the scout found into the new brief, marked as
  material to check, and shows you the brief first. It never starts a study by itself.
  `trio.py shorten` makes short forms for ideas from an older version.
- **Ideas that you decided on** leave the scout's list: after "Not for me", and once there is a study
  from them, also one that you made by hand. "Earlier ideas" shows what became of each.
- **Undo.** After "Not for me", "Take out" in the library, and "Take it off this list", a line with
  Undo stays in that place. It goes about 15 seconds after you left it. An experiment that you declined can wait for you again until the next round starts.
- **What an experiment is for** stands on its card: a check for the design, a pilot or the main run.
  Each stage shows the experiments that belong to it. The AIs hand this in, and the auditors compare
  it with the script.
- **A running experiment** shows how far it is: a bar, the present part, the expected end from the
  measured speed, the last sign of life, and a warning when it looks stuck. The script reports this
  in a small file that must not hold results, so that nobody stops a run at a lucky moment. When it
  has ended, a notification gives its answer in one sentence.
- **On Windows with WSL**, Trio asks Linux to give back memory used to cache large files an
  experiment reads. It leaves files alone while a program keeps a large part in memory for its
  calculations. The experiment shows about how much memory went back to Windows.
- **What this PC has** is one text for all new studies and for the scout. Leave out private names.

## From a terminal

    python3 trio.py pitch ~/my-study                     # let them propose questions
    python3 trio.py run ~/my-study --rounds 3
    python3 trio.py say ~/my-study "message" [--to claude]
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

`LOG.md` in the study is the story so far, and `CLAIMS.md` is what has been established.
**Archive older log entries** in the study settings is off by default. When on, before a new round
Trio checks whether `LOG.md` exceeds 64,000 bytes. It moves only whole round and clean-up entries
before the last 32,000 bytes to `LOG.archive.md`. Pointers in the log give their byte ranges.
Details still shows the full history. Turning the switch off stops further moves. The full
conversation is in `.trio/rounds/`.

## When replies have to be read

Some questions cannot be counted by a script, such as whether an answer mentions a hint. A study can then ask for a
reading by two AIs, GPT and Gemini. The question and its possible answers are part of what the auditors check and you
approve, together with the number of requests. After the experiment, Trio sends the same replies to both, in an order of
its own and without anything that names the study or the condition. Neither sees the other's answers, and Trio keeps the
key. The result says how often they agree, also with chance taken off, and that it was read by AIs. A reply on which they
differ stays unclear. If one of the two is switched off or below the share that you keep, Trio waits and says so. It
never goes on with one reader. The code is in `readers.py`. GPT can open other files on your computer, so Trio watches
what it opens and does not count a reading that looked at the study.

## Safety: what it does and does not protect

- **Each step of an AI has a /tmp of its own**, also /var/tmp and /dev/shm. It is empty at first and gone
  afterwards, so studies that work beside each other cannot change each other's scratch files. If a sandbox
  does not work inside another one on your system, only the usual scratch folder is a separate one.
- **An experiment gets the surroundings of your terminal**, including the search paths and
  settings that your shell loads. Trio filters keys and tokens by variable name, so it can miss
  secrets under other names. Its `run.json` holds the paths. If Trio cannot
  check whether the graphics card is free, it says so.
- **The approval shows the estimate and when Trio ends the test.** Trio allows 2 minutes
  beyond a stated maximum. For an estimate it allows twice that long, at least 10 minutes.
  The limit in the study settings still applies. A first look always ends within 62 minutes,
  including the 2 minutes to finish. What it saved is kept.
- **The AIs' shell commands run in each tool's own sandbox**, set to write only to their copy of
  the study. The sandboxes come from the tools; Trio only switches them on. The AIs **can read
  other files on your computer**, and they can use the web. Do not run Trio where there is
  something they must not see.
- **Experiments run in a protected area**, once you approve them. They can use the graphics card,
  write only to their own folders, and have no internet unless the text you approve asks for it. Of
  your home folder they see only models, tools, Python environments and `reference/`. This keeps out
  mistakes, but it is not a wall against a determined attacker. Each try has its own output folder.
  If the program supervising the test dies, the protected area shuts down with it. Trio waits
  for the old try to let go of its locks and ignores unfinished results. **Start it anyway**
  applies only to that try. The AIs are told what the protected area does, and do not hold a round back for a fault that this rules
  out. Read the script first. With `run = "auto"` in the config they run without asking you, after the audit.
- **Agreement between three AIs is not proof.** They can share the same mistake. Read the
  evidence yourself before you rely on a claim or publish it.
- **The page listens on 127.0.0.1 only** and needs a one-time link and a key that is kept in
  memory. It has not been reviewed by a security expert.
- Instructions hidden in a web page or a file can mislead an AI. The audit may not notice.

## What has been tested

Run `python3 tests/test_studio.py` for offline tests of the switcher, Studio
storage, peer reviews, cancellation, usage checks and shared login. Use
`python3 tests/test_trio.py` for Research on Linux or WSL2.

`python3 tests/test_trio.py` runs the whole loop, the page and its protections against small
stand-in programs instead of the real AIs. With the real tools, only pitching topics, proposing,
criticising, discussing, working, auditing and fixing have run so far, on one computer. Everything
else has been tried only with stand-ins, including going on after a round that was set aside with
"One more fix", declining an experiment, cheaper models for routine work,
falling back when a model is refused, approving an experiment, several studies at once, waiting for a
plan limit, shares, the stop rule, the library and the scout. No finding made with Trio has been published or checked by others yet.

## License

[MIT](LICENSE)
