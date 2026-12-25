# trio

Claude, GPT and Gemini research a question together. A plain script passes the work
around, using each company's own command-line tool and your subscription sign-in.

One round:
1. All three propose the next step alone, then attack each other's proposals without
   knowing who wrote what. Then a short discussion: authors answer their critics and may
   adjust their plan, and critics may change their scores. The best-scored one goes ahead,
   led by its author.
2. The lead does the work in its own copy of the study, with the objections in hand.
3. The other two try to break it. Blocked work goes back to be fixed, twice at most.
4. Work that passes is merged. Work that does not is parked on its own branch.
5. Experiments are run by the script, from the exact version that passed, so a measured
   number always has a log behind it.

## Set up (WSL2 Ubuntu)

    sudo apt-get install -y bubblewrap socat
    claude update
    curl -fsSL https://chatgpt.com/codex/install.sh | sh
    curl -fsSL https://antigravity.google/cli/install.sh | bash
    source ~/.bashrc

Open `claude`, `codex` and `agy` once each and sign in with your subscription, then:

    python3 trio.py doctor

## Use

Double-click Trio on the Desktop, or run:

    python3 trio.py ui ~/trio/STUDY

"Current research" shows the question and the stages of the whole project. The question is
taken from "## In plain words" in BRIEF.md if it has that, and the stages from its "## Order
of work". The AIs record progress in stages.json, and the auditors block a "done" without
evidence. A pilot or main run shows as done only with unchanged files in results/. Below it,
one sentence says what is happening and what comes next in this round. Under that,
"Needs you" lists what waits for you: an experiment to approve, a question, fewer than two
AIs on, or result files that were changed. The three columns show what each AI does in plain
words; click a line for the exact command. From the page you can:
- nudge all three or one of them at any time. An AI in the middle of a step is stopped,
  reads your message and carries on with the same conversation;
- switch an AI off, at once, when its plan is running low, and on again later. If it was
  leading a step, that step is lost and the round starts again. Two must stay on;
- pitch topics, run rounds, stop after the current step, or stop now;
- read an experiment's script and approve it, and edit the brief.

Keep the Trio window open while they work: closing it stops them. The page can be closed or
refreshed, and pressing Enter in that window opens it again. When a new version of Trio is
installed the page says so, and its button loads it without stopping a running round.

The drawing at the top shows only what is really happening: who works, who sleeps (switched off or
resting), who looks at whose work, and a raised hand when something needs you. Models, the discussion
step, cheaper work and notifications are under Settings.
"Turn on notifications" makes Chrome tell you when something needs you or a round is
finished, as long as the page is open.

The tabs:
- Summary: each finished round, in plain words, with what the auditors objected to;
- Conversation: who said what to whom, and how the ideas were scored before and after the
  discussion;
- Research map: the question and the claims in CLAIMS.md, marked solid, uncertain or
  overturned. If a claim states no status, high confidence counts as solid and medium or
  low as uncertain;
- Experiments: scripts to approve, and charts. A chart is drawn only from a chart.json that
  an experiment wrote and nobody changed since;
- Pitches, Brief, and Details with the raw logs.

The same from a terminal:

    python3 trio.py init ~/trio/STUDY [--from REPO]
    python3 trio.py pitch ~/trio/STUDY
    python3 trio.py run ~/trio/STUDY --rounds 3
    python3 trio.py say ~/trio/STUDY "message" [--to claude]
    python3 trio.py off ~/trio/STUDY claude        (and: on)
    python3 trio.py jobs ~/trio/STUDY
    python3 trio.py approve ~/trio/STUDY JOB

Each column also shows how much of that plan is left, as reported by the company's own tool.
Reading it uses none of the plan. "Not reported" means that the tool gives no such number.
It also shows free resets and when they expire, for tools that report them. Trio never uses one.

The discussion uses up to 6 more AI steps per round. Switch it off on the page, or with discuss = false under [loop] in
.trio/config.toml. LOG.md shows the scores before and after it.

Each column has a line with the AI's model. Click it to choose the main model, the cheaper one
for easy work, and the effort of each, from what that plan offers. A change counts from that
AI's next step. If a model is refused, the page says so and the one before it is used.

"Use cheaper models for easy work" lets the cheaper model do the Work step, and only that step,
if the author and every critic say that it is routine: mechanical and checkable. If the audit
blocks such work, the main model fixes it. The Summary tab shows which model did what, and how
often cheap work was blocked. Choices are kept in .trio/models.json.

LOG.md is the story so far and CLAIMS.md is what has been established. The full
conversation is in .trio/rounds/. Models, limits and whether experiments wait for you are
in .trio/config.toml. Tests: python3 tests/test_trio.py

## Good to know
- When one AI hits its plan limit, the other two carry on. With only one left, it waits.
- The AIs' shell commands are sandboxed to their copy of the study, but they can read
  other files on the machine. Experiments are not sandboxed: with `run = "auto"`, code the
  AIs wrote and audited runs on your computer without you seeing it first.
- Agreement between three AIs is not proof. Read the evidence before publishing.
- Google allows headless use of `agy`, including from other tools, but not as a raw model
  behind another agent. So each AI gets a whole task here, never single completions.
