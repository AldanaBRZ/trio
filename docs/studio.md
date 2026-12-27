# Studio in detail

This page describes what each part of Trio Studio does and needs. The [README](../README.md) has the short version.

## The film loop, not switched on yet

The first three steps let the team debate a brief, choose a shot list and agree on tools. A tie goes to the
earlier letter, assigned at random before the debate. Each film has a time limit and a share of each AI’s week.
Studio counts waiting time and checks plan readings between requests. Other use can count too, and one request
can go over. The loop pauses at “ready to make”. Making, watching together and another round after your feedback
come later.

## From an idea to a cut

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

## Projects

Studio opens with your projects. Each holds films that belong together, in the order of their numbers.
A film can move to another project at any time, and films without one are under "Other films". "The same in every film"
is for the look, the characters, the voices, the music, the audience, the format and the languages: new films in the
project start with it, and the AIs get it when they plan one. Films that you have already stay as they are. Removing a
project deletes no film. The projects are in `studio/projects.json` in Trio's home folder.

## Working beside Research

Studio uses the models that you last chose under Settings, or those in `CONFIG` in `trio.py`.
Claude planning needs Claude Code 2.1.248 or later for restricted mode. The two workspaces share a
login and your saved reserves, and otherwise stay apart: a film is not a study, and "Stop all" in
Research does not stop it. Studio never starts an overnight plan, experiment, paid media API call or
purchase.

If a research round works when you press "Plan with Trio", you choose: work beside it now, if every AI
has enough left for both, or wait until the round ends. A plan that waits goes before the next research
round, also after a restart, and you can stop the waiting. If Trio is closed while a plan works, the
plan is shown as stopped.

## Keep spending off

Use personal subscription sign-ins. Turn off usage credits
in Claude, automatic reload in ChatGPT and AI credit overages in Antigravity.
Studio requires confirmation before each round. Before planning and again before review, each AI
needs more than 20% of every limit that its plan reports, or more than your saved reserve if that is
higher. A limit that a plan does not have is left out, but at least one must have been read. So a plan
stops before it could use paid credits, also if you have some. An AI that has less, or whose reading
failed, is left out and named, if two others can work. Drafts that have already returned remain available.
Trio cannot verify every provider-side setting or predict how much one request
will consume. Use the manual editor if your sign-in or billing is uncertain.
The Research scheduler retains its own existing limit decisions.

## Pictures and sounds

Every shot in the shot list has a line for a picture (ChatGPT or Gemini) and one
for a sound (ChatGPT). Nothing is made by itself: you press the button, see whose plan it uses, and can stop
it. A request is sent once. If its outcome is not known, Trio says so and does not send it again. Each AI
works in an empty folder of its own. "Make the missing pictures" (or sounds) asks once and then makes them one
after the other: one that goes wrong does not stop the others, and "Stop" ends the rest. Trio takes only the one file that it asked for, checks what it is and
keeps it in the film's folder. A sound's original is kept too; if `ffmpeg` is found, you hear a copy that is
as loud as the others. For sounds, only the Sound app of your ChatGPT is on. All other GPT steps in Trio run
without any connected app.

## What you make by hand

Some tools have no way in for Trio here, such as Google's Flow, Project Genie and
Flow Music. "Make in Flow" on a shot copies its direction, links to the website, and lets you save the shot's
picture to add there. You make and download the clip yourself: Trio reads nothing from those websites and
presses nothing in them. Studio asks once where your browser saves downloads. While you make something, it looks
in that one folder for new videos, pictures or sounds, shows what it finds, and puts it into the film only when
you say so. Files that were there before are left alone, and the original stays where it is. You can also drop a
file on a shot. `hand.py` holds the list of websites.

## A draft film on your own computer

If you have the programs in the table, "Make a draft film" makes a rough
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

## Scenes for Blender

With `"blender"` in that file, naming the folder of
[Blender for Linux](https://www.blender.org/download/), each shot has "3D scene with Blender". One of the three AIs
writes the scene as a program, which uses one request of its plan. You read what one will see, and the program if
you like. Only when you press "Draw a picture" or "Draw a clip" does it run, and only in a sealed place (`bubblewrap`):
no internet, no home folder, no Windows, none of your studies or other films, and one empty folder to write in. The
graphics card can be used from there. Trio sets the size, the length (up to 10 seconds) and the quality, takes the one
file that it asked for, and closes Blender. If the scene has a fault, you see what Blender said and can let the AI repair
it, or write what should change. Blender on Windows is not used for this, because nothing would seal it.

## Moving text with Remotion

For titles, words that move and diagrams, each shot can have "Moving text with Remotion".
It works like a Blender scene: an AI writes it, you read what one will see, and it is drawn in the same kind of sealed
place. It needs no graphics card, so it does not wait for an experiment. `"remotion"` in `.home/local.json` names a
folder with three things in it (links are fine): `node`, which is [Node.js](https://nodejs.org/) for Linux; `remotion`,
a folder where you installed `remotion`, `@remotion/bundler`, `@remotion/renderer`, `@remotion/paths`,
`@remotion/shapes`, `@remotion/transitions`, `@remotion/noise`, `@remotion/layout-utils`, `react` and `react-dom` with
npm; and `chrome`, which is
[Chrome Headless Shell](https://googlechromelabs.github.io/chrome-for-testing/) for Linux.
[Remotion's licence](https://www.remotion.dev/docs/license) is its own: free for one person and for small companies, paid
for larger ones. Read it before you use it.

## Google, paid for each use

With your own key from [Google AI Studio](https://aistudio.google.com/), Gemini Omni
makes clips with sound and Lyria makes music. Open "Google, paid for each use" at the side of Studio, paste the key and
choose the most that a month may cost. The page shows the price before each use, and stops at your limit. What a use costs
is written down before the one request goes out. If Google refuses it, it is taken off again; if nobody knows how it
ended, it stays counted, and nothing is ever sent twice by itself. The prices are in `makers/google.py`, so your bill at
Google is what counts: set a limit there too.
The key is only in the memory of the page's program, because the AIs can read files here. It is in no file and no log,
other programs can't read that memory, and after a restart of the computer you paste it again. "Load it" keeps it.
Google gets the text of the shot, the film's title and, for a clip, the picture of the shot. Trio asks Google to delete a
finished clip once it is here. Google makes clips in 16:9 and 9:16, from 3 to 15 seconds.

## Where films are kept

"Delete film" moves its files to `studio-trash/` beside `studio/`. Nothing is erased.

Films and saved rounds live under `studio/` inside `TRIO_HOME` (by default
`.home/studio/`). They stay out of Research's study list, library and scout.
Only the written brief and cut go into planning tasks. Reviewers receive the
brief and other plans. The limits of the tools' sandboxes in [safety.md](safety.md) apply here too.
