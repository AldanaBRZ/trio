# trio

Claude, GPT and Gemini research a question together. A plain script passes the work
around, using each company's own command-line tool and your subscription sign-in.

One round:
1. All three propose the next step alone, then attack each other's proposals without
   knowing who wrote what. The best-scored one goes ahead, led by its author.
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

    python3 trio.py init ~/trio/STUDY [--from REPO]
    (write the question in ~/trio/STUDY/BRIEF.md)
    python3 trio.py run ~/trio/STUDY --rounds 3
    python3 trio.py jobs ~/trio/STUDY
    python3 trio.py approve ~/trio/STUDY JOB

LOG.md is the story so far and CLAIMS.md is what has been established. The full
conversation is in .trio/rounds/. `trio.py say` sends all three a message. Models, limits
and whether experiments wait for you are in .trio/config.toml.

## Good to know
- When one AI hits its plan limit, the other two carry on. With only one left, it waits.
- The AIs' shell commands are sandboxed to their copy of the study, but they can read
  other files on the machine. Experiments are not sandboxed: with `run = "auto"`, code the
  AIs wrote and audited runs on your computer without you seeing it first.
- Agreement between three AIs is not proof. Read the evidence before publishing.
- Google allows headless use of `agy`, including from other tools, but not as a raw model
  behind another agent. So each AI gets a whole task here, never single completions.
