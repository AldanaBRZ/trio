# Research in detail

This page describes how Trio Research behaves, down to the switches. The [README](../README.md) has the short version.

1. [A round, step by step](#a-round-step-by-step)
2. [Experiments](#experiments)
3. [Faults and repairs](#faults-and-repairs)
4. [What a study keeps](#what-a-study-keeps)
5. [Several studies and your limits](#several-studies-and-your-limits)
6. [New topics](#new-topics)
7. [The page](#the-page)

## A round, step by step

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

### Trio looks first

Before an audit, Trio checks required files, Python compilation, the study's tests and the
entry for each new or changed script. A file that ran no test gets its own finding. Missing or unreadable required
files, compilation errors and missing entries block a pass even after repair. If fixes run out, Trio sets the round aside.
After a repair, an auditor sees what changed and checks its own earlier problems. If the
repairs were large, it gets the whole work again. The code is in `precheck.py`.

### Ask in the Gemini app

This switch, under "Settings" and off by default, lets you do some of Gemini's steps by hand, because the
app has a limit of its own. When a check, a review of ideas or an idea comes up, Trio packs one text file with the
task, the study's texts and the changes. One click saves it, copies the question and opens gemini.google.com. You add
the file, ask, copy the answer and press "Take the answer". Trio checks its form and gives you a sentence to paste
back if something is missing. If you don't answer in the time you set, the step goes the usual way, or on without
Gemini. The file goes to Google, so look at what is in it before the first time. Trio takes out home folders, addresses,
keys and every line with a name that you list. The app can only read, so such a check is marked "couldn't run
anything", and it never counts alone. What it objects to is first tried by an AI that can run the work, and only what holds there
blocks. The report keeps the rest, with how it was tried. Trio never opens or clicks that page by itself. The code is in `byhand.py`.

## Experiments

If a step needs an experiment, the AIs write a script for it. By default, you read it and
approve or decline it. In a study marked **Automatic tests**, a round can start a test
without asking. A retry still needs your approval, as does a test you stopped or took back.
Trio runs the exact version the auditors checked and keeps its log.
The page says who passed it, who blocked it and whether you accepted the round with open notes.
It reads the original request even for an old round. If the record is missing or unreadable,
Trio refuses approval. If the request changes while you read it, Trio asks you to read it again.
If you decline, the AIs read your reason in the next round.

If a checker passes the work but asks for a correction first, **Experiments** shows the reason.
Trio gives it to the next round as the first task. Even with **Automatic tests** on, the test
stays on hold. **Run it anyway** opens the usual request for approval. Until you approve it,
the correction stays first for the next round. **Close request** puts the warning back.

A round can list the older tests a new one replaces in its optional `replaces` list.
Only a passed round can replace a test, and only while it still waits in the same study
and has never been approved. The old test stays in the history. The new one gets its own check
and follows the study's usual approval rules. If an older test can no longer be replaced,
Trio keeps your decision and asks before running the new test. Other replacements still go ahead.

### What an experiment is for

What an experiment is for stands on its card: a check for the design, a pilot or the main run.
Each stage shows the experiments that belong to it. The AIs hand this in, and the auditors compare
it with the script.

### What you see before you decide

Experiments show what they do, why, how long they take, what they may touch and what each result
would mean. The full description and the script are one click away. Long texts are folded everywhere.

### A running experiment

A running experiment shows how far it is: a bar, the present part, the expected end from the
measured speed, the last sign of life, and a warning when it looks stuck. The script reports this
in a small file that must not hold results, so that nobody stops a run at a lucky moment. When it
has ended, a notification gives its answer if it wrote one. **Experiments** shows the test's own
answer first, then any explanation. If it saved an answer before the last part, the page names
the parts it finished and those still missing. A partial run cannot prove a claim.

**Can't tell** means the test finished without a clear answer. **Not read yet** means the replies
still need reading. **Not finished** means the run ended early. **Stopped by an error** means the
test or the reading reported an error. When a reading finishes, its count replaces the request for readers.

The paper, map, logbook and earlier tests can link to the later main test behind the study’s
current answer. When a completed clean-up changes a count, the checked count appears above
the original result.

On an ended study, **Save study result on this PC** previews the short question, the answer
and what is still open. For each finished test it includes the name, question, answer, numbers,
limits, date and who checked it, where recorded. **Save a clean copy of this result** previews
one checked test. Trio leaves out study files, known keys, your account name and home folder,
and text it recognises from private notes and messages. It marks possible names, passwords,
addresses and files for you to check. Use **Take out** or **Edit** beside a mark, or enter
extra words to remove. Read the whole copy, including the chart labels. Trio can miss things.
If any marks remain when you save, Trio tells you how many and asks once. The copy is a
single HTML file on your PC. You can open it offline. Trio sends nothing.

### Memory on Windows with WSL

On Windows with WSL, Trio asks Linux to give back memory used to cache large files an
experiment reads. It leaves files alone while a program keeps a large part in memory for its
calculations. The experiment shows about how much memory went back to Windows.

### What this PC has

What this PC has is one text for all new studies and for the scout. Leave out private names.

### Tests that need only the processor

On Linux, a test that needs only the processor can run beside the graphics card queue, one at a time.
For that, set `TRIO_CPU_GROUP` to a writable cgroup v2 folder of its own under `/sys/fs/cgroup`, with
finite `cpu.max` and `memory.max`. A test with `"uses": "processor only"` or `"uses": "CPU"` then shows
both limits when it asks for approval, and sees no graphics card. Trio leaves the limits alone. Without
this folder, the test waits in the usual queue. If Trio cannot join the group or check the limits after
you approved, the test does not start.

### A small first look instead

A round can also try out one question before anybody builds a whole test for it. Such a
test takes at most 60 minutes, runs only in the protected area and is checked by one other AI. That auditor blocks
only for harm or lost data, a bug that would make the result wrong or unreadable, or a limit that it exceeds. Everything
else goes to the known faults, and there is one repair at most. Trio decides by itself what may count as a first look,
and if the auditor doubts it, the full rule holds. The page marks it "First look, not proof". It follows the study’s usual rule for starting tests. After three first looks at the same gap, the AIs have to fix the plan, change the question or drop the claim.

### When replies have to be read

Some questions cannot be counted by a script, such as whether an answer mentions a hint. A study can then ask for a
reading by two AIs. The entry can name them, for example `"readers": ["claude", "gpt"]`, and both must be switched on
when the round hands it in. Without names, Trio takes the first two that are on, in the order GPT, Gemini, Claude. You
see both names before you approve. The question and its possible answers are part of what the auditors check and you
approve, together with the number of requests. After the experiment, Trio sends the same replies to both, in an order of
its own and without anything that names the study or the condition. Neither sees the other's answers, and Trio keeps the
key. The result says how often they agree, also with chance taken off, and that it was read by AIs. A reply on which they
differ stays unclear. If one of the two is switched off or below the share that you keep, Trio waits and says so. It
never goes on with one reader. The code is in `readers.py`. GPT can open other files on your computer, so Trio watches
what it opens and does not count a reading that looked at the study.

A script of the study can count the readings from `results/<id>-read-by-ais/reading.json`. There, `replies` is the
number of replies, and each item of `readings` has an `id`, a key for each reader's name and a `result`. The rules in
`trio.py` give the full format. With `"count": ["python3", "src/count.py", "{reading}"]` beside `reading`, Trio tries
the script before you are asked: it puts the path of a made-up example in place of `{reading}`. If the script fails,
the test cannot be approved, and the page shows the end of its output.

## Faults and repairs

### Known faults

The list **Known faults** on a study's page lists what is not fixed: unlikely faults that did not stop the work,
and faults that were left when a round was set aside. "Fix it in the next round" hands one to the AIs as
your wish, and "Leave it" takes it off their list of things to fix. A fault counts as fixed only when an
auditor has checked it. One that becomes realistic later stops the work then. The approval of an
experiment names the known faults in its script.

### Cleaning up known faults

Choose **Have AIs repair faults** to work through the list outside a study round. One AI sorts the faults and another checks
that. What no longer matters is closed with a reason that can be checked, and you can open it again.
What only you can decide is marked for you. The rest is repaired in batches, first what could change a
conclusion, and an audit checks only these repairs. A repair that fails the check twice is taken back.
The others from its batch stay if they share no file with it and pass one more check on their own.
Otherwise the whole batch goes back. It adds no features and leaves the question, the design and the files of a running or waiting experiment
alone. If a repair changes how replies are counted, the saved replies are counted again beside the old
count, and the page says whether a result changes. It ends when the list is empty, after three clean-up rounds, or
after a clean-up round that closes less than it adds. While it runs, the list shows one state for each fault: waiting, being
fixed, repaired but not checked yet, being checked, fixed, no longer matters, or couldn't be fixed and why. On top
are how many are done, who works on them, and when it may end, from the steps of earlier clean-ups.
Only fixed faults and those confirmed to no longer matter count as done. Repairs waiting for a check
and questions for you have separate counts. **Include small remarks in this clean-up** lets it go on with what the auditors called minor, after the known faults, in up to six clean-up rounds. By day it only takes a place that no round needs. You can also switch
it on for the studies you choose under "While I'm away". There, one place is kept for it if two or more
studies work at the same time, so that rounds do not crowd it out. The code is in `clean.py`.

### Allow GPT to prepare repairs while paused

This is off by default. Switch it on for a paused study and press
**Have AIs repair faults**, or let GPT use a free place while studies run by themselves.
GPT needs at least the weekly minimum for clean-up (30% by default) and must stay above your reserve.
GPT can repair up to eight faults in one step when they name separate files. Trio checks the actual
changed paths and tries the repairs individually if it cannot separate them. Repairs sharing a file
get separate checks. Each repair stays on `repairs-to-check` in the study's own repository. Even a fault GPT says is gone
stays open. Switching the option off or pressing **Allow new rounds** leaves the repairs there for checking.
Press **Have another AI check repairs**, or let the next clean-up with two available AIs check them.
If a check finds a problem, the repair moves to **To do again**. **Retry and check repairs**
lets GPT try again before another AI checks the work. **For you** counts all unanswered
clean-up questions in this study, including those from earlier clean-ups. Only what another
AI passes goes into the study. If a round has already fixed the fault, Trio drops the waiting repair.
After each round and before GPT prepares more repairs, Trio puts the waiting repairs onto the
current study one at a time. If one no longer fits, its fault goes back on the list with
“written for an older state”. It leaves the waiting count. Trio keeps the old commit under
`refs/trio-old-repairs/ID`.

### Keep fixing rounds that are set aside

This switch, also under "While I'm away" and off by default, gives such a round
up to two extra fixes, one after another, until the time that you set. The same AI repairs what the auditors
named and the others check it again. Trio stops with that when an auditor says that harm or lost data is
possible, or does not say, and when an extra fix leaves an earlier fault unrepaired. Then the choice is yours,
and the report says why. It never accepts a round and never approves an experiment.

## What a study keeps

### The paper page and the logbook

Each study keeps one page, `PAPER.json`: the question and why it matters, the claims
with their state (idea, seen in a first test, shown, ruled out) and evidence, other explanations, limits, and what is still
missing. The AI that leads a round keeps it, the others check it, and Trio compares its numbers with the saved results.
For "shown" or "ruled out", every cited test needs a finished main run, a plan fixed in `PLAN.md` beforehand,
two independent checkers and identifiable data unused by any earlier test. A failed test can document failure.
An inconclusive test can document that it could not tell. Changed or missing results need restoring.
The logbook records each finished round and test. Each interrupted attempt keeps its own entry,
even after a new start. If Trio cannot tell what stopped the test, it says “cause not known”.
Trio keeps the original entries. The page shows the current reading beside the test.
The code is in `paper.py`.

### The log and the claims

`LOG.md` in the study is the story so far, and `CLAIMS.md` is what has been established.
**Archive older log entries** in the study settings is off by default. When on, before a new round
Trio checks whether `LOG.md` exceeds 64,000 bytes. It moves only whole round and clean-up entries
before the last 32,000 bytes to `LOG.archive.md`. Pointers in the log give their byte ranges.
Details still shows the full history. Turning the switch off stops further moves. The full
conversation is in `.trio/rounds/`.

## Several studies and your limits

The page of all studies shows what happens now and what comes next, one "Needs you" list for all studies, how
they should work, and a card for each study with a picture and one short question. With only one study,
the page opens it directly.

At first one study works at a time, one round each: when a round ends, the next study that you started
takes over. You can let two to six work at the same time instead. A study that waits for you, or for a plan limit, does not hold up the others.
Approved experiments run beside that, one after another, because they share the graphics card. Only a test that
needs just the processor can run beside them, as described above.
If another program is using the card, the experiment waits and the page says so. Trio never
stops other programs. An experiment's results go into its study before its next round.

### Your limits

You keep a part of each week for yourself, 20% unless you change it. Trio also waits if a round usually
takes more than is left of a 5-hour limit. When an AI is low, "Needs you" asks: leave it out of this round,
use it for this round, or let all studies and the scout use that limit down to 1%. Home shows when such an
exception ends and lets you take it back. It ends when Trio sees a reset. If the time is unknown, it lasts at most five hours.
At 1% or less of either limit, Trio waits. The one exception is a [Claude credit](claude-credit.md) while only
Claude's five hours are used up.

If Trio cannot read what is left of a plan, it waits and tries again after 15 seconds, then less and less
often, up to every five minutes. Look at "Needs you" if that goes on.

### On Home

**Needs you** lists each decision separately. Use **Save answer** for a question about a known fault.
It leaves the answer with the fault for the next round and clean-up. It starts nothing. Choose **Later**
to fold up the question and open it again when ready.

**The queue** shows current work, the next starts and what needs your yes. **Studies** is the same list
as in Research. A study rests only when marked as resting. A pause alone stops new rounds.
Questions in resting studies stay in the study. They count in the Home greeting again when the study resumes.
**Last night** shows recorded finishes since 20:00 yesterday.

### How should they work?

Choose **Main study first**, **Take turns** or **In batches**. Press **Start** for automatic rounds.

In **Main study first**, the study marked **Main** goes first when several need the AIs or the graphics card.
Open the study and choose **Put this study first**. Running rounds, pauses, shares and order stay as they are.
**No main study** gives each study a turn in the saved order.

The others may work while the main study waits for a test or for you. When it finishes its last stage,
automatic rounds stop and Trio asks what comes next.
**Pause automatic rounds** leaves current rounds to finish. **Stop rounds or tests** also asks rounds to
stop after their current step. You decide separately for each test whether to stop it or take back an approval while it waits.

### Shares

If you choose shares instead of equal turns, the study that is furthest below its share works next, counted by the time the AIs worked in the last seven days.
A share of 0% puts a study last in line for regular turns. Pause it to stop new rounds.

### While I'm away

While I'm away can start rounds until a time that you choose, also after each reset.
You can include a paused study just for this plan. It stays paused until you start the plan and pauses again when it ends.
The end time stops new starts under this plan. Work already running can finish later.
Daytime automatic starts can resume, and separate clean-up settings can include other paused studies.
The main study goes first if selected. Saved choices, turns, shares and availability affect the order.
You choose the studies, how far each AI may be used, and what happens when one gets that
low. They work in the way that you set on the page of all studies. Your saved limits hold again afterwards. Home shows how much
you keep while away and until when. If you change your usual share meanwhile, it counts once you are back. It says
why each study waits, and ends with a short report. You can close the window at any time: a running plan goes on, a line on the page
opens it again, and a report that you closed stays there under "Last report". It keeps the PC awake and never uses a free reset.
Only studies marked **Automatic tests** can run new tests without asking. A study that needs an experiment's result first stops there.
If you end time away early, rounds keep going when automatic starts are on for the day.
Otherwise the rounds from this plan stop after their current step.
If you allow it, two to six studies work at the same time while every AI has clearly enough left for all of them.
More than four only work while the PC has 3 GB of memory free and no experiment uses the graphics card.
If one has a little less, the study's card says so with the numbers and offers **Start it anyway**, as long
as each AI has enough for a whole round, and of its week also what you keep for yourself. A round that you start yourself takes
a free place by the same rule, and goes before the resting studies.

### A limit in the middle of a round

When the lead runs out, the round waits for the reset and
goes on from the same step, also after a restart. Such a round is not a failed one.

### The stop rule

After two failed audits in a row, a study stops and asks how to go on.

### Pause

On the study's page, choose **No new rounds after this one**. The current round finishes. Until you press **Allow new rounds**,
no new round starts. What you chose for the next round stays saved.

With **Have AIs repair paused studies automatically** on, switching on a second AI can start a clean-up.
The pause button and the AI switches show who could repair and check the study. Trio can put a repair
into the study once the other AI passes it. Look for **Starts by itself** in the queue.
You can also start a clean-up yourself or choose **Allow GPT to prepare repairs while paused**.

**Waits for you** means the test needs your decision or your start. For an approved test, press
**Start when ready** on Home or in **Experiments**. If another program will start it, the study can show when.
An approved test already waiting for the graphics card or processor starts by itself, even while rounds are paused.
If a test finished since the last round, the next round reads its result.

Open **End study** below the answer. Give a reason. You can add what you learned, what would
reopen it and a note on the write-up. Each takes one line of up to 200 characters. Finish any round
or test first. Approve or decline tests that still need you.

If you end the main study, you can choose the next one or leave it open. Automatic rounds pause.
An away plan that includes the main study ends. Running rounds finish.

**Ended studies** is at the foot of the table of studies. **Answered** needs an answer from a full experiment.
A full run without an answer says **Ended without a clear answer**. A study stopped before a full run says **Ended early**. Trio keeps the work. **Reopen** keeps the old ending and leaves the study paused.
For new topics, the AIs and the Scout see the 20 latest endings without the write-up notes.

Use `trio.py end STUDY "reason"` with optional `--learned`, `--reopen-if` and `--note` text.
Use `trio.py reopen STUDY` to reopen it.

### Run 1 round

In one round they agree on one step, do it, and check it. "Rounds in a row" in Settings is the
number of rounds before it stops by itself. Check for **Automatic tests** before starting. If another study
has the turn, this one waits in line.

### Who works

In Research, open **What is left** to switch an AI on or off. If it is on in some studies,
press the count to see each study's switch. **Switch on in all** tells you what could start and asks
you first. Open the clean-up warning to see which studies it affects. Shares always add up to 100%.

### An AI that cannot open its files

An AI that cannot open its files is shown under "Needs you". A round that needs its audit waits and tries
it again after an hour, so that a missing check never looks like a passed one. Switch that AI off to go on without it.

## Work beside the rounds

Some work is neither a round nor an experiment: a small trial, a check, a repair, a download, an install. Start it
through Trio and the pages show it like a round, with who does it, when it began and when it should end:

```
python3 trio.py beside "Bread and humidity" "Try ten question lists" --who gpt --minutes 60 \
  --total 120 --unit questions --count questions.jsonl --file result.md -- python3 lists.py
```

- The first word says where it belongs: a study, `trio` for Trio itself, or `studio`.
- `--who` takes `claude`, `gpt`, `gemini`, `card`, `pc` and `download`, with commas between them.
- `--now` names who from `--who` begins right now (default: all of `--who`). Inside the running command,
  `python3 trio.py beside-step WHO "what it does now"` updates who is working right now; the others in `--who` show that they wait for them.
- `--short` gives a shorter line for Home (at most 60 characters), while Research keeps the full text.
- `--count` names a file with one line for each finished piece. `--result` names a file whose text becomes the result in
  one sentence. The command can also say it with `python3 trio.py beside-result "Nine of ten lists held."`
- `--file` names a text that the page offers to read afterwards.
- `--whole` is for work that must not be cut off, such as an install. The page then offers no Stop.

The entry stays until everything that the command started has ended, so it can't be forgotten and can't stay on
"running". Finished work goes into the study's history, which is closed at first. The command gets a small environment:
keys and tokens of your terminal stay out. An AI step of Trio that runs without an entry appears as "Something is
running that Trio doesn't know". Trio can't see work in a browser, or a download that has no entry.

## New topics

### The library

When a round ends, Trio passes on what other studies can use: papers, tools and a
plain finding from rounds that passed, and the auditors' objections from all rounds. Each entry
names its study, round and source, and says whether it was audited. The AIs of other studies get
a copy. A finding needs a new check in the study that uses it. You can take entries out.

### The scout

The scout is off until you turn it on. Then the cheaper models look for new topics once a
week, on the day you choose, or at the next start if Trio was closed. Its card says whether it waits,
searches or has ideas, what each AI does, and when something last happened. It works beside a round
if every AI it uses has enough left for both. Otherwise it waits and says why. If an AI is low, it asks
whether to use it. Without an answer it goes ahead without that AI. It never uses a free reset.

### Ideas

Ideas come as short cards, with the full text one click away and a table to compare them. Nobody
has checked them yet. Start a study puts all that the scout found into the new brief, marked as
material to check, and shows you the brief first. It never starts a study by itself.
`trio.py shorten` makes short forms for ideas from an older version.

### Ideas that you decided on

Ideas that you decided on leave the scout's list: after "Not for me", and once there is a study
from them, also one that you made by hand. "Earlier ideas" shows what became of each.

## The page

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
- **Answer** opens the question with a place to reply. A separate message leaves the question open.
- **Tell them something** opens the message box, which nudges one or all of them at any time. An AI in the
  middle of a step is stopped, reads your message and carries on. The page says who has read it.
- **The links at the bottom** open the conversation and scores, a map of the claims, the experiments
  and their charts, pitched topics, the brief, and the raw log.
- **Settings** has the models, the discussion step, cheaper models for routine work, and
  notifications.

Keep the terminal window open while they work: closing it stops them.

### A study's page

A study's page starts with the question and the answer so far. The round giving an answer must have
started after the main test it cites finished. An answer you accepted with open notes is provisional.
After the findings, **How far** counts the steps finished in order, from the question through the first look, main test, checks, final test and write-up.
Open **This study’s own order of work** for the stages in its brief.
A completed stage needs a study file. A measurement
needs an unchanged result file, from a finished main test if the step calls for one.
Earlier rounds and their unchanged entries keep their original rules. To see the differences without
changing anything or running the study's tests, use `python3 tools/stricter.py STUDY...`.

### Rounds

Rounds are one line each: what the round did and what became of its faults. "Fixed" stands there
only when one more fix of that round passed. Open a line for the full account.
The check mark means the round passed its check. A first look still gives only an early clue.

**New** marks rounds with a test result or a change to the answer since your last visit to this
study in this browser. The count includes folded and older rounds. Opening a line or reloading
the page keeps the marks. They disappear on your next visit or when the news is 24 hours old,
whichever comes first.

### The end time

The end time of a round is a range, worked out from the lengths of the same kind of step in all
studies: of the same AI, or of any AI while there are few. A step past that range is "longer than usual".

### The brief

The brief is shown as text, with an Edit button. Trio asks before a round starts with a brief that
still has empty parts from the template.

### Names

Each study has a name of its own, apart from its folder. If you leave it empty, a cheaper
model suggests a topic of two to five words from the question. Until then it is called "New study"
and the date. Rename and the choice of a picture are in the study's Settings. A name you typed is never replaced.

### What is left

What is left of each plan is on the Home page, with the part that you keep.

### Since you were last here

Since you were last here lists on the page of all studies what ended while you were away for more than ten minutes.

### Undo

After "Not for me", "Take out" in the library, and "Take it off this list", a line with
Undo stays in that place. It goes about 15 seconds after you left it. An experiment that you declined can wait for you again until the next round starts.
