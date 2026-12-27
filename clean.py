"""Goes through the known faults of a study until they are fixed, or until it is known why not.

A pass has two halves. First one AI sorts the faults that nobody has looked at again, and another AI
checks that: what no longer matters is closed with a reason. Then one AI repairs up to eight of the
rest and the others check only those repairs. What they do not pass never gets into the study.

This is no research round. It has no number, changes nothing in the question, the design or the
finished results, and touches no file of an experiment that runs or waits for the person. The rounds
go first: a pass only takes a place that no round can use. Everything it knows is in
.trio/clean.json, which only the program that cleans writes. `T` is trio.py."""
import json
import re
import shutil
import time

MOST, BATCH, TRIES = 3, 8, 2  # passes in one go, faults repaired in a pass, tries for one fault
WEIGHTS = ("conclusion", "harm", "detail")
KINDS = {"unused": "The code is not used any more.", "fixed": "It is fixed already.", "cannot": "It cannot happen in the protected area."}
PARTS = {"sort": (("plain", "In plain words"), ("lines", "Sorted")), "sortcheck": (("lines", "Checked"),),
         "repair": (("short", "In one line"), ("summary", "Changed"), ("lines", "Fault by fault")),
         "recheck": (("verdict", "Verdict"), ("lines", "Fault by fault"), ("blocking", "Must be fixed"), ("checked", "Checked"))}

SORT = """\
_trio/faults.json lists known faults of this study that did not stop its work. Nobody has looked at them
again since they were found. Go through all of them and say for each one, from the files as they are now:
- "matters": it can still happen, and could change a conclusion, do harm or lose data, or is a detail
 that is still wrong.
- "gone": it no longer matters, and that can be checked. Only for one of three reasons: "unused" (nothing
 that the study still runs or cites uses that code or text), "fixed" (it is right already) or "cannot" (the
 protected area makes it impossible: experiments there can write only to their copy of the study and to
 $TRIO_OUT, see nothing else of the home folder, have no internet unless they asked for it, and nobody
 else uses this computer's account). A result that was made with that code still stands on it, so code
 of a finished experiment that the study cites is in use.
- "person": only the person can decide it, because every repair would change the question, the design or
 the test situations, or needs something only they have.
In doubt it is "matters". Open the place that the fault names, and run something small where that settles it.
Change nothing in this folder. End with only this JSON, with one entry for each fault:
{"plain": "one plain sentence: what you found in all",
 "faults": [{"id": "...", "is": "matters" or "gone" or "person",
 "weight": "conclusion" or "harm" or "detail", "kind": "unused" or "fixed" or "cannot" or "",
 "why": "the reason in one sentence of at most 25 everyday words, for a reader who does not program",
 "check": "how to check it: file, line, command", "ask": "for person: the decision, as one plain question"}]}"""

SORTCHECK = """\
Another AI sorted the known faults of this study, in _trio/sorted.json. The faults are in
_trio/faults.json. A fault that it calls "gone" will be closed and not repaired, so try to show that it can
still happen: open the place, follow what uses the code, and run it where that settles it. Look at each
"person" too: is there a repair that leaves the question, the design and the test situations alone? Then
it is not for the person. Check the weights last. Change nothing in this folder.
End with only this JSON, with one entry for each fault:
{"faults": [{"id": "...", "right": true or false, "weight": "conclusion" or "harm" or "detail",
 "why": "what you checked, at most 25 words"}]}"""

REPAIR = """\
_trio/repair.json lists known faults of this study. Repair these faults here, in the files, the ones that
could change a conclusion first, and nothing else. No new features, no new experiments, no clean-up beside them.
Never change the question, the design, the test situations, or a finished result.
The files in _trio/keep.json belong to an experiment that runs or waits for the person's approval. They stay
as they are. If a fault can only be repaired there, leave it and say so.
Test each repair on a tiny case, also that what worked before still works. If one cannot be done safely,
take it back and leave that fault open: that is a good answer.
_trio/finished.json lists finished experiments with the code that they used. If you change code that reads, counts
or judges replies, count the saved replies of each of them again with the new code, without asking any model.
The old files in results/ stay as they are. Write the new count to recounts/EXPERIMENT/ beside them, with a
short README.md that says how it was made, and compare the two. If your change cannot touch the count of an
experiment, say why.
End with only this JSON:
{"short": "one plain sentence of at most 25 words: what is repaired", "summary": "what you changed and how you tested it",
 "faults": [{"id": "...", "done": true or false, "how": "one plain sentence of at most 25 words",
 "files": ["path of every file that this repair changed, added or deleted, also tests and recounts"]}],
 "recounts": [{"experiment": "...", "counted": true or false, "changes": true or false,
 "plain": "one plain sentence of at most 30 words: old number, new number, and if the result changes; or why no new count is needed"}]}"""

AGAIN = """
This is the second and last try. What the others found is in _trio/audits.json, and your account of the first try
is in _trio/summary.json. Repair what they are right about, or take that one repair back."""

RECHECK = """\
Another AI repaired known faults of this study. The faults are in _trio/repair.json, its account in
_trio/summary.json, its changes in _trio/changes.diff, already applied in this folder. Check only these
repairs. Do not trust the account: open the files, run the code, and try each fault once more.
Say for each fault that it calls done if it is really fixed. A fault that it left open does not block.
Block if a repair causes a new fault, breaks something that worked, changes the question, the design, the test
situations or a finished result, adds something that no fault asked for, or hides a fault instead of
repairing it. _trio/finished.json lists finished experiments with their code. If a change can touch how replies are
read or counted, check the new count in recounts/ against the saved replies yourself. Block if it is missing
or wrong, or if what is said about the result is.
Other faults that you happen to see and that these repairs did not cause go in "known". They do not block.
Your copy is thrown away, so report problems and do not fix them. End with only this JSON:
{"verdict": "pass" or "block", "checked": ["what you ran or opened"],
 "faults": [{"id": "...", "fixed": true or false, "why": "at most 25 words"}], "blocking": ["..."],
 "from": ["the id of every fault whose repair causes something in blocking. Empty if you cannot say it for all of them"],
 "known": [{"text": "what could go wrong, in one sentence of at most 25 everyday words, for a reader who does
 not program", "place": "file and lines, and what exactly is wrong there", "when": "when it would matter"}]}"""


def read(meta):
    try:
        d = json.loads((meta / "clean.json").read_text())
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    return {"sorted": {}, "gone": {}, "person": {}, "fixed": {}, "tries": {}, "new": [], "runs": []} | d


def begin(data):
    """The faults that a clean-up found itself, in the form of the list, before the rounds are read."""
    return {x["id"]: {k: x[k] for k in ("id", "text", "place", "when", "round", "pass")} | {
        "full": "", "by": [x["by"]], "root": 0, "aside": False, "fixed": 0} for x in data.get("new") or []}


def mark(f, data, want):
    """What the clean-ups know about one fault: its state, and why. The person's own word goes first."""
    id = f["id"]
    if done := (data.get("fixed") or {}).get(id):
        f["fixed"], f["cleaned"] = f["fixed"] or f["round"] or 1, done["t"]
    gone, ask, sorted_ = ((data.get(k) or {}).get(id) for k in ("gone", "person", "sorted"))
    if gone:
        f["gone"] = {k: gone[k] for k in ("why", "kind", "by", "checked", "t")}
    f["state"] = "fixed" if f["fixed"] else want if want in ("next", "left") else "gone" if gone and want != "back" else "open"
    if f["state"] in ("open", "next"):
        f["ask"], f["weight"] = (ask or {}).get("ask", ""), (sorted_ or {}).get("weight", "")


def open_(faults):
    return [f for f in faults if f["state"] in ("open", "next")]


def todo(faults, data, run=None, chosen=()):
    """(nobody has sorted them yet, still to repair). What this run found itself waits for the next one."""
    new, fix, mine = [], [], set((run or {}).get("added", ()))
    for f in open_(faults):
        if f["id"] in mine or f["id"] in data["person"]:
            continue
        if f["id"] in data["sorted"] or f["id"] in data["gone"]:  # one that was closed and that the person opened again
            if data["tries"].get(f["id"], 0) < TRIES:
                fix.append(f)
        else:
            new.append(f)
    rank = lambda f: (f["state"] != "next", WEIGHTS.index((data["sorted"].get(f["id"]) or data["gone"].get(f["id"]) or {}).get("weight", "detail")))
    return new, sorted(fix, key=rank)


def verdicts(rows, sorted_, checked, by, checker, now):
    """What two AIs together say about each fault. One is closed, or put to the person, only if both agree."""
    a = {x["id"]: x for x in sorted_ if isinstance(x, dict) and isinstance(x.get("id"), str)}
    b = {x["id"]: x for x in checked if isinstance(x, dict) and isinstance(x.get("id"), str)}
    gone, person, matters = {}, {}, {}
    text = lambda x, k, n=400: " ".join(str(x.get(k) or "").split())[:n]
    for r in rows:
        x, y = a.get(r["id"]), b.get(r["id"])
        if not x or not y:
            continue  # it stays unsorted, for the next pass
        says = [w for w in (x.get("weight"), y.get("weight")) if w in WEIGHTS]
        weight, agree = min(says, key=WEIGHTS.index) if says else "conclusion", y.get("right") is True
        if x.get("is") == "gone" and agree and x.get("kind") in KINDS and text(x, "why") and text(x, "check"):
            gone[r["id"]] = {"why": text(x, "why"), "kind": x["kind"], "check": text(x, "check"), "by": by, "checked": checker, "t": now, "weight": weight}
        elif x.get("is") == "person" and agree and text(x, "ask"):
            person[r["id"]] = {"ask": text(x, "ask"), "why": text(x, "why"), "t": now, "weight": weight}
        else:
            matters[r["id"]] = {"weight": weight, "why": text(x, "why"), "t": now}
    return gone, person, matters


def ending(run, left):
    """Why no more passes follow, or "". left: whether there is still something that it may do."""
    whole = [p for p in run["passes"] if not p.get("cut")]
    if not left:
        return "empty"
    if whole and len(whole[-1]["gone"]) + len(whole[-1]["fixed"]) < max(1, len(whole[-1]["added"])):
        return "worse"
    return "most" if len(whole) >= MOST else "cut" if len(run["passes"]) - len(whole) >= 2 else ""


ENDS = {"empty": "It went through the whole list.", "most": f"It ended after {MOST} passes.",
        "worse": "It ended because its last pass closed fewer faults than it added.",
        "cut": "It ended because an AI could not go on, twice.", "stop": "It was stopped.", "limits": "It ended because fewer than two AIs had enough left."}


def report(run, faults):
    """One line about a run, and the reasons for below the fold."""
    got = lambda k: [i for p in run["passes"] for i in p[k]]
    by, start = {f["id"]: f for f in faults}, run["start"]
    fixed, gone, person, added = got("fixed"), got("gone"), got("person"), got("added")
    left = max(0, start - len(fixed) - len(gone))
    n = lambda k, one, many: f"{k} {one if k == 1 else many}"
    says = f"{n(start, 'fault', 'faults')}: {len(fixed)} fixed, {n(len(gone), 'no longer matters', 'no longer matter')}, {left} left"
    if person:
        says += f" ({len(person)} for you to decide)"
    word = lambda i: (f := by.get(i)) and (f.get("plain") or f["text"] or f["full"][:200]) or i
    counts = [x for p in run["passes"] for x in p["recounts"]]
    return {"t": run["t"], "end": run.get("ended", 0), "night": bool(run.get("night")), "passes": len(run["passes"]), "says": says + ".",
            "why": ENDS.get(run.get("why"), ""), "changes": [x["plain"] for x in counts if x["changes"]],
            "same": sum(x["counted"] and not x["changes"] for x in counts),
            "fixed": [word(i) for i in fixed], "added": [word(i) for i in added],
            "gone": [{"text": word(i), "why": by[i]["gone"]["why"] if i in by and by[i].get("gone") else ""} for i in gone],
            "person": [{"text": word(i), "ask": by[i].get("ask", "") if i in by else ""} for i in person],
            "back": [p["back"] for p in run["passes"] if p["back"]]}


def uses(start, files):
    """The files that a text names, and what those name in turn. files: path -> text."""
    seen, new = set(), [start]
    while new:
        at = new.pop()
        text = files.get(at, "") if at.endswith((".py", ".sh", ".js")) else ""  # a note that names a file does not use it
        for f in files:
            stem = re.escape(f.rsplit("/", 1)[-1])
            mod = re.escape(f.rsplit("/", 1)[-1][:-3]) if f.endswith(".py") else ""
            if f not in seen and f != start and (re.search(rf"(?<![\w.-]){stem}(?![\w-])", text) or mod and re.search(
                    rf"(?m)^\s*(?:from|import)\s+[\w., ]*\b{mod}\b", text)):
                seen.add(f)
                new.append(f)
    return seen | {start}


CODE = (".py", ".sh", ".js", ".json", ".jsonl", ".csv", ".toml", ".yaml", ".yml", ".txt", ".md")


def code_of(s, ref="HEAD"):
    """The text files of the study at a commit, without results and notes that no script reads."""
    out = {}
    for line in s.git("ls-tree", "-r", "-l", ref).splitlines():
        info, path = line.split("\t", 1)
        size = info.split()[-1]
        if path.endswith(CODE) and size.isdigit() and int(size) < 400_000 and path.split("/")[0] not in (
                "results", "recounts", "BRIEF.md", "LOG.md", "CLAIMS.md", "PITCHES.md", "stages.json"):
            try:
                out[path] = s.git("show", f"{ref}:{path}")
            except UnicodeDecodeError:
                pass  # no text
    return out


def finished(s, files):
    """Finished experiments with saved results, and the code that made them."""
    return [{"experiment": j["id"], "script": j["script"], "results": f"results/{j['id']}/", "code": sorted(uses(j["script"], files))}
            for j in s.state["jobs"] if j["status"] == "finished" and j.get("files")]


def kept_files(s, files):
    """The files of every experiment that runs or waits for the person, at the commit that was audited."""
    ids = {j["id"] for j in s.waiting()} | {j["id"] for j, _ in s.running()}
    out = set()
    for j in s.state["jobs"]:
        if j["id"] in ids:
            out |= uses(j["script"], files)
    return sorted(out)


def able(T, s, beside):
    """The AIs that may clean now, the one that did the least of it first. Each keeps what the person keeps, and beside
    other studies also enough for their rounds."""
    ais = s.awake()
    low = {x["ai"] for x in T.too_low(ais)}
    did = read(s.meta).get("did", {})
    return sorted((a for a in ais if a not in low and not (beside and T.tight([a], beside + 1))), key=lambda a: did.get(a, 0))


def why_not(T, s, run=None, digest=None):
    if s.paused():
        return "This study is paused."
    return why_none(T, s, run, digest)


def why_none(T, s, run, digest):
    """Why no clean-up of this study can start now, or ""."""
    if (s.meta / "open.json").exists():
        return "Its round is not finished yet."
    if (rec := s.last_record()) and not T.kept(rec):
        return "Its last round was set aside. Choose first how it goes on."
    if s.changed_results(digest) if digest else s.changed_results():
        return "A finished result was changed by hand. Look at that first."
    new, fix = todo(s.known(), read(s.meta), run)
    return "" if new or fix else "Nothing on its list can be cleaned up."


class Cut(Exception):
    """An AI could not go on. What was sorted is kept, and the rest is tried again another time."""


def ask(T, s, a, step, task, need, ref="HEAD", extra="", **files):
    folder = s.copy(f"{a}-{step}", ref, **files)
    try:
        return s.call(a, folder, task + extra, need), folder
    except T.Unavailable as e:
        raise Cut(f"{T.NAMES[a]} could not go on: {e}") from e


def words(rows, text):
    return [f"{r.get('id')}: {text(r)}" for r in rows if isinstance(r, dict)]


def sort(T, s, data, p, rows, ais):
    a, b = ais[0], ais[1]
    s.step("sort")
    T.say(f"clean-up: {a} leads the sorting of {len(rows)} known faults")
    shown = [{"id": f["id"], "fault": f["text"] or f["full"], "place": f["place"], "when": f["when"], "round": f["round"],
              **({"note": "from a round that was set aside, so see first if it holds in the study as it is"} if f["aside"] else {})} for f in rows]
    one, _ = ask(T, s, a, "sort", SORT, "faults", faults__json=shown)
    one["faults"] = one["faults"] if isinstance(one["faults"], list) else []
    s.talk("sort", a, [b], one | {"lines": words(one["faults"], lambda r: f"{r.get('is')}, {r.get('weight')}. {r.get('why')}")})
    s.check_stop()
    s.step("sortcheck")
    clean = [{k: x.get(k) for k in ("id", "is", "weight", "kind", "why", "check", "ask")} for x in one["faults"] if isinstance(x, dict)]
    two, _ = ask(T, s, b, "sortcheck", SORTCHECK, "faults", faults__json=shown, sorted__json=clean)
    two["faults"] = two["faults"] if isinstance(two["faults"], list) else []
    s.talk("sortcheck", b, [a], {"lines": words(two["faults"], lambda r: f"{'right' if r.get('right') is True else 'not right'}. {r.get('why')}")})
    gone, person, matters = verdicts(rows, clean, two["faults"], a, b, time.time())
    for f in rows:  # one that the person wants fixed is not closed over their head
        if f["state"] == "next" and (x := gone.pop(f["id"], None)):
            matters[f["id"]] = {k: x[k] for k in ("weight", "why", "t")}
    data["gone"] |= gone
    data["person"] |= person
    data["sorted"] |= matters | {k: {"weight": v["weight"], "why": v["why"], "t": v["t"]} for k, v in person.items()}
    p["gone"], p["person"] = list(gone), list(person)
    for x in (a, b):
        data["did"][x] = data["did"].get(x, 0) + 1


def missing_counts(s, out, ref, diff_files, done):
    """What the program itself can see about the new counts: each finished experiment whose code changed needs a word about it."""
    said = {x["experiment"]: x for x in out if isinstance(x, dict) and isinstance(x.get("experiment"), str)}
    problems = []
    for e in done:
        if not set(e["code"]) & set(diff_files):
            continue
        x = said.get(e["experiment"])
        if not x or not str(x.get("plain") or "").strip():
            problems.append(f"Code of the finished experiment {e['experiment']} was changed, and nothing says if its saved replies were counted again.")
        elif x.get("counted") is True and not s.git("ls-tree", "-r", "--name-only", ref, f"recounts/{e['experiment']}").strip():
            problems.append(f"The new count of {e['experiment']} is not in recounts/{e['experiment']}/.")
    return problems


def tidy(s, folder, keep, had):
    """Take back what a clean-up may not touch, whatever the AI meant by it."""
    s.undo(folder, "stages.json", *keep, *(f for f in had if f.startswith("recounts/")))
    for f in sorted((folder / "jobs").glob("*")) if (folder / "jobs").is_dir() else []:
        if f"jobs/{f.name}" not in had:  # an experiment comes only from a round
            shutil.rmtree(f) if f.is_dir() and not f.is_symlink() else f.unlink()


def sound(out, audits, changed):
    """After a failed check: (faults whose repairs may stay, faults whose repairs go, files of the latter). None if
    they cannot be told apart: an auditor did not say where a problem comes from, or two repairs share a file."""
    did = {x["id"]: {f for f in x["files"] if isinstance(f, str)} for x in out["faults"]
           if isinstance(x.get("id"), str) and isinstance(x.get("files"), list) and x["files"]}
    if "trio" in audits or sum(map(len, did.values())) != len(set().union(*did.values())) or set().union(*did.values()) != set(changed):
        return None
    done, bad = {x.get("id") for x in out["faults"] if x.get("done") is True}, set()
    for v in audits.values():
        named = {i for i in v.get("from") or [] if isinstance(i, str)} if isinstance(v.get("from"), list) else set()
        if v.get("blocking") and not named or named - set(did):
            return None
        no = {x.get("id") for x in v["faults"] if x.get("fixed") is not True} & done
        if v["verdict"] != "pass" and not named | no:
            return None
        bad |= named | no
    bad |= set(did) - done  # changed something, and is not done
    good = [i for i in did if i not in bad]
    return (good, sorted(bad), sorted(f for i in bad for f in did.get(i, ()))) if good and bad else None


def repair(T, s, data, run, p, batch, ais):
    files, had = code_of(s), s.git("ls-tree", "-r", "--name-only", "HEAD").splitlines()
    keep, done = kept_files(s, files), finished(s, files)
    lead, ids = ais[0], [f["id"] for f in batch]
    shown = [{"id": f["id"], "fault": "\n".join(x for x in (f["text"], f["full"]) if x), "place": f["place"], "when": f["when"],
              "weight": (data["sorted"].get(f["id"]) or {}).get("weight", "detail")} for f in batch]
    extra = {"repair__json": shown, "keep__json": keep, "finished__json": done}
    f, o = s.meta / "clean-open.json", T.read_json(s.meta / "clean-open.json", None)
    f.unlink(missing_ok=True)
    if o and o["ids"] == ids and o["lead"] in ais and (ref := s.refit(o["ref"])):  # it was cut off before the check
        lead, out = o["lead"], o["out"]
        s.step("recheck")
        T.say(f"clean-up: {lead} leads the repair of {len(batch)} known faults, which goes on from the check")
    else:
        s.step("repair")
        T.say(f"clean-up: {lead} leads the repair of {len(batch)} known faults")
        ref = out = None
    audits = {}
    for last in (False, True):
        if not ref or audits:
            if audits:
                s.step("repair")
            more = {"audits__json": {f"auditor {i + 1}": v for i, v in enumerate(audits.values())}, "summary__json": out} if audits else {}
            out, folder = ask(T, s, lead, "repair", REPAIR, "faults", ref or "HEAD", AGAIN if audits else "", **extra, **more)
            for k in ("faults", "recounts"):
                out[k] = [x for x in out[k] if isinstance(x, dict)] if isinstance(out.get(k), list) else []
            tidy(s, folder, keep, had)
            ref = s.capture(folder, "clean-up: known faults")
            s.talk("repair", lead, [a for a in ais if a != lead], out | {"lines": words(out["faults"], lambda r: f"{'done' if r.get('done') is True else 'left open'}. {r.get('how')}")})
            T.write_json(f, {"ref": ref, "out": out, "lead": lead, "ids": ids})
        s.check_stop()
        changed = s.git("diff", "--name-only", "HEAD", ref).splitlines()
        if not changed:
            break

        def check(a, ref=ref, out=out, shown=shown):
            look = {"changes__diff": s.git("diff", "HEAD", ref), "summary__json": out, "repair__json": shown, "finished__json": done}
            r = s.call(a, s.copy(f"{a}-recheck", ref, **look), RECHECK, "verdict")
            r["faults"] = [x for x in r["faults"] if isinstance(x, dict)] if isinstance(r.get("faults"), list) else []
            s.talk("recheck", a, [lead], r | {"lines": words(r["faults"], lambda x: f"{'fixed' if x.get('fixed') is True else 'not fixed'}. {x.get('why')}")})
            return r
        s.step("recheck")
        audits = s.each([a for a in s.awake() if a in ais and a != lead], check)
        if not audits:  # nothing goes in without another company's AI, and the repair is kept for later
            raise Cut("No other AI could check the repairs.")
        if own := missing_counts(s, out["recounts"], ref, changed, done):
            audits["trio"] = {"verdict": "block", "blocking": own, "faults": [], "known": []}
        good = all(v["verdict"] == "pass" and not v.get("blocking") for v in audits.values())
        if good or last:
            break
        T.say(f"clean-up: the check found problems, {lead} repairs once more")
    kept, first = "", audits
    if changed and not good and (parts := sound(out, audits, changed)):
        stay, go, files = parts
        T.say(f"clean-up: only the repair of {', '.join(go)} is taken back, and the rest is checked again")
        folder = s.copy(f"{lead}-rest", ref)
        s.undo(folder, *files, quiet=True)
        rest, less = s.capture(folder, "clean-up: known faults"), out | {"faults": [x for x in out["faults"] if x.get("id") in stay]}
        s.check_stop()
        s.step("recheck")
        again = s.each([a for a in s.awake() if a in ais and a != lead], lambda a: check(a, rest, less, [x for x in shown if x["id"] in stay]))
        if not again:
            raise Cut("No other AI could check the repairs.")
        if not missing_counts(s, less["recounts"], rest, s.git("diff", "--name-only", "HEAD", rest).splitlines(), done) and all(
                v["verdict"] == "pass" and not v.get("blocking") for v in again.values()):
            ref, out, audits, good = rest, less, again, True
            kept = f"The repair of {', '.join(go)} was taken back, because the check found a problem twice: "
    f.unlink(missing_ok=True)
    data["did"][lead] = data["did"].get(lead, 0) + 1
    good = bool(changed) and good
    fixed = []
    if good:
        says = [{x["id"]: x.get("fixed") is True for x in v["faults"] if isinstance(x.get("id"), str)} for k, v in audits.items() if k != "trio"]
        fixed = [i for i in ids if any(x.get("id") == i and x.get("done") is True for x in out["faults"]) and all(v.get(i) for v in says)]
        s.git("merge", "-q", "--ff-only", ref)
        code = {e["experiment"] for e in done}
        p["recounts"] = [{"experiment": x["experiment"], "counted": x.get("counted") is True, "changes": x.get("changes") is True,
                          "plain": str(x.get("plain") or "")[:400]} for x in out["recounts"] if x.get("experiment") in code]
    if changed and (kept or not good):
        found = next((str(b) for v in first.values() for b in v.get("blocking") or []), "The others did not pass them.")
        p["back"] = (kept or "Repairs were taken back, because the check found a problem twice: ") + found[:300]
    for i in ids:
        if i in fixed:
            data["fixed"][i] = {"t": time.time(), "by": lead}
        else:
            data["tries"][i] = data["tries"].get(i, 0) + 1
    p["fixed"] = fixed
    texts = {x["text"] for x in s.known()} | {x["text"] for x in data["new"]}
    for by, v in audits.items():  # also from repairs that were taken back: these are about the rest of the study
        for x in v.get("known") or [] if isinstance(v.get("known"), list) else []:
            x = x if isinstance(x, dict) else {"text": x}
            if (text := str(x.get("text") or "").strip()[:1500]) and text not in texts:
                texts.add(text)
                id = f"c{run['id']}-K{len(run['added']) + 1}"
                data["new"].append({"id": id, "by": by, "round": s.state["round"], "pass": run["id"], "text": text, "t": time.time(),
                                    **{k: str(x.get(k) or "").strip()[:1500] for k in ("place", "when")}})
                run["added"].append(id)
                p["added"].append(id)
    return out


def write_log(T, s, p, names, out):
    lines = [f"## Clean-up of known faults ({T.now()})", "This was no research round. The question, the design and the finished results are as they were.", ""]
    lines += [f"- Fixed: {names[i]}" for i in p["fixed"]] + [f"- Closed, because it no longer matters: {names[i]}" for i in p["gone"]]
    lines += [f"- Left for the person to decide: {names[i]}" for i in p["person"]]
    lines += [f"- Counted again: {x['plain']}" if x["counted"] else f"- Not counted again, {x['experiment']}: {x['plain']}" for x in p["recounts"]]
    lines += [f"- {p['back']}"] if p["back"] else []
    if out and p["fixed"]:
        lines += ["", str(out.get("summary") or "")]
    s.log("\n".join(lines))
    s.commit("clean-up: log")


def one_pass(T, s, run):
    """One pass. It goes on from what is saved, and saves after each half."""
    data, p = read(s.meta), {"t": time.time(), "gone": [], "person": [], "fixed": [], "added": [], "recounts": [], "back": ""}
    data.setdefault("did", {})
    data["runs"] = [r for r in data["runs"] if r["id"] != run["id"]][-19:] + [run]
    run["passes"].append(p)
    names, out = {f["id"]: f["text"] or f["full"][:300] for f in s.known()}, None

    def save():
        T.write_json(s.meta / "clean.json", data)
    p["cut"] = True  # until it is done
    save()
    try:
        others = len([x for x in T.at_work().values() if x != s.name])
        ais = able(T, s, others)
        if len(ais) < 2:
            raise Cut("Fewer than two AIs have enough left.")
        new, fix = todo(s.known(), data, run)
        if new:
            sort(T, s, data, p, new, ais)
            save()
            s.check_stop()
        new, fix = todo(s.known(), data, run)
        ais = able(T, s, others)
        if fix and len(ais) < 2:
            raise Cut("Fewer than two AIs have enough left.")
        if fix:
            out = repair(T, s, data, run, p, fix[:BATCH], ais)
        p["cut"] = False
    except Cut as e:
        p["why"] = str(e)[:300]
        T.say(f"clean-up: cut off. {e}")
    except SystemExit:  # stopped by the person, so the night does not start it again
        run.update(why="stop", ended=time.time())
        raise
    finally:
        p["end"] = time.time()
        save()
    if p["gone"] or p["fixed"] or p["person"] or p["back"]:
        write_log(T, s, p, names, out)
    s.save()
    new, fix = todo(s.known(), data, run)
    run["why"] = ending(run, bool(new or fix))
    if run["why"]:
        run["ended"] = time.time()
    save()
    T.say(f"clean-up: finished. {report(run, s.known())['says']}")


def started(T, s, night=0):
    """The run that goes on in this night, or a new one."""
    data = read(s.meta)
    last = data["runs"][-1] if data["runs"] else None
    if night and last and last.get("night") == night:
        return last
    return {"id": (last["id"] if last else 0) + 1, "t": time.time(), "night": night, "start": len(open_(s.known())), "passes": [], "added": [], "why": ""}


def place(T, s, patient):
    """Take a free place that no round can use now. patient: only after it was free for a while, so that a round goes first."""
    since, told = None, None
    while True:
        s.check_stop()
        with T.starting():
            used, ais = T.at_work(), s.awake()
            free = [x for x in T.LANES if x not in used]
            why = ("A film plan goes first" if T.studio_goes_first() else T.held_by_studio(ais) or (
                "A round waits for its turn" if T.queue() else "Every place is taken" if len(used) >= T.work()["many"] or not free else
                T.crowded(len(used)).rstrip(".") or ("Fewer than two AIs have enough left" if len(able(T, s, len(used))) < 2 else "")))
            since = since or time.time() if not why else None
            if not why and time.time() - since >= (15 if patient else 0):
                line = T.Line(free[0], s.name, str(s.dir), T.turn_rank)
                if line.take():
                    s.line, s.lane = line, free[0]
                    return
                line.leave()
        if why and why != told:
            T.say(f"clean-up: waiting. {why}")
            told = why
        time.sleep(1)


def go(T, s, night=0):
    """By day up to three passes, one after another, and a round may go in between. At night one, and the
    night plan starts the next."""
    s.commit("edits by hand")
    s.settle()
    s.check_results()
    s.part, s.deaf, run = f"Clean-up, {T.now()}", True, started(T, s, night)
    while not run["why"]:
        if why := why_not(T, s, run):
            T.say(f"clean-up: nothing to do. {why}")
            break
        place(T, s, not night)
        try:
            before, began = T.readings(s.awake()), time.time()
            others = len(T.at_work()) > 1
            one_pass(T, s, run)
            s.note_drops(before, began, others or len(T.at_work()) > 1, clean=True)
        finally:
            s.line.leave()
        s.settle()
        if night:
            break


def cost(T, s, story, faults, ais):
    """What one click may take, from what was measured."""
    data = read(s.meta)
    new, fix = todo(faults, data)
    n = len(new) + len(fix)
    step = lambda k, other: story.took.get(k) if len(story.took.get(k) or []) > 1 else story.took.get(other)
    mid = lambda v: sorted(v)[len(v) // 2] / 60 if v else None
    one = [mid(step("sort", "critique")), mid(step("sortcheck", "critique"))] if new else []
    fixes = [mid(step("repair", "fix")), mid(step("recheck", "audit"))]
    passes = min(MOST, max(1, -(-n // BATCH)))
    time_ = ""
    if None not in one + fixes:
        low, top = sum(one) + sum(fixes), sum(one) + passes * 2 * sum(fixes)
        time_ = T.span(low, top)
    used = [x for x in T.usage() if x.get("clean")]
    if used:
        text = "The last ones took up to: " + ", ".join(f"{T.NAMES[a]} {max(x['drops'].get(a, 0) for x in used if 'drops' in x):.0f}%" for a in ais if any(
            a in x.get("drops", {}) for x in used)) + " of the 5 hours a pass."
    else:
        text = "How much it uses has not been measured yet, but it should be less than a whole round." + (" Whole rounds took: " + x if (x := T.takes(ais)) else "")
    return {"n": n, "new": len(new), "passes": passes, "time": time_, "takes": text}
