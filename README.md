# Trio

Trio gives one research question to Claude, GPT and Gemini and has them work on it against each other. One of them does the next step, the other two try to break it, and you can see which work passed on a local web page. By default, experiments wait for your approval. Studies marked **Automatic tests** can run them without asking.

I built it for my own questions about AI safety. I have a subscription to all three, a gaming PC with one graphics card, and no wish to copy answers from one chat window to the next.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/home-night.webp">
  <img src="docs/images/home-day.webp" alt="Trio's home page: one experiment waits for a decision, two studies are running, and bars show what is left of each AI's plan.">
</picture>

*The home page in its day or night look, whichever matches your GitHub theme. The studies and numbers in all pictures here are invented.*

## What happens in a round

Each AI proposes a next step without seeing the others' ideas. Then they criticise each other's plans, with the names hidden, and may answer their critics. The plan with the best score goes ahead, and its author does the work in a separate copy of the study.

Now comes the part I care about most. The other two get the finished work with the order to break it: run the code, work out the numbers again, open the sources. If they find a serious fault, the author has two tries to repair it. Work that passes is merged into the study. Work that doesn't is put aside on its own git branch, and Trio asks you how to go on.

![A study's page while GPT and Gemini check Claude's work. On top are the question, the findings so far and the steps to an answer.](docs/images/study.webp)

When a step needs an experiment, the AIs write the script and say in plain words what it does, how long it takes and what each result would mean. It waits until you approve it, then runs in a sandbox, without internet unless the text you approved asks for it.

![An experiment that waits for approval, with its length, what it uses and what you will know after it.](docs/images/approval.webp)

Several studies can take turns or run side by side. **How far** on Home and in each study shows how many of six steps are done, from the question to the write-up. **Pause** lets the current round finish. **End study** keeps the work and stops all new work on that study. **Reopen** leaves it paused. Trio keeps an eye on what is left of each plan, holds back the share you want for yourself, and waits for a reset instead of dropping a round halfway. The details are in [docs/research.md](docs/research.md).

## Studio

The second half of Trio plans short films. The AIs pitch a cut and review each other's, and you edit the shot list. From there you can have pictures and sounds made with your plans, or a rough draft of the whole film with programs on your own computer. [docs/studio.md](docs/studio.md) lists what each part needs.

![The shot list of a made-up film, with the text, picture and sound for each shot.](docs/images/studio.webp)

## Set it up

You need Linux, or Windows with WSL2, and Python 3.11 or later. I have only used it on Ubuntu 24.04 under WSL2. You also need at least two of these command-line tools, each signed in to your own account: `claude`, `codex` and `agy`.

```sh
sudo apt-get install -y git bubblewrap socat
git clone https://github.com/AldanaBRZ/trio.git
cd trio
python3 trio.py doctor            # gives each AI one tiny task
python3 trio.py init ~/my-study   # makes a study
python3 trio.py ui ~/my-study     # opens the page
```

Write your question into `BRIEF.md` in the new study. [examples/brief.md](examples/brief.md) shows what a good one looks like. On Windows, `python3 trio.py shortcut` puts Trio on the desktop.

To look around without using up any plan, run `python3 trio.py ui`, open Studio, start a new film and choose **Try an example**.

## Before you run it

- **The AIs can read other files on your computer**, and they can use the web. They write only to their copy of the study. Don't run Trio on a machine with something they must not see.
- **It uses your plans quickly.** One round is many long requests to every AI. Turn off paid overage in each provider's settings, because Trio can't enforce that for you.
- **Check the terms.** Whether you may run these tools from a script is between you and each company, and the rules change.
- **Three AIs that agree can still be wrong.** They can share a mistake. Read the evidence before you rely on it.

[docs/safety.md](docs/safety.md) says what the sandbox stops and what it doesn't. No security expert has looked at it.

## How far along it is

Trio is young: the first version is from 25 December 2026. The research side has done dozens of rounds and more than a dozen experiments with the real AIs, all on my PC. Some rarer paths have only been tried with stand-in programs, and Studio has made one short draft film so far. Nothing found with Trio has been published or checked by other people.

If something breaks, please [open an issue](https://github.com/AldanaBRZ/trio/issues).

## More

- [Research in detail](docs/research.md): audits, known faults, several studies, limits, nights
- [Studio in detail](docs/studio.md): projects, pictures, sounds, local programs, paid tools
- [Claude credit](docs/claude-credit.md): using a monthly API credit for some steps
- [Safety](docs/safety.md)
- [Commands, tests and adding your own parts](docs/development.md)

Trio is a personal project and has no connection to Anthropic, OpenAI or Google. [MIT licence](LICENSE).
