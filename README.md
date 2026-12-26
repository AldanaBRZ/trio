# Trio

Claude, GPT and Gemini research a question together, and check each other's work. A plain
Python script passes the work around, using each company's own command-line tool and your own
sign-in. A page on your computer shows what they are doing and lets you steer.

![A study's page during an audit. The study, the findings and the numbers in this picture are invented.](docs/screenshot.png)

*The study, the plan limits and everything the AIs say in this picture are invented.*

This is a personal project and an early version. It is not affiliated with, or endorsed by,
Anthropic, OpenAI or Google.

## How a round works

1. **Propose.** Each AI proposes the next step alone.
2. **Criticise.** Each attacks the others' proposals, without being told who wrote them.
3. **Discuss** (optional). Authors answer their critics, who may then change their scores. The
   best-scored proposal goes ahead, led by its author.
4. **Work.** The lead does it in its own copy of the study, with the objections in hand.
5. **Audit.** The other two try to break it.
6. **Fix.** Blocked work goes back to the lead, twice at most.
7. **Done.** Work that passes is merged. Work that does not is set aside on its own branch, and
   the page asks how to go on: try again smaller, one more fix of the same work, or something
   else. There is no way to keep work that no other AI has passed.

If a step needs an experiment, the AIs write a script for it. You read it and approve
or decline it. Trio runs only the version that passed the audit, and keeps its log. If you decline,
the AIs read your reason in the next round.

## What you need

- Linux, or Windows with WSL2. It was written and used on Ubuntu 24.04 under WSL2 only.
- Python 3.11 or later. Nothing to install with pip.
- `git`, `bubblewrap` and `socat`.
- The command-line tools `claude`, `codex` and `agy`, each signed in to an account that may
  use them. A round needs at least two of the three.

Before you start, check each company's current terms for using its tool from a script, and what
your plan allows. That is your responsibility, and the terms change. Rounds can use up a plan's
limits quickly. Trio removes environment variables that hold API keys before it starts the
tools, so that work is not billed to a key by accident.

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
- **Tell them something** opens the message box, which nudges one or all of them at any time. An AI in the
  middle of a step is stopped, reads your message and carries on. The page says who has read it.
- **The links at the bottom** open the conversation and scores, a map of the claims, the experiments
  and their charts, pitched topics, the brief, and the raw log.
- **Settings** has the models, the discussion step, cheaper models for routine work, and
  notifications.

Keep the terminal window open while they work: closing it stops them.

## Several studies

The home page shows what happens now and what comes next, one "Needs you" list for all studies, how
they should work, and a card for each study with a picture and one short question. With only one study,
the page opens it directly.

One study works at a time, one round each: when a round ends, the next study that you started
takes over. A study that waits for you, or for a plan limit, does not hold up the others.
Approved experiments run beside that, one after another, because they share the graphics card.
If another program is using the card, the experiment waits and the page says so. Trio never
stops other programs. An experiment's results go into its study before its next round.

- **Your limits.** You keep a part of each plan for yourself, 20% unless you change it. When less
  is left, no new round starts: "Needs you" asks whether to use that AI for this round, leave it
  out of this round, or use it down to 1% until it resets. A round also waits when a 5-hour limit has less left than a round usually takes.
- **How should they work?** One study until it ends, one round each in your order, or a few rounds each.
  Rounds then start by themselves until you pause. With one main study, the others may work while it waits
  for an experiment or for you. Changing this never breaks a round that is running. It stops by itself
  when the main study has done its last stage, and asks you which study is next.
- **Shares.** If you choose shares instead of equal turns, the study that is furthest below its share works next, counted by the time the AIs worked in the last seven days.
- **While I'm away** starts rounds one after another until a time that you choose, also after each reset.
  You choose the studies, how far each AI may be used, and what happens when one gets that
  low. They work in the way that you set on the home page. The main study gets the next round whenever it can use one. The others work when it waits for you,
  or for an experiment that takes longer than a round. Your saved limits hold again afterwards. It says
  why each study waits, and ends with a report. It keeps the PC awake while it runs, never approves an
  experiment and never uses a free reset. A study that needs an experiment's result first stops there.
  If you allow it, two studies work at the same time while every AI has clearly enough left for both.
- **A limit in the middle of a round.** When the lead runs out, the round waits for the reset and
  goes on from the same step, also after a restart. Such a round is not a failed one.
- **The stop rule.** After two failed audits in a row, a study stops and asks how to go on. You can
  also pause it.
- **Names.** Each study has a name of its own, apart from its folder. If you leave it empty, a cheaper
  model suggests a topic of two to five words from the question. Until then it is called "New study"
  and the date. Rename and the choice of a picture are in the study's Settings. A name you typed is never replaced.
- **Run 1 round.** In one round they agree on one step, do it, and check it. "Rounds in a row" in Settings is the
  number of rounds before it stops by itself. Experiments still wait for your approval. If another study
  has the turn, this one waits in line.
- **The brief** is shown as text, with an Edit button. Trio asks before a round starts with a brief that
  still has empty parts from the template.
- **What is left** of each plan is on the home page, with the part that you keep.
- **A study's page** starts with the question and the answer so far. It says "We don't know yet" until a
  main experiment has run and a later round that passed its audit has drawn an answer from it. The code
  keeps to that, not the AIs. Below are at most three findings, each with its number and whether the
  other AIs checked it, and the stages up to an answer with what is still missing.
- **Rounds** are one line each: what the round did and what became of its faults. "Fixed" stands there
  only when one more fix of that round passed. Open a line for the full account.
- **Since you were last here** lists on the home page what ended while you were away for more than ten minutes.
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
- **Undo.** After "Not for me", "Take out" in the library, "Take it off this list" and closing the
  report of your time away, a line with Undo stays in that place. It goes about 15 seconds after you
  left it. An experiment that you declined can wait for you again until the next round starts.
- **What an experiment is for** stands on its card: a check for the design, a pilot or the main run.
  Each stage shows the experiments that belong to it. The AIs hand this in, and the auditors compare
  it with the script.
- **A running experiment** shows how far it is: a bar, the present part, the expected end from the
  measured speed, the last sign of life, and a warning when it looks stuck. The script reports this
  in a small file that must not hold results, so that nobody stops a run at a lucky moment. When it
  has ended, a notification gives its answer in one sentence.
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

`LOG.md` in the study is the story so far, and `CLAIMS.md` is what has been established. The full
conversation is in `.trio/rounds/`.

## Safety: what it does and does not protect

- **The AIs' shell commands run in each tool's own sandbox**, set to write only to their copy of
  the study. The sandboxes come from the tools; Trio only switches them on. The AIs **can read
  other files on your computer**, and they can use the web. Do not run Trio where there is
  something they must not see.
- **Experiments run outside the sandbox**, with your rights, once you approve them. Read the
  script first. With `run = "auto"` in the config they run without asking you, after the audit.
- **Agreement between three AIs is not proof.** They can share the same mistake. Read the
  evidence yourself before you rely on a claim or publish it.
- **The page listens on 127.0.0.1 only** and needs a one-time link and a key that is kept in
  memory. It has not been reviewed by a security expert.
- Instructions hidden in a web page or a file can mislead an AI. The audit may not notice.

## What has been tested

`python3 tests/test_trio.py` runs the whole loop, the page and its protections against small
stand-in programs instead of the real AIs. With the real tools, only pitching topics, proposing,
criticising, discussing, working, auditing and fixing have run so far, on one computer. Everything
else has been tried only with stand-ins, including going on after a round that was set aside with
"One more fix", declining an experiment, cheaper models for routine work,
falling back when a model is refused, approving an experiment, several studies at once, waiting for a
plan limit, shares, the stop rule, the library and the scout. No finding made with Trio has been published or checked by others yet.

## License

[MIT](LICENSE)
