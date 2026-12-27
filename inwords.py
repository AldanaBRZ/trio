"""What came of an experiment, in a few plain words: one AI writes them, another checks them against the files.

The words are only for the person. They are kept beside the study and never change a result. Trio itself checks the
lengths and that every number stands in the files, and shows nothing that did not pass."""
import json
import re

import view

ANSWERS = ("yes", "no", "cannot say")
WORDS = {"question": 16, "why": 24, "next": 14, "person": 12}  # with the answer about 60 words at most
TRIES = 2          # times that the words are written for one experiment
ROWS = 4
LOOK = 200_000     # characters read from each file, to look for the numbers

WRITE = """\
The experiment {id} has ended. Say in a few plain words what came of it, for the person you work for. They are clever
but no specialist, and they read nothing else about it. Read results/{id}/ (answer.json and summary.md first), what the
top of {script} says about its question and its outcomes, and _trio/handed-in.json, the words with which they approved it.
Change no file, and run nothing but what it takes to read.

- "question": what the experiment asked, as one question, at most {question} words.
- "answer": "yes", "no" or "cannot say", as an answer to exactly that question. If the script's own outcome is unclear or
  a part of it cannot be told, it is "cannot say". Never make a result stronger than the script does.
- "why": the reason for this answer, at most {why} words. If it is "cannot say", say what was missing.
- "next": what follows from it by the rule that was fixed before the run, at most {next} words.
- "person": what the person has to do now, at most {person} words, or "" if nothing.
- "bars": the one to four counts that decide the answer, as {{"label": "at most 7 words", "count": 3, "of": 40}}. Whole
  numbers that stand in the files, or that are sums of counts there. The labels tell the counts apart by themselves, and
  say "tried to" where something was only attempted. The person sees the time, the number of replies and the unusable
  ones beside your words, so leave those out.
No technical terms, no names of files, scripts, functions or parts, no abbreviations. End with only this JSON:
{{"question": "...", "answer": "...", "why": "...", "next": "...", "person": "", "bars": [{{"label": "...", "count": 0, "of": 0}}],
"from": ["for each number that is a sum: where its parts stand"]}}"""
AGAIN = "\n\nYour last words were not used. They are in _trio/words.json, and what was wrong with them is in _trio/wrong.json. Correct that."
CHECK = """\
Another AI has put the result of the experiment {id} into a few plain words for the person, who reads nothing else about
it. They are in _trio/words.json. Check them against results/{id}/ and the top of {script}: work out each number again
from the files, and see whether the answer fits the question, whether it is as careful as the script's own outcome, and
whether anything is left out that would turn the person's understanding around. Block only for that: a wrong number, a
wrong or too strong answer, or a sentence from which they would believe something false. The words have to be very short
(about 60 in all), so a detail, a definition or a condition that is left out is no reason to block, and neither is style.
The person sees the time, the number of replies and the unusable ones beside the words. Change no file. End with only this JSON:
{{"verdict": "pass" or "block", "checked": ["what you worked out again"], "wrong": ["what is wrong and how it should read, one line each"]}}"""


def tidy(x, few):
    """The words as they may be shown, and what is wrong with them, one line each."""
    x, bad = x if isinstance(x, dict) else {}, []
    out = {k: few(x.get(k), n) for k, n in WORDS.items()}
    bad += [f"\"{k}\" is missing or has more than {n} words." for k, n in WORDS.items() if not out[k] and (k != "person" or str(x.get(k) or "").strip())]
    out["answer"] = " ".join(str(x.get("answer") or "").lower().split())
    if out["answer"] not in ANSWERS:
        bad.append("\"answer\" is not one of: " + ", ".join(ANSWERS) + ".")
    whole, rows = lambda n: type(n) is int and n >= 0, x.get("bars")
    out["bars"] = [{"label": few(r.get("label"), 7), "count": r.get("count"), "of": r.get("of")} for r in rows[:ROWS] if isinstance(r, dict)] if isinstance(rows, list) else []
    if not out["bars"] or len(out["bars"]) != len(rows):
        bad.append(f"\"bars\" needs one to {ROWS} counts.")
    for r in out["bars"]:
        if not r["label"] or not whole(r["count"]) or not whole(r["of"]) or not r["of"] or r["count"] > r["of"]:
            bad.append("Each of the \"bars\" needs a label of at most 7 words and two whole numbers, the first not larger than the second.")
            break
    said = " ".join([*(out[k] for k in WORDS), *(r["label"] for r in out["bars"])])
    if odd := re.findall(r"\S*(?:_|\w\.\w{2,4}\b|/\w)\S*", said):
        bad.append("These look like names of files or parts: " + ", ".join(odd[:5]) + ".")
    return out, list(dict.fromkeys(bad))


def numbers(x, files, summed):
    """The numbers in the words that stand in no file and are not said to be sums, one line each."""
    text = "\n".join(files)
    have = set(re.findall(r"\d+(?:\.\d+)?", text))
    said = [n for k in WORDS for n in re.findall(r"\d+(?:\.\d+)?", x[k])] + [str(r[k]) for r in x["bars"] for k in ("count", "of")]
    known = " ".join(map(str, summed)) if isinstance(summed, list) else ""
    lost = [n for n in dict.fromkeys(said) if n not in have and not re.search(rf"(?<!\d){re.escape(n)}(?!\d)", known)]
    return [f"The number {n} stands in no file of this experiment, and \"from\" does not say how it was added up." for n in lost]


def read(folder, files=None):
    """The text of what an experiment wrote, for looking up numbers."""
    out = []
    for f in sorted(folder.glob("*")):
        if files is not None and (str(f.relative_to(folder.parent.parent)) not in files or f.name in ("run.json", "progress.json")):
            continue
        if f.suffix in (".json", ".md", ".txt") and f.is_file() and not f.is_symlink():
            with f.open(errors="replace") as o:
                out.append(o.read(LOOK))
    return out


def make(T, s, j):
    """Write and check the words for one experiment. What stops an AI stops only this, never the round."""
    id, f, few = j["id"], s.meta / "words" / f"{j['id']}.json", view.few
    if not s.verified().get(id):
        return
    told = {"id": id, "script": j["script"], **WORDS}
    old = T.read_json(f, {})
    for turn in range(len(old.get("tries", [])), TRIES):
        on = list(dict.fromkeys([*T.helpers(s), *s.awake()]))  # the one with most left writes
        if len(on) < 2:
            return
        lead, other = on[0], on[1]
        last = (old.get("tries") or [{}])[-1]
        s.step("words")
        more = {"words__json": last.get("words"), "wrong__json": last.get("wrong")} if last else {}
        got = s.each([lead], lambda a: s.call(a, s.copy(f"{a}-words", handed_in__json=s.handed_in(j), **more), WRITE.format(**told) + (AGAIN if last else ""), "question", rest=False, easy=True)).get(lead)
        if not got:
            return  # nothing was written, so it does not count as a try
        x, wrong = tidy(got, few)
        files = s.verified().get(id)
        if not files:
            return
        wrong = wrong or numbers(x, read(s.dir / "results" / id, files), got.get("from"))
        if not wrong:
            s.step("wordscheck")
            v = s.each([other], lambda a: s.call(a, s.copy(f"{a}-words", words__json=x | {"from": got.get("from")}, handed_in__json=s.handed_in(j)), CHECK.format(**told), "verdict", rest=False, easy=True)).get(other)
            if not v:
                return
            wrong = [str(w)[:600] for w in v.get("wrong") or []] if isinstance(v.get("wrong"), list) else []
            if v.get("verdict") != "pass" and not wrong:
                wrong = ["The AI that checked it did not pass it."]
            wrong = [] if v.get("verdict") == "pass" else wrong
        old["tries"] = [*old.get("tries", []), {"by": lead, "check": other, "words": x, "wrong": wrong}]
        if not wrong:
            old |= {"words": x, "by": lead, "check": other}
        f.parent.mkdir(exist_ok=True)
        T.write_json(f, old)
        T.say(f"experiment {id}: " + (f"{T.NAMES[lead]} put the result in plain words, and {T.NAMES[other]} checked them" if not wrong else "the plain words did not pass the check"))
        if not wrong:
            return


def show(s, T, id, verified=None):
    """The words that passed, or None."""
    if id not in (s.verified() if verified is None else verified):
        return None
    x = T.read_json(s.meta / "words" / f"{id}.json", {})
    w = x.get("words") if isinstance(x, dict) else None
    return w | {"by": T.NAMES.get(x.get("by"), ""), "check": T.NAMES.get(x.get("check"), "")} if w and not tidy(w, view.few)[1] else None
