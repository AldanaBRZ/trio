# Studio in detail

This page describes what each part of Trio Studio does and needs. The [README](../README.md) has the short version.

## The film loop, not switched on yet

All six steps can be tried with `studio.LOOP`, which is false by default. There is no switch on the page. The other
views of Studio work as before.

1. **Your wish.** Choose two or three collaborators, a time limit and a share of each
   AI’s week. Confirm that the accounts use subscriptions with paid overages off.
2. **Debate.** Each proposes a film, challenges the others, answers objections and
   scores the revised ideas. Only the other writers’ scores count. A tie goes to the
   earlier letter, assigned at random. The winner writes the shot list.
3. **Who makes what.** One proposes tools, the others object and the proposer settles
   the table. A paid suggestion shows its price. The loop uses a free alternative or
   asks for a file. It never places a paid order. Open an older “ready to make” plan
   and press **Continue** to use its saved choices.
4. **Make.** When Blender or Remotion makes both the picture and clip, Studio asks for
   one scene. It checks the opening frame, then draws the clip from the same scene.
   A picture check has two minutes. Only a change to the way it looks can send it
   back. If a review leaves the kind of change unclear, Studio asks once more.
   Movement and timing wishes go to the clip writer along with the accepted scene.
   A sound wish goes to the voice, sound or music when available. Voice tools
   speak only the script, so a wish about how to say it may stay open.
   After the first shot, up to three AIs write different scenes together, each using
   one request on its plan. They get the first accepted scene for the same tool.
   Drawing runs one at a time in the sealed area. Research tests go first on the graphics card.
   A different AI checks each piece. Studio prefers someone who did not choose
   the tool. The chooser can check another writer’s work. A visual check needs
   someone who received the pictures. Studio records any missing check.
   A piece can be remade twice in a
   turn, including changes requested during watching. If objections remain, Studio
   keeps the highest-scored attempt and shows the weakness.

   **Needs you** gives the direction, length and file type for missing pieces.
   A still, title card or silence fills a gap. On your turn, drop a file there or
   choose one and send a message to use it. The original stays where it is.
5. **Watch and criticise.** FFmpeg joins the chosen takes using the first voice
   language in the brief. Other voices stay available as separate takes. Each AI
   lists up to five faults independently. Then each votes on the other letters’
   faults. A weight of 4 or 5 out of 5 needs at least one other vote. Heavier faults
   go first, then letter and list order. A change can remake a piece, change its
   planned direction or move time between neighbouring shots. Studio joins and
   checks again if anything changes, up to three screenings per turn. It favours
   complete reviews, fewer stand-ins, less weight in agreed heavy faults and fewer
   open objections, in that order. A tie goes to the newer film.
6. **Your turn.** Play the film. Open **What is new**, **Where they disagree** and
   **What it used** for the changes, weak points, requests, time and space on disk.
   **Tell all three** sends your exact words to the group. A majority chooses where
   to resume. Without one, the earliest proposed step wins. You can choose the step
   yourself and start from any saved film. Unchanged pieces carry over. A new picture
   can also change the clip animated from it. **It is done** keeps the selected film.
   Old plans, films and takes stay on disk. Studio never clears them to make space.

**What the AIs get.** The group works with a shot list, piece directions and open
objections. A picture supplies one still, a clip up to three. The film supplies up to
twelve stills from the middle of equal intervals. Only the Claude and GPT connections
are set up for these pictures. Nobody gets audio to listen to. Studio measures length
and sound levels each second. If local Whisper is available it adds timed speech and
Studio checks the words against the script. Missing evidence is reported. The
providers receive the review material, which can include parts of files you bring.
Use invented material for testing.

**Limits and restarts.** Before you confirm, Studio estimates the time left for one
pass using earlier requests and drawing times. For an empty shot list it assumes
about five seconds per shot, up to 40 shots. The estimate leaves out waits and
extra tries. Studio keeps time for cutting and review. If the pieces will take too
long, it first allows fewer remakes, then moves slowly over stills, then leaves
shots for later. The full list stays saved. The draft lists gaps, open wishes and
the time spent on each step.

Studio waits for Research, checks reserves and counts drops in the weekly readings
before each piece or group of requests. Waiting counts. Other use can count too.
Requests in progress can go over. A new turn from a saved film carries use forward.
At the time limit only the cut can go on, for up to 90 more seconds on this PC.
**Continue** asks you to confirm fresh limits. Earlier use stays visible.
If the last requests still need a weekly reading, Studio counts the drop when
you continue, before the new allowance starts. Other use during the gap can count.
Pause or stop to keep the work so far. An interruption or a limit during planning keeps
the same writers for **Continue**. Studio can finish with the proposals it saved.
If every proposal was lost, start a new plan. After a restart Studio can repeat
interrupted local work. A lost request or subscription order is marked unknown
and never automatically sent again.

**Counting requests.** For a first turn with a fixed team, usable replies, no extra
messages and no interruptions, the winner gets seven planning requests and each other
AI gets five. Add two per AI for each screening. Add one for each comparison assigned
to that AI, plus one per picture, sound or scene it makes on its plan. A local render,
recognition or join uses no AI request.

For example, take three shots with one local picture and one local clip each,
no scene writing, no other pieces, and stills available to all independent checkers. Six to eighteen
versions are checked. The ranges include one to three screenings.

| Team | Winner and tool chooser | Each other AI | Whole team |
|---|---:|---:|---:|
| Three, two checkers sharing equally | 9–13 | 10–20 | 29–53 |
| Two, one checker | 9–13 | 13–29 | 22–42 |

With three AIs and only one eligible checker with pictures, that checker gets
13–29 and the other gets 7–11. Hand-only rows need no comparison until a file
arrives. Three shots can have up to 19 rows with two voice languages, sound and
moving text on each and one music track. That allows up to 57 comparisons and
36 plan orders shared across the team. For either team size, a conservative
budget is 9–70 requests for the chooser and 7–68 for each other AI. For any
one version an AI can make it or check it, never both. Those individual ceilings cannot all occur together with
three AIs. A malformed planning reply can add one retry for that request, up to
seven extra for the winner and five for each other AI with the same team.
An unclear picture change can add one retry of the comparison or film review.
Each nudge adds a routing request per AI and starts a new turn. There is no
fixed request count across all turns.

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

Open a project to talk about all its films. You can start with an empty project.
**Right now** shows current work and links to each waiting plan. **Ready for you to watch**
has a player for the latest saved version of each film. **All films** puts linked
films first, newest first, then lists the other films in number order. **More options**
lets you rename or remove the project, import an exported film or open a blank
film. Removing a project keeps its films under **Other films**. You can move a
film from its brief.

### Watch films you made outside Trio

Open **Find finished videos on this PC** and paste a folder such as
`C:\Films\Out` or `/mnt/c/Films/Out`. Press **Find videos**. Review the names,
lengths and dates. Only a file with the same name as the film is ticked. Everything
else is marked **Unclear**. Untick anything you want to skip or choose another file.
Use **Choose other videos** if the names differ. Press **Link** to
save the links. Open a film and press **Unlink** to forget its links.
The files stay where they are. Playback depends on your browser's codecs.

Trio checks the linked folders when you open the project or a film.
If it finds a newer copy or a new video that fits, it asks once whether to link it.
Nothing is replaced without your **Yes**. Folders named after a language, such as
`EN` and `ES`, count as the language of the videos in them.
Look under **Older versions** for earlier links. A file changed in place needs your approval
again. If a folder is too large, search a smaller one. A search checks up to
five levels of subfolders, 3,000 entries, 250 videos and eight seconds of work.

For an install, put a JSON list in `studio/link-videos.json` in Trio's home
folder (normally `.home`). Use the film ID after `#` on its page. For example

```json
[
  {"film":"0123456789abcdef","folder":"C:\\Films\\Out","file":"04 EN Lantern.mp4"},
  {"film":"fedcba9876543210","folder":"/mnt/c/Films/Out","file":"04 ES Luz.mp4"}
]
```

Run `python3 trio.py link-videos`. This list confirms the files directly.
Each file can be a name inside the folder or an absolute path within it.
Trio keeps the links in each film's own `videos.json`, separate from the
exported plan. The AIs get only the finished state, who made it, its length
and whether the plan's last edit predates the video. The install list is
read only when you run the command.

### Ask a question or get a plan

Type a message or pick a suggestion. The choice above the box starts at **Suggest a plan**
and follows your words until you choose for yourself.
The first time you send a message in a project, check that the team's subscriptions
have paid extras and automatic purchases off. Studio remembers that check for this
project for 30 days. It asks again if the team changes.

- **Ask a question** asks the available AI with the most of its week left above
  your reserve or 20%, whichever is higher. Studio checks just before asking. An AI
  without a weekly reading comes last. If one cannot answer, the others can try once each.
- **Suggest a plan** needs at least two AIs. Studio checks their limits, asks for
  ideas at the same time, then asks for one criticism and one common plan. That
  takes up to five text requests with three AIs or four with two.
  Open **How they decided** to see their discussion and any missing replies. If the
  final answer fails, Studio shows a saved proposal if it has one.

The page estimates the share of the week per request from drops between readings,
rounded to the nearest half percent. Other use can affect that number.
Studio ignores missing study folders and leaves out an AI switched off in every
study. With no studies it starts with all three. Each request waits for its turn
and checks the usual reserves. You can send a message during a film. It waits for
the current work to end.

The AIs get the message, recent conversation, shared details, parts of the written
briefs and openings, picture and sound counts and which films you can watch.
Plans name each film by title or code and say when it will be made for the first
time from its shot list. Screening notes and footage stay out of these discussions.
Studio saves your message before the first request. After a restart it can finish
the discussion without repeating a request that may have gone out.
**Stop discussion** keeps your message.

### Decide about a plan

**Send** makes no film. **Ask for changes** takes another sentence and asks for a
new proposal. **Set aside** keeps a plan in the conversation. **Bring back** checks
the plan, films, shared details, team and prices again. It starts no work.
Each new plan shows the length of each film, its work time limit and what viewers will notice. Open
**Exact directions** to read the full instructions, including on older plans.
**Start** is disabled while making films from project plans is switched off, as it
is by default. You can still talk, plan, edit films and watch saved drafts.

With the film loop enabled for testing, **Start** covers the listed films in order.
It always needs a fresh subscription check and covers the full directions even
when they are folded away.
The jobs on the plan tell each writer what to focus on during planning and review.
The loop chooses tools for individual pieces. Before sending a wish, open **Film
limits** to set working time and a share of each AI’s week per film. The plan shows the
total for all films. Waiting counts. A step in progress may go slightly over the weekly share.
Cutting can take up to 90 more seconds per film. Research tests
go first on the graphics card. Project plans cannot place paid orders.

Studio checks the plan, team, shared details, films and prices again before starting.
If something changed, ask for a new plan. **Stop this film** skips to the next film.
**Stop whole plan** also cancels the rest. A limit or an interruption that needs your
attention stops the plan. Originals and older versions stay on disk.

### Keep a rule

Open **Rules for all films** for style, characters, voices, rules, music, audience,
format and languages. **Use for all films** copies a wish there for you to edit.
Press **Save** to keep changes. To forget something, clear it and save. These are
the same details older projects kept under **The same in every film**. New films use
them and the AIs get them when planning. Existing films stay as they are.

Projects live in `studio/projects.json` in Trio’s home folder. Each conversation
has its own `studio/project-<id>.json` file. Opening an older project does not change it.

## Working beside Research

Studio uses the models that you last chose under Settings, or those in `CONFIG` in `trio.py`.
Claude planning needs Claude Code 2.1.248 or later for restricted mode. The two workspaces share a
login and your saved reserves, and otherwise stay apart: a film is not a study, and "Stop all" in
Research does not stop it. Studio never starts an overnight plan or an experiment, and it buys
nothing by itself. Paid music or a paid clip is made only when you order it yourself.

If a research round works when you press "Plan with Trio", you choose: work beside it now, if every AI
has enough left for both, or wait until the round ends. A plan that waits goes before the next research
round, also after a restart, and you can stop the waiting. If Trio is closed while a plan works, the
plan is shown as stopped.

## Keep spending off

Use personal subscription sign-ins. Turn off usage credits
in Claude, automatic reload in ChatGPT and AI credit overages in Antigravity.
Studio requires confirmation before each round. Before planning and again before review, each AI
needs more than 20% of every limit that its plan reports, and of its week more than your saved reserve if
that is higher. A limit that a plan does not have is left out, but at least one must have been read. So a plan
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
stop it, and after a restart it goes on with the version you started the draft with. Later edits stay in the editor.
An experiment of a study always goes first on the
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
The written brief, the details that all films of a project share and the cut go into planning tasks. Reviewers
receive the brief and other plans, and in the film loop also stills and measurements of the pieces. The limits of the tools' sandboxes in [safety.md](safety.md) apply here too.
