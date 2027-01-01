"""Goes through the known faults of a study until they are fixed, or until it is known why not.

A pass has two halves. First one AI sorts the faults that nobody has looked at again, and another AI
checks that: what no longer matters is closed with a reason. Then one AI repairs up to eight of the
rest and the others check only those repairs. What they do not pass never gets into the study.

This is no research round. It has no number, changes nothing in the question, the design or the
finished results, and touches no file of an experiment that runs or waits for the person. The rounds
go first: a pass only takes a place that no round can use. Everything it knows is in
.trio/clean.json, shared with the person answering questions. `T` is trio.py."""
from collections import OrderedDict
import io
import json
import re
import shutil
import threading
import time

MOST, BATCH, TRIES = 3, 8, 2  # passes in one go, faults repaired in a pass, tries for one fault
WEIGHTS = ("conclusion", "harm", "detail")
KINDS = {"unused": "The code is not used any more.", "fixed": "It is fixed already.", "cannot": "It cannot happen in the protected area."}
TOPICS = {"test": "starting a test", "question": "changing the study's question", "money": "money",
          "limits": "usage limits", "publish": "publishing", "harm": "harm outside the study",
          "study": "ending or resuming a study"}
PARTS = {"sort": (("plain", "In plain words"), ("lines", "Sorted")), "sortcheck": (("lines", "Checked"),),
         "repair": (("short", "In one line"), ("summary", "Changed"), ("lines", "Fault by fault")),
         "recheck": (("verdict", "Verdict"), ("lines", "Fault by fault"), ("blocking", "Must be fixed"), ("checked", "Checked"))}

SORT = """\
_trio/faults.json lists known faults of this study that did not stop its work. Nobody has looked at them
again since they were found, or an old open question needs re-sorting. Go through all of them and say for each one,
from the files as they are now:
- "matters": it can still happen, and can be repaired cleanly without changing the study's question or needing a
 method decision.
- "gone": it no longer matters, and that can be checked. Only for one of three reasons: "unused" (nothing
 that the study still runs or cites uses that code or text), "fixed" (it is right already) or "cannot" (the
 protected area makes it impossible: experiments there can write only to their copy of the study and to
 $TRIO_OUT, see nothing else of the home folder, have no internet unless they asked for it, and nobody
 else uses this computer's account). A result that was made with that code still stands on it, so code
 of a finished experiment that the study cites is in use.
- "decide": a question of method, statistics, wording, or design choice that the AIs decide themselves.
 Questions of method or statistics NEVER go to the person: limits or thresholds, how to count, which cases
 stay in, wording, which answers are valid. Propose your decision in "decision" (one plain sentence of at most
 25 everyday words, no fault marks or program words) and your reason in "why".
- "person": ONLY when the decision is about one of these seven topics ("topic"):
  "test" (starting a test), "question" (changing the study's question), "money" (money),
  "limits" (usage limits of AI plans or hardware), "publish" (publishing),
  "harm" (harm outside the study), or "study" (ending or resuming a study).
  Never use "person" for method or statistics. Include "topic", "ask" (one plain question), and
  "recommend" (your recommendation in plain words, at most 25 everyday words).
In doubt between "matters" and "gone", it is "matters". Open the place that the fault names, and run something small
where that settles it. Change nothing in this folder. End with only this JSON, with one entry for each fault:
{"plain": "one plain sentence: what you found in all",
 "faults": [{"id": "...", "is": "matters" or "gone" or "decide" or "person",
 "weight": "conclusion" or "harm" or "detail", "kind": "unused" or "fixed" or "cannot" or "",
 "topic": "test" or "question" or "money" or "limits" or "publish" or "harm" or "study" or "",
 "why": "the reason in one sentence of at most 25 everyday words, for a reader who does not program",
 "check": "how to check it: file, line, command",
 "decision": "for decide: your proposed decision in plain words",
 "ask": "for person: the decision, as one plain question",
 "recommend": "for person: your recommendation in plain words"}]}"""

SORTCHECK = """\
Another AI sorted the known faults of this study, in _trio/sorted.json. The faults are in
_trio/faults.json.
- For "gone": it will be closed and not repaired, so try to show that it can still happen. Open the place,
  follow what uses the code, and run it where that settles it.
- For "decide": check the proposed decision. If you agree, set "right": true. If you prefer a different
  decision, set "right": false, give your "decision" and "why" in plain words, and set "stricter" to
  "first" if the first AI's decision asks more of the evidence or "second" if yours asks more of the evidence.
  If it is simply a bug to repair without a method choice, set "right": false and leave "decision" empty.
- For "person": it may ask the person ONLY about starting a test ("test"), changing the study's question
  ("question"), money ("money"), usage limits ("limits"), publishing ("publish"), harm outside the study
  ("harm"), or ending or resuming a study ("study"). Method or statistics (limits/thresholds, how to count,
  which cases stay in, wording, which answers are valid) NEVER go to the person. If it does not belong to
  the person, set "right": false — and if it is a method choice for the AIs to decide, give "decision", "why",
  and "stricter" ("first" or "second"). If it truly is for the person, check that "recommend" is plain and sound.
Check the weights last. Change nothing in this folder.
End with only this JSON, with one entry for each fault:
{"faults": [{"id": "...", "right": true or false, "weight": "conclusion" or "harm" or "detail",
 "why": "what you checked or your reason, at most 25 words",
 "decision": "if you give your own decision: one plain sentence",
 "stricter": "first" or "second" or "",
 "recommend": "optional cleaner plain-words recommendation for person"}]}"""

REPAIR = """\
_trio/repair.json lists known faults of this study. Repair these faults here, in the files, the ones that
could change a conclusion first, and nothing else. No new features, no new experiments, no clean-up beside them.
Never change the question, the design, the test situations, or a finished result.
The files in _trio/keep.json belong to an experiment that runs or waits for the person's approval. They stay
as they are. If a fault can only be repaired there, leave it and say so.
Test each repair on a tiny case, also that what worked before still works. If one cannot be done safely,
take it back and leave that fault open: that is a good answer.
Each time that one fault is repaired and tested, add its id as a line to _trio/repaired.txt at once. The person
sees there how far you are.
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


def read(meta, *, strict=False):
    try:
        d = json.loads((meta / "clean.json").read_text())
        if strict and not isinstance(d, dict):
            raise ValueError("The record of known faults could not be read.")
    except FileNotFoundError:
        d = {}
    except (OSError, ValueError):
        if strict:
            raise
        d = {}
    d = d if isinstance(d, dict) else {}
    return {"sorted": {}, "gone": {}, "person": {}, "decided": {}, "fixed": {}, "tries": {}, "new": [], "runs": []} | d


def old_question(q):
    """An unanswered question saved before the strict person-only topics and recommendation rule."""
    return isinstance(q, dict) and bool(q.get("ask")) and not q.get("answer") and (
        q.get("topic") not in TOPICS or not q.get("recommend"))


def counts(runs):
    """Newest first. A count in a clean-up still under way is not final."""
    for run in reversed(runs):
        end = run.get("ended")
        if type(end) not in (int, float) or not 0 < end < 1e11:
            continue
        for step in reversed(run["passes"]):
            for count in reversed(step.get("recounts", [])):
                if isinstance(count, dict) and count.get("counted", True) is True:
                    yield end, count


def save(T, s, data):
    """The cleaner can be midway through a pass when the person saves a decision."""
    with T.workspace_lock(s.meta / "decisions.lock"):
        for key, x in read(s.meta, strict=True)["person"].items():
            if x.get("answer"):
                data["person"][key] = x
            elif x.get("later") and key in data["person"]:
                data["person"][key]["later"] = True
        T.write_json(s.meta / "clean.json", data)


def decide(T, s, key, text, *, later=False, seen=None):
    if not later and (not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000):
        raise ValueError("Write an answer of up to 2,000 characters.")
    with T.workspace_lock(s.meta / "decisions.lock"):
        data = read(s.meta, strict=True)
        q = data["person"].get(key)
        if (s.ended() or not q or not q.get("ask") or q.get("answer")
                or seen is not None and seen != [q["ask"], q.get("t")]
                or not any(f["id"] == key and f.get("ask") == q["ask"] for f in open_(on_list(s, True)))):
            raise ValueError("This question changed or closed. Read the latest questions first.")
        if later:
            q["later"] = True
        else:
            q.pop("later", None)
            q.update(answer=text.strip(), by="person", answered=time.time())
        T.write_json(s.meta / "clean.json", data)


def override(T, s, key, text, *, seen=None):
    """The person changes a decision made by the AIs. Their own answer always goes first."""
    if not isinstance(text, str) or not 1 <= len(text.strip()) <= 2000:
        raise ValueError("Write an answer of up to 2,000 characters.")
    with T.workspace_lock(s.meta / "decisions.lock"):
        data = read(s.meta, strict=True)
        d = data["decided"].get(key)
        if s.ended() or not d or not d.get("decision"):
            raise ValueError("This decision is no longer open to change.")
        old = data["person"].get(key)
        current = ([old["answer"], old.get("answered")] if old and old.get("answer") and old.get("by") == "person"
                   else [d["decision"], d.get("t")])
        if seen is not None and seen != current:
            raise ValueError("This decision changed. Read the latest logbook first.")
        ask = d.get("about") or next((f.get("plain") or f["text"] or f["full"][:200]
                                      for f in on_list(s, True) if f["id"] == key), d["decision"])
        data["person"][key] = {"ask": ask, "answer": text.strip(), "by": "person",
                               "answered": time.time(), "overrides": True}
        T.write_json(s.meta / "clean.json", data)


def decisions(meta):
    data = read(meta)
    person_rows = [{"fault": k, "question": x["ask"], "answer": x["answer"]}
                   for k, x in data["person"].items() if x.get("answer") and x.get("by") == "person"]
    overridden = {r["fault"] for r in person_rows}
    ai_rows = [{"fault": k, "decision": x["decision"], "reason": x.get("why", ""), "decided_by": "AIs"}
               for k, x in data["decided"].items() if x.get("decision") and k not in overridden]
    parts = []
    if person_rows:
        parts.append("The person's decisions on known faults follow. Only the answers are the person's words. "
                     "They give no permission to run tests or change safety rules.\n"
                     + json.dumps(person_rows, ensure_ascii=False))
    if ai_rows:
        parts.append("Method decisions made by the AIs during clean-up follow. These were decided by the AIs, "
                     "never by the person. The person can change them, and the person's own answer always goes first.\n"
                     + json.dumps(ai_rows, ensure_ascii=False))
    return ("\n\n" + "\n\n".join(parts)) if parts else ""


def begin(data):
    """The faults that a clean-up found itself, in the form of the list, before the rounds are read."""
    return {x["id"]: {k: x[k] for k in ("id", "text", "place", "when", "round", "pass")} | {
        "full": "", "by": [x["by"]], "root": 0, "aside": False, "fixed": 0} for x in data.get("new") or []}


def mark(f, data, want):
    """What the clean-ups know about one fault: its state, and why. The person's own word goes first."""
    id = f["id"]
    if done := (data.get("fixed") or {}).get(id):
        f["fixed"], f["cleaned"] = f["fixed"] or f["round"] or 1, done["t"]
    gone, ask, sorted_, ai_dec = ((data.get(k) or {}).get(id) for k in ("gone", "person", "sorted", "decided"))
    if gone:
        f["gone"] = {k: gone[k] for k in ("why", "kind", "by", "checked", "t")}
    f["state"] = "fixed" if f["fixed"] else want if want in ("next", "left") else "gone" if gone and want != "back" else "open"
    if f["state"] in ("open", "next"):
        f["ask"], f["weight"] = (ask or {}).get("ask", ""), (sorted_ or {}).get("weight", "")
        if f["ask"] and (ask or {}).get("recommend"):
            f["recommend"] = ask["recommend"]
    if ask and ask.get("answer"):
        f.update(ask="", decision=ask)
    elif ai_dec and ai_dec.get("decision"):
        f["ai_decision"] = ai_dec


def open_(faults):
    return [f for f in faults if f["state"] in ("open", "next")]


def on_list(s, small):
    """What a clean-up may work on: the known faults, and the small remarks too if the person asked for that."""
    return s.known() + (s.small() if small else [])


def next_ones(s, data, run=None, small=None):
    """todo() for the known faults, and for the small remarks once no known fault is left."""
    free = lambda new, fix: (new, [f for f in fix if not locked(s, f)])  # those wait, and lose no try
    new, fix = free(*todo(s.known(), data, run))
    small = (run or {}).get("small") if small is None else small
    return (new, fix) if new or fix or not small else free(*todo(s.small(), data, run))


KEPT = OrderedDict()
KEPT_LIMIT = 32
kept_lock = threading.Lock()


def protected(s):
    """Freeze the script names too. The list can change while Git is reading the files."""
    job = lambda j: (j["id"], j.get("script"))
    return tuple(sorted(map(job, s.waiting()))), tuple(sorted(job(j) for j, _ in s.running()))


def locked(s, f):
    """Whether a fault is in a file that a running or waiting experiment uses, so that nobody may repair it now."""
    path = str(s.dir)
    try:
        with kept_lock:
            jobs = protected(s)
            if not any(jobs):
                KEPT.pop(path, None)
                return False
            ref = s.head()
            old, files = KEPT.get(path, (None, None))
            changed = old != (ref, jobs)
            if changed:
                files = kept_files(s, code_of(s, ref), jobs)
                if s.head() != ref:
                    return True
            if protected(s) != jobs:
                return True  # the jobs changed while reading Git, even on a hit
            if changed:
                KEPT[path] = (ref, jobs), files
            KEPT.move_to_end(path)
            if len(KEPT) > KEPT_LIMIT:
                KEPT.popitem(last=False)
    except Exception:
        return True  # a failed check must never give permission to repair
    where = f["place"] or f["full"]
    return any(re.search(r"(?<![\w./-])" + re.escape(k) + r"(?!\w)", where) for k in files)


def todo(faults, data, run=None, chosen=()):
    """(nobody has sorted them yet, still to repair). What this run found itself waits for the next one."""
    new, fix, mine = [], [], set((run or {}).get("added", ()))
    for f in open_(faults):
        i = f["id"]
        if i in mine or i in data.get("pending", {}) or i in data.get("decided", {}):
            continue
        if i in data["person"]:
            if old_question(data["person"][i]) and data.get("sort_tries", {}).get(i, 0) < TRIES:
                new.append(f)
            continue
        if i in data["sorted"] or i in data["gone"]:  # one that was closed and that the person opened again
            if data["tries"].get(i, 0) < TRIES:
                fix.append(f)
        elif data.get("sort_tries", {}).get(i, 0) < TRIES:
            new.append(f)
    rank = lambda f: (f["state"] != "next", WEIGHTS.index((data["sorted"].get(f["id"]) or data["gone"].get(f["id"]) or {}).get("weight", "detail")))
    return new, sorted(fix, key=rank)


def resolve(rows, sorted_, checked, by, checker, now):
    """What two AIs together say about each fault.
    A fault is closed or put to the person only if both agree (and for person only on TOPICS, with a plain
    recommendation). Method and statistics questions are decided by the AIs: if they differ, the stricter
    decision (asking more of the evidence) counts."""
    a = {x["id"]: x for x in sorted_ if isinstance(x, dict) and isinstance(x.get("id"), str)}
    b = {x["id"]: x for x in checked if isinstance(x, dict) and isinstance(x.get("id"), str)}
    gone, person, decided, matters = {}, {}, {}, {}
    text = lambda x, k, n=400: " ".join(str(x.get(k) or "").split())[:n]
    for r in rows:
        i = r["id"]
        x, y = a.get(i), b.get(i)
        if not x or not y:
            continue  # it stays unsorted, for the next pass
        says = [w for w in (x.get("weight"), y.get("weight")) if w in WEIGHTS]
        weight, agree = min(says, key=WEIGHTS.index) if says else "conclusion", y.get("right") is True
        if x.get("is") == "gone" and agree and x.get("kind") in KINDS and text(x, "why") and text(x, "check"):
            gone[i] = {"why": text(x, "why"), "kind": x["kind"], "check": text(x, "check"), "by": by, "checked": checker, "t": now, "weight": weight}
        elif x.get("is") == "person" and agree and x.get("topic") in TOPICS and text(x, "ask") and (rec := text(y, "recommend") or text(x, "recommend")):
            person[i] = {"ask": text(x, "ask"), "recommend": rec, "topic": x["topic"], "why": text(x, "why"), "t": now, "weight": weight}
        elif x.get("is") == "decide" and text(x, "decision") and text(x, "why"):
            if agree:
                decided[i] = {"decision": text(x, "decision"), "why": text(x, "why"), "by": by, "checked": checker,
                              "agreed": True, "t": now, "weight": weight}
            elif text(y, "decision") and text(y, "why"):
                first_stricter = y.get("stricter") == "first"
                chosen_d, chosen_w, winner = (text(x, "decision"), text(x, "why"), by) if first_stricter else (text(y, "decision"), text(y, "why"), checker)
                other_d, other_w, other_ai = (text(y, "decision"), text(y, "why"), checker) if first_stricter else (text(x, "decision"), text(x, "why"), by)
                decided[i] = {"decision": chosen_d, "why": chosen_w, "by": winner, "checked": other_ai,
                              "agreed": False, "stricter": True, "other": other_d, "other_why": other_w,
                              "t": now, "weight": weight}
            else:
                matters[i] = {"weight": weight, "why": text(y, "why") or text(x, "why"), "t": now}
        elif x.get("is") == "person" and not agree and text(y, "decision") and text(y, "why"):
            first_d = text(x, "decision") or text(x, "recommend")
            if first_d and y.get("stricter") == "first":
                decided[i] = {"decision": first_d, "why": text(x, "why") or text(y, "why"), "by": by, "checked": checker,
                              "agreed": False, "stricter": True, "other": text(y, "decision"), "other_why": text(y, "why"),
                              "t": now, "weight": weight}
            else:
                decided[i] = {"decision": text(y, "decision"), "why": text(y, "why"), "by": checker, "checked": by,
                              "agreed": False, "stricter": bool(first_d),
                              **({"other": first_d, "other_why": text(x, "why")} if first_d else {}),
                              "t": now, "weight": weight}
        else:
            matters[i] = {"weight": weight, "why": text(x, "why"), "t": now}
    return gone, person, decided, matters


def verdicts(rows, sorted_, checked, by, checker, now):
    """What two AIs together say about each fault. One is closed, or put to the person, only if both agree."""
    gone, person, _, matters = resolve(rows, sorted_, checked, by, checker, now)
    return gone, person, matters


def ending(run, left):
    """Why no more passes follow, or "". left: whether there is still something that it may do."""
    most = float("inf") if run.get("kept") else MOST * 2 if run.get("small") else MOST  # kept: it goes on until nothing is left
    whole = [p for p in run["passes"] if not p.get("cut")]
    if not left:
        return "empty"
    if whole and len(whole[-1]["gone"]) + len(whole[-1]["fixed"]) + len(whole[-1].get("decided", [])) < max(1, len(whole[-1]["added"])):
        return "worse"
    return "most" if len(whole) >= most else "cut" if len(run["passes"]) - len(whole) >= 2 else ""


ENDS = {"locked": "The faults that are left are in files of an experiment that runs or waits. They come after it.", "empty": "It went through the whole list.", "most": "It reached the limit on clean-up rounds.",
        "prepared": "The study stays as it was until another AI checks the work.", "checked": "Only repairs that passed went into the study.",
        "worse": "It ended because its last clean-up round closed fewer faults than it added.",
        "cut": "It ended because an AI could not go on, twice.", "stop": "It was stopped.", "limits": "It ended because fewer than two AIs had enough left."}


def questions(faults):
    return [f["id"] for f in open_(faults) if f.get("ask")]


def prepared(faults, pending):
    """Only still-open repairs belong in the counts, even before an old repair is discarded."""
    return {f["id"]: pending[f["id"]] for f in open_(faults) if f["id"] in pending and not f.get("ask")}


def current_report(s, run, data):
    return report(run, on_list(s, True), data.get("tried"), pending=data.get("pending", {}), ended=s.ended())


def report(run, faults, tried=None, *, pending=None, ended=False):
    """One line about a run, and the reasons for below the fold."""
    got = lambda k: [i for p in run["passes"] for i in p.get(k, [])]
    by, start = {f["id"]: f for f in faults}, run["start"]
    fixed, gone, decided, added = got("fixed"), got("gone"), got("decided"), got("added")
    person = [] if ended else questions(faults)
    # A previous run's list can include repairs since checked, refused or dropped.
    waiting = prepared(faults, run.get("waiting", {}) if pending is None else pending)
    left = max(0, start - len(fixed) - len(gone) - len(decided))
    n = lambda k, one, many: f"{k} {one if k == 1 else many}"
    says = f"{n(start, 'fault', 'faults') if not run.get('small') else n(start, 'fault or remark', 'faults and remarks')}: {len(fixed)} fixed, {n(len(gone), 'no longer matters', 'no longer matter')}"
    if decided:
        says += f", {len(decided)} decided by the AIs"
    says += f", {left} left"
    if run.get("mode") == "alone":
        says = f"{n(start, 'fault', 'faults')} in this clean-up"
    if run.get("mode") in ("alone", "check"):
        redo = sum("retry" in x for x in waiting.values()) if pending is not None else sum(
            text == waits({"retry": True}) for text in waiting.values())
        says += f". Now in this study, {len(waiting) - redo} waiting for a check"
        if redo:
            says += f", {redo} to do again"
        if person:
            says += f", {len(person)} for you to decide"
    elif person and set(person) <= set(run.get("ids", [])):
        says += f" ({len(person)} for you to decide)"
    elif person:
        says += f". Now in this study, {len(person)} for you to decide"
    paid = [p["step"] for p in run["passes"] if p.get("step", {}).get("credit")]
    if paid:
        says += ". Claude used credit for " + n(len(paid), "check", "checks")
    word = lambda i: (f := by.get(i)) and (f.get("plain") or f["text"] or f["full"][:200]) or i
    counts = [x for p in run["passes"] for x in p["recounts"]]
    why = run.get("reason") or ENDS.get(run.get("why"), "")

    def why_left(i):
        if i in waiting:
            return waits(waiting[i]) if pending is not None else waiting[i]
        if by[i].get("decision"):
            return "Your answer is saved."
        if by[i].get("ai_decision"):
            return f"Decided by the AIs: {by[i]['ai_decision']['decision']}"
        if by[i].get("ask"):
            return "The study ended with this question open." if ended else f"Only you can decide this: {by[i]['ask']}"
        return (tried or {}).get(i) or "It was not its turn before the clean-up ended."

    return {"t": run["t"], "end": run.get("ended", 0), "night": bool(run.get("night")), "passes": len(run["passes"]), "says": says + ".",
            "why": why[:1].upper() + why[1:], "changes": [x["plain"] for x in counts if x["changes"]],
            "same": sum(x["counted"] and not x["changes"] for x in counts),
            "fixed": [word(i) for i in fixed], "added": [word(i) for i in added],
            "gone": [{"text": word(i), "why": by[i]["gone"]["why"] if i in by and by[i].get("gone") else ""} for i in gone],
            "decided": [{"text": word(i), "decision": by[i]["ai_decision"]["decision"], "why": by[i]["ai_decision"]["why"]}
                        for i in decided if i in by and by[i].get("ai_decision")],
            "person": [{"text": word(i), "ask": by[i]["ask"], "recommend": by[i].get("recommend", "")} for i in person],
            "left": [{"text": word(i), "why": why_left(i)} for i in run.get("ids") or []
                     if i in by and by[i]["state"] in ("open", "next")] if run.get("ended") else [],
            "back": [p["back"] for p in run["passes"] if p["back"]]}


def uses(start, files):
    """The files that a text names, and what those name in turn. files: path -> text."""
    seen, new = set(), [start]
    while new:
        at = new.pop()
        text = files.get(at, "") if at.endswith((".py", ".sh", ".js")) else ""  # a note that names a file does not use it
        for f in files:
            name = f.rsplit("/", 1)[-1]
            if f in seen or f == start or name.removesuffix(".py") not in text:
                continue  # both forms below require this literal substring
            stem = re.escape(name)
            mod = re.escape(name[:-3]) if f.endswith(".py") else ""
            if re.search(rf"(?<![\w.-]){stem}(?![\w-])", text) or mod and re.search(
                    rf"(?m)^\s*(?:from|import)\s+[\w., ]*\b{mod}\b", text):
                seen.add(f)
                new.append(f)
    return seen | {start}


CODE = (".py", ".sh", ".js", ".json", ".jsonl", ".csv", ".toml", ".yaml", ".yml", ".txt", ".md")


def code_of(s, ref="HEAD"):
    """The text files of the study at a commit, without results and notes that no script reads."""
    blobs, out = [], {}
    for line in s.git("ls-tree", "-r", "-l", ref).splitlines():
        info, path = line.split("\t", 1)
        oid, size = info.split()[-2:]
        if path.endswith(CODE) and size.isdigit() and int(size) < 400_000 and path.split("/")[0] not in (
                "results", "recounts", "BRIEF.md", "LOG.md", "LOG.archive.md", "CLAIMS.md", "PITCHES.md", "stages.json"):
            blobs.append((oid, int(size), path))
    if not blobs:
        return out
    # One process for the exact objects listed above. Check every boundary, even for binary files.
    ids = "".join(oid + "\n" for oid, _, _ in blobs).encode()
    stream = io.BytesIO(s.git("cat-file", "--batch", batch=ids))
    for oid, size, path in blobs:
        if stream.readline() != f"{oid} blob {size}\n".encode():
            raise ValueError("Could not read the study files.")
        raw = stream.read(size)
        if stream.read(1) != b"\n":
            raise ValueError("Could not read the whole study file.")
        try:
            with io.TextIOWrapper(io.BytesIO(raw)) as text:
                out[path] = text.read()
        except UnicodeDecodeError:
            pass  # no text
    return out


def finished(s, files):
    """Finished experiments with saved results, and the code that made them."""
    return [{"experiment": j["id"], "script": j["script"], "results": f"results/{j['id']}/", "code": sorted(uses(j["script"], files))}
            for j in s.state["jobs"] if s.completed(j) and j.get("files")]


def kept_files(s, files, jobs=None):
    """The files of every experiment that runs or waits for the person, at the commit that was audited."""
    waiting, running = protected(s) if jobs is None else jobs
    out = set()
    for _, script in waiting + running:
        out |= uses(script, files)
    return sorted(out)


def low(T, ais, rows):
    """Even before we have measured a round, an empty window cannot pay for a check."""
    empty = {a for a in ais if any(r["name"] == "5-hour" and r["left"] == 0 for r in rows.get(a, []))}
    return empty | {x["ai"] for x in T.too_low(ais, rows)}


def able(T, s, beside, kept=False):
    """The AIs that may clean now, the one that did the least of it first. Each keeps what the person keeps, and beside
    other studies also enough for their rounds. kept: for the paused study that is always cleaned up, see idle.py."""
    ais = T.idle.pair(T, s, 60)[0] if kept else s.awake()
    short = low(T, ais, T.readings(ais, 60))
    did = read(s.meta).get("did", {})
    good = [a for a in ais if a not in short and not (beside and T.tight([a], beside + 1))]
    return good if kept else sorted(good, key=lambda a: did.get(a, 0))


def why_not(T, s, run=None, digest=None, small=None):
    """Why no clean-up of this study can start now, or "". A paused study still allows a clean-up
    the person starts or has chosen to run automatically."""
    if s.ended():
        return T.END_NOTICE
    if (s.meta / "open.json").exists():
        return "Its round is not finished yet."
    if (rec := s.last_record()) and not T.kept(rec):
        if (c := s.choice_made()) and c["how"] != "pause":
            return "Its last round was set aside. The next round has to go ahead with your choice first."
        return "Its last round was set aside. Choose first how it goes on."
    if s.changed_results(digest) if digest else s.changed_results():
        return "A finished result was changed by hand. Look at that first."
    data = read(s.meta)
    new, fix = next_ones(s, data, run, small)
    return "" if new or fix or T.later.waiting(s, data) else "Nothing on its list can be cleaned up."


class Cut(Exception):
    """An AI could not go on. What was sorted is kept, and the rest is tried again another time."""


def ask(T, s, a, step, task, need, ref="HEAD", extra="", check_gpt=False, **files):
    folder = s.copy(f"{a}-{step}", ref, **files)
    try:
        return s.call(a, folder, task + extra, need, check_gpt=check_gpt), folder
    except T.Unavailable as e:
        raise Cut(f"{T.NAMES[a]} could not go on: {e}") from e


STEPS = ("sort", "sortcheck", "repair", "recheck")


def seconds(T, seed=False):
    """How long each step of earlier clean-ups took, in all studies, the newest last. seed: read it once from what
    the clean-ups wrote before these times were kept."""
    f = T.home() / "clean-times.json"
    if seed and not f.exists():
        out = {k: [] for k in STEPS}
        for x in T.studies():
            at, last, cut = None, 0, False
            try:
                lines = T.jsonl.records(T.Path(x["path"]) / ".trio/feed.jsonl")
            except OSError:
                continue
            for e in lines + [{"step": "end", "t": 0}]:
                if e.get("step"):
                    if at and not cut and 5 < last - at[1] < 7200:
                        out[at[0]].append(round(last - at[1]))
                    at, cut = ((e["step"], e["t"]), False) if e["step"] in STEPS and str(e.get("part", "")).startswith("Clean-up") else (None, False)
                elif at and e.get("who") in T.AIS:
                    last = max(e.get("t") or 0, at[1])
                elif at and re.search("cut off|unavailable|stopped", str(e.get("text", ""))):
                    cut = True
        T.write_json(f, {k: v[-20:] for k, v in out.items()})
    d = T.read_json(f, {})
    return {k: [x for x in d.get(k) or [] if isinstance(x, (int, float))] for k in STEPS}


def rest(T, step, since, tofix, new):
    """(soonest, latest) end of a clean-up from what the steps took before, or None if one was never measured."""
    took = seconds(T)
    need = [k for k in STEPS if tofix or new or k == step][STEPS.index(step) if step in STEPS else 0 if new else 2:]
    if any(not took[k] for k in need):
        return None
    mid, long = ({k: sorted(v)[int((len(v) - 1) * p)] for k, v in took.items() if v} for p in (0.5, 0.85))
    now, gone = time.time(), max(0, time.time() - since) if step in STEPS else 0
    batches = max(1, -(-tofix // BATCH))
    later = [k for k in need if k != step]
    low = max(0, mid.get(step, 0) - gone) + sum(mid[k] for k in later) + (batches - 1) * (mid["repair"] + mid["recheck"])
    top = max(0, long.get(step, 0) - gone) + sum(long[k] for k in later) + (2 * batches - 1) * (long["repair"] + long["recheck"])
    return [now + low, now + max(top, low + 60)]


def note(T, s, step="", **more):
    """What a clean-up does at this moment, for the pages. Nothing once it has ended. A step that led to the next one
    also leaves its time, so that the next clean-up can say when it may end."""
    f = s.meta / "clean-now.json"
    old = T.read_json(f, None) if step else None
    if old and old["step"] in STEPS and step != "wait":
        took = seconds(T)
        took[old["step"]] = (took[old["step"]] + [round(time.time() - old["t"])])[-20:]
        T.write_json(T.home() / "clean-times.json", took)
    if not step:
        return f.unlink(missing_ok=True)
    run = getattr(s, "cleaning", None) or {"start": 0, "passes": []}
    more = {"run": {k: run.get(k) for k in ("id", "ids", "small", "t", "mode")}} | more
    done = len({i for p in run["passes"] for k in ("fixed", "gone", "decided") for i in p.get(k, [])})
    T.write_json(f, {"step": step, "t": time.time(), "done": min(done, run["start"]), "of": run["start"]} | more)


def words(rows, text):
    return [f"{r.get('id')}: {text(r)}" for r in rows if isinstance(r, dict)]


def sort_rows(rows, person=None):
    person = person or {}
    return [{"id": f["id"], "fault": f["text"] or f["full"], "place": f["place"], "when": f["when"], "round": f["round"],
             **({"old_question": person[f["id"]]["ask"]} if old_question(person.get(f["id"])) else {}),
             **({"note": "from a round that was set aside, so see first if it holds in the study as it is"} if f["aside"] else {})} for f in rows]


def sort(T, s, data, p, rows, ais):
    a, b = ais[0], ais[1]
    s.step("sort")
    T.say(f"clean-up: {a} leads the sorting of {len(rows)} known faults")
    note(T, s, "sort", ids=[f["id"] for f in rows], lead=a)
    shown = sort_rows(rows, data["person"])
    one, _ = ask(T, s, a, "sort", SORT, "faults", faults__json=shown)
    one["faults"] = one["faults"] if isinstance(one["faults"], list) else []
    s.talk("sort", a, [b], one | {"lines": words(one["faults"], lambda r: f"{r.get('is')}, {r.get('weight')}. {r.get('why')}")})
    s.check_stop()
    s.step("sortcheck")
    note(T, s, "sortcheck", ids=[f["id"] for f in rows], lead=a, check=[b])
    clean = [{k: x.get(k) for k in ("id", "is", "weight", "kind", "topic", "why", "check", "decision", "ask", "recommend")} for x in one["faults"] if isinstance(x, dict)]
    two, _ = ask(T, s, b, "sortcheck", SORTCHECK, "faults", faults__json=shown, sorted__json=clean)
    two["faults"] = two["faults"] if isinstance(two["faults"], list) else []
    s.talk("sortcheck", b, [a], {"lines": words(two["faults"], lambda r: f"{'right' if r.get('right') is True else 'not right'}. {r.get('why')}")})
    gone, person, decided, matters = resolve(rows, clean, two["faults"], a, b, time.time())
    about = {f["id"]: (f.get("plain") or f["text"] or f["full"][:200]) for f in rows}
    for f in rows:  # one that the person wants fixed is not closed over their head
        if f["state"] == "next" and (x := gone.pop(f["id"], None)):
            matters[f["id"]] = {k: x[k] for k in ("weight", "why", "t")}
    for i, x in decided.items():
        x["about"] = about.get(i, "")
    for i in gone.keys() | decided.keys() | matters.keys():
        if not (data["person"].get(i) or {}).get("answer"):
            data["person"].pop(i, None)
    for i, q in person.items():
        if (data["person"].get(i) or {}).get("later"):
            q["later"] = True
    data["gone"] |= gone
    data["person"] |= person
    data["decided"] |= decided
    data["sorted"] |= matters | {k: {"weight": v["weight"], "why": v["why"], "t": v["t"]} for k, v in (person | decided).items()}
    p["gone"], p["person"], p["decided"] = list(gone), list(person), list(decided)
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


def tidy(s, folder, keep, had, ref="HEAD"):
    """Take back what a clean-up may not touch, whatever the AI meant by it."""
    s.undo(folder, "stages.json", *keep, *(f for f in had if f.startswith("recounts/")), ref=ref)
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


def repair_rows(batch, data):
    return [{"id": f["id"], "fault": "\n".join(x for x in (f["text"], f["full"]) if x), "place": f["place"], "when": f["when"],
             "weight": (data["sorted"].get(f["id"]) or {}).get("weight", "detail")} for f in batch]


def recheck(T, s, a, lead, ref, out, shown, done, check_gpt=False):
    look = {"changes__diff": s.git("diff", "HEAD", ref), "summary__json": out, "repair__json": shown, "finished__json": done}
    r = s.call(a, s.copy(f"{a}-recheck", ref, **look), RECHECK, "verdict", check_gpt=check_gpt)
    r["faults"] = [x for x in r["faults"] if isinstance(x, dict)] if isinstance(r.get("faults"), list) else []
    s.talk("recheck", a, [lead], r | {"lines": words(r["faults"], lambda x: f"{'fixed' if x.get('fixed') is True else 'not fixed'}. {x.get('why')}")})
    return r


def repair(T, s, data, run, p, batch, ais):
    files, had = code_of(s), s.git("ls-tree", "-r", "--name-only", "HEAD").splitlines()
    keep, done = kept_files(s, files), finished(s, files)
    lead, ids = ais[0], [f["id"] for f in batch]
    shown = repair_rows(batch, data)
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
            note(T, s, "repair", ids=ids, lead=lead, again=bool(audits))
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
            return recheck(T, s, a, lead, ref, out, shown, done)
        s.step("recheck")
        note(T, s, "recheck", ids=ids, lead=lead, check=[a for a in s.awake() if a in ais and a != lead])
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
        note(T, s, "recheck", ids=stay, lead=lead, check=[a for a in s.awake() if a in ais and a != lead])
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
        p["recounts"] = recounts(out, done)
    if changed and (kept or not good):
        found = next((str(b) for v in first.values() for b in v.get("blocking") or []), "The others did not pass them.")
        p["back"] = (kept or "Repairs were taken back, because the check found a problem twice: ") + found[:300]
    for i in ids:
        data.get("left_by_gpt", {}).pop(i, None)
        if i in fixed:
            how = next((x.get("how") for x in out["faults"] if x.get("id") == i), "")
            data["fixed"][i] = {"t": time.time(), "by": lead, "how": " ".join(str(how or "").split())[:300]}
        else:
            mine = next((x for x in out["faults"] if x.get("id") == i), {})
            if mine.get("done") is True or not any(k in str(mine.get("how") or "") for k in keep):  # what an experiment locks was not tried
                data["tries"][i] = data["tries"].get(i, 0) + 1
            no = next((x.get("why") for v in audits.values() for x in v["faults"] if x.get("id") == i and x.get("fixed") is not True and x.get("why")), "")
            why = str(mine.get("how") or "") if mine.get("done") is not True else str(no or "") or "The check found a problem in the repairs that came with it, so they were taken back together."
            data.setdefault("tried", {})[i] = " ".join(why.split())[:300]
    p["fixed"] = fixed
    add_known(s, data, run, p, audits)
    return out


def recounts(out, done):
    code = {e["experiment"] for e in done}
    return [{"experiment": x["experiment"], "counted": x.get("counted") is True, "changes": x.get("changes") is True,
             "plain": str(x.get("plain") or "")[:400]} for x in out["recounts"] if x.get("experiment") in code]


def add_known(s, data, run, p, audits):
    texts = {x["text"] for x in on_list(s, True)} | {x["text"] for x in data["new"]}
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


def log_text(T, p, names, out, decided=None):
    decided = decided or {}
    lines = [f"## Clean-up of known faults ({T.now()})", "This was no research round. The question, the design and the finished results are as they were.", ""]
    lines += [f"- Fixed: {names[i]}" for i in p["fixed"]] + [f"- Closed, because it no longer matters: {names[i]}" for i in p["gone"]]
    for i in p.get("decided", []):
        d = decided.get(i) or {}
        if d.get("decision"):
            lines.append(f"- Decided by the AIs (not the person): {names[i]}. Decision: {d['decision']} Reason: {d.get('why', '')}".strip())
        else:
            lines.append(f"- Decided by the AIs (not the person): {names[i]}")
    lines += [f"- Left for the person to decide: {names[i]}" for i in p["person"]]
    lines += [f"- Counted again: {x['plain']}" if x["counted"] else f"- Not counted again, {x['experiment']}: {x['plain']}" for x in p["recounts"]]
    lines += [f"- {p['back']}"] if p["back"] else []
    if out and p["fixed"]:
        lines += ["", str(out.get("summary") or "")]
    return "\n".join(lines)


def write_log(T, s, p, names, out, decided=None):
    s.log(log_text(T, p, names, out, decided))
    s.commit("clean-up: log")


def one_pass(T, s, run):
    """One pass. It goes on from what is saved, and saves after each half."""
    data, p = read(s.meta), {"t": time.time(), "gone": [], "person": [], "decided": [], "fixed": [], "added": [], "recounts": [], "back": ""}
    data.setdefault("did", {})
    data["runs"] = [r for r in data["runs"] if r["id"] != run["id"]][-19:] + [run]
    run["passes"].append(p)
    names, out = {f["id"]: f["text"] or f["full"][:300] for f in on_list(s, True)}, None

    def store():
        save(T, s, data)
    p["cut"] = True  # until it is done
    store()
    try:
        others = len([x for x in T.at_work().values() if x != s.name])
        ais = able(T, s, others, run.get("kept"))
        if len(ais) < 2:
            raise Cut("Fewer than two AIs have enough left.")
        new, fix = next_ones(s, data, run)
        if new:
            sort(T, s, data, p, new, ais)
            store()
            s.check_stop()
        new, fix = next_ones(s, data, run)
        if new and run.get("kept") and (T.queue() or T.crowded(others)):
            fix = []  # a round waits: what was sorted is saved, and the repair has time
        ais = able(T, s, others, run.get("kept"))
        if fix and len(ais) < 2:
            raise Cut("Fewer than two AIs have enough left.")
        if fix:
            out = repair(T, s, data, run, p, fix[:BATCH], ais)
            note(T, s, "finish")
        p["cut"] = False
    except Cut as e:
        p["why"] = str(e)[:300]
        T.say(f"clean-up: cut off. {e}")
    except SystemExit:  # stopped by the person, so the night does not start it again
        run.update(why="stop", ended=time.time())
        raise
    finally:
        p["end"] = time.time()
        store()
    if p["gone"] or p["fixed"] or p["person"] or p.get("decided") or p["back"]:
        write_log(T, s, p, names, out, data["decided"])
    if p.get("decided"):
        s.logbook()
    s.save()
    new, fix = next_ones(s, data, run)
    run["why"] = ending(run, bool(new or fix))
    if run["why"] == "empty" and any(locked(s, f) for f in todo(on_list(s, run.get("small")), data, run)[1]):
        run["why"] = "locked"
    if run["why"]:
        run["ended"] = time.time()
    store()
    T.say(f"clean-up: finished. {report(run, on_list(s, True))['says']}")


def started(T, s, night=0, small=False, kept=0):
    """The run that goes on in this night, or a new one. kept: since when one paused study is always cleaned up."""
    data = read(s.meta)
    last = data["runs"][-1] if data["runs"] else None
    if night and last and last.get("night") == night:
        return last
    if kept and last and last.get("kept") == kept and not last["why"]:
        return last
    return {"id": (last["id"] if last else 0) + 1, "t": time.time(), "night": night, "start": len(ids := [f["id"] for f in open_(on_list(s, small))]), "ids": ids, "small": bool(small), "passes": [], "added": [], "why": ""} | ({"kept": kept} if kept else {})


def place(T, s, patient, kept=False, ready=None):
    """Take a free place that no round can use now. patient: only after it was free for a while, so that a round goes first."""
    since, told = None, None
    while True:
        s.check_stop()
        with T.starting():
            used = T.at_work()
            ais = ready(len(used)) if ready else s.awake()
            free = [x for x in T.LANES if x not in used]
            why = ("A film plan goes first" if T.studio_goes_first() else T.held_by_studio(ais) or (
                "A round waits for its turn" if T.queue() else "Every place is taken" if len(used) >= T.work()["many"] or not free else
                T.crowded(len(used)).rstrip(".")))
            short_team = not why and not ready and len(able(T, s, len(used), kept)) < 2
            if short_team:
                why = "Fewer than two AIs have enough left"
            since = since or time.time() if not why else None
            if not why and time.time() - since >= (15 if patient else 0):
                line = T.Line(free[0], s.name, str(s.dir), T.turn_rank)
                if line.take():
                    s.line, s.lane = line, free[0]
                    return
                line.leave()
        if why and why != told:
            T.say(f"clean-up: waiting. {why}")
            # Only a clean-up the person started should ask them to switch another AI on.
            note(T, s, "wait", why=why, needs_two=short_team and patient and not kept)
            told = why
        time.sleep(1)


def go(T, s, night=0, small=False, kept=0, check=False):
    """By day up to three passes, one after another, and a round may go in between. At night one, and the
    night plan starts the next. The same for the paused study that is always cleaned up."""
    if s.ended() or (night or kept) and T.reopened(s.dir):
        return
    alone = T.later.enabled(s)
    if kept and not alone and not T.idle.wanted(T.work())[0]:
        return  # the person switched it off after the scheduler chose this study
    if check or alone or T.later.waiting(s, read(s.meta)) or (s.meta / "clean-merge.json").exists():
        return T.later.go(T, s, night, small, kept, check)
    s.settle()
    s.commit("edits by hand")
    s.settle()
    s.check_results()
    s.part, s.deaf, run = f"Clean-up, {T.now()}", True, started(T, s, night, small, kept)
    s.cleaning = run
    try:
        while not run["why"]:
            if why := why_not(T, s, run):
                T.say(f"clean-up: nothing to do. {why}")
                break
            seconds(T, seed=True)
            place(T, s, not night, bool(kept))
            try:
                before, began = T.readings(s.awake()), time.time()
                others = len(T.at_work()) > 1
                one_pass(T, s, run)
                s.note_drops(before, began, others or len(T.at_work()) > 1, clean=True)
            finally:
                s.line.leave()
            s.settle()
            if night or kept:
                break
    finally:
        note(T, s)


def cost(T, s, story, faults, ais, small=False):
    """What one click may take, from what was measured. small: with the small remarks."""
    data = read(s.meta)
    new, fix = todo(faults, data)
    if small:
        remarks, repairs = todo(s.small(), data)
        new += remarks
        fix += [f for f in repairs if not locked(s, f)]
    n = len(new) + len(fix)
    step = lambda k, other: story.took.get(k) if len(story.took.get(k) or []) > 1 else story.took.get(other)
    mid = lambda v: sorted(v)[len(v) // 2] / 60 if v else None
    one = [mid(step("sort", "critique")), mid(step("sortcheck", "critique"))] if new else []
    fixes = [mid(step("repair", "fix")), mid(step("recheck", "audit"))]
    passes = min(MOST * 2 if small else MOST, max(1, -(-n // BATCH)))
    time_ = ""
    if None not in one + fixes:
        low, top = sum(one) + sum(fixes), sum(one) + passes * 2 * sum(fixes)
        time_ = T.span(low, top)
    used = [x for x in T.usage() if x.get("clean")]
    if used:
        text = "The last ones took up to: " + ", ".join(f"{T.NAMES[a]} {max(x['drops'].get(a, 0) for x in used if 'drops' in x):.0f}%" for a in ais if any(
            a in x.get("drops", {}) for x in used)) + " of the 5 hours per clean-up round."
    else:
        text = "How much it uses has not been measured yet, but it should be less than a whole round." + (" Whole rounds took: " + x if (x := T.takes(ais)) else "")
    return {"n": n, "new": len(new), "passes": passes, "time": time_, "takes": text}


def waits(x):
    if "retry" in x:
        return "The check found a problem. GPT gets one more try"
    if "decide" in x:
        return "GPT proposed a decision, waits for the check"
    return "GPT says it is gone, waits for the check" if "gone" in x else "Repaired by GPT, waits for the check"


def repair_state(x):
    return ("redo" if "retry" in x else "pending"), waits(x)


def progress(T, s, data, now, faults):
    """Each fault of the clean-up that runs, with one state, from what Trio really knows. What is worked on comes first, then what is next."""
    of, by = now.get("run") or {}, {f["id"]: f for f in faults}
    ids, step, at = [i for i in of.get("ids") or [] if i in by], now["step"], set(now.get("ids") or [])
    name = lambda a: T.NAMES.get(a, a)
    who, told = " and ".join(name(a) for a in now.get("check") or []) or "the others", set()
    if step == "repair" and not now.get("again"):  # what the repairing AI has reported itself. Nobody has checked it
        try:
            told = {x.strip() for x in (s.meta / "copies" / f"{now['lead']}-repair" / "_trio/repaired.txt").read_text(errors="replace")[:20000].splitlines()}
        except OSError:
            pass
    rows = []
    for i in ids:
        f, tries, tried = by[i], (data.get("tries") or {}).get(i, 0), (data.get("tried") or {}).get(i, "")
        if f["state"] == "fixed":
            state, says = "fixed", ((data.get("fixed") or {}).get(i) or {}).get("how") or ""
        elif f["state"] == "gone":
            state, says = "gone", f["gone"]["why"]
        elif f.get("ask"):
            state, says = "person", f["ask"]
        elif f["state"] == "left":
            state, says = "left", "You left it as it is."
        elif i in at and step == "repair":
            state, says = ("repaired", "") if i in told else ("fixing", "The check refused the first repair, so it is repaired once more." if now.get("again") else "")
        elif i in at and step in STEPS:
            state = "checking"
            says = {"sort": f"{name(now['lead'])} looks if it still matters.", "sortcheck": f"{who} checks if it still matters."}.get(step) or f"{who} checks the repair."
        elif i in data.get("pending", {}):
            state, says = repair_state(data["pending"][i])
        elif f.get("decision"):
            state, says = "decided", "Your answer is saved."
        elif f.get("ai_decision"):
            state, says = "decided", f"Decided by the AIs: {f['ai_decision']['decision']}"
        elif tries >= TRIES:
            state, says = "left", tried or "Two repairs did not pass the check."
        elif (data.get("sort_tries") or {}).get(i, 0) >= TRIES:
            state, says = "left", "Sorting omitted this fault twice."
        else:
            state, says = "waiting", f"The first try did not succeed: {tried}" if tries and tried else ""
        rows.append({"id": i, "state": state, "says": says})
    new, fix = todo(faults, data, {"added": of.get("added") or []})
    line = {f["id"]: n for n, f in enumerate([*fix, *new])}
    order = {"fixing": 0, "repaired": 0, "checking": 0, "waiting": 1, "redo": 1, "pending": 2 if of.get("mode") == "alone" else 1, "fixed": 2, "gone": 3, "left": 4, "person": 4, "decided": 4}
    rows.sort(key=lambda r: (order[r["state"]], line.get(r["id"], 999) if r["state"] == "waiting" else 0))
    done = sum(r["state"] in ("fixed", "gone") for r in rows)
    pending = sum(r["state"] in ("pending", "repaired") for r in rows)
    redo = sum(r["state"] == "redo" for r in rows)
    person = len(questions(faults))
    apart = " · ".join(filter(None, (f"{pending} waiting for a check" if pending else "",
                                     f"{redo} to do again" if redo else "",
                                     f"{person} for you to decide" if person else "")))
    passes = next((r["passes"] for r in data["runs"] if r["id"] == of.get("id")), [])
    many = len(at)
    says = {"sort": f"{name(now.get('lead'))} looks which faults still matter", "sortcheck": f"{who} checks which faults still matter",
            "repair": f"{name(now.get('lead'))} repairs {'this fault' if many == 1 else f'these {many} together'}" + (", for the second time" if now.get("again") else ""),
            "recheck": f"{who} {'check' if len(now.get('check') or []) > 1 else 'checks'} the {'repair' if many == 1 else f'{many} repairs'}",
            "wait": f"It waits. {now.get('why', '')}", "finish": "Trio puts the result into the study"}[step]
    if now.get("credit"):
        says += " on credit"
    left = [r for r in rows if order[r["state"]] < 2]
    fresh = sum(r["id"] not in data["sorted"] for r in left)
    return {"rows": rows, "done": done, "of": len(rows), "pending": pending, "redo": redo, "person": person, "apart": apart,
            "pass": max(1, len(passes)), "most": MOST * 2 if of.get("small") else MOST, "says": says, "since": now["t"],
            "mode": of.get("mode"), "small": bool(of.get("small")), "end": rest(T, step, now["t"], len(left), fresh) if left and step != "wait" and not of.get("mode") else None, "waits": step == "wait"}


def board(T, s, alive):
    """Where every fault and remark of a study stands, for both pages: open, being fixed, fixed or closed, and in
    one sentence what happens to it. `alive`: whether a program works in this study now."""
    faults, small, ended = s.known(), s.small(), s.ended()
    data, last, c, o = read(s.meta), s.last_record(), s.choice_made(), T.read_json(s.meta / "open.json", None) or {}
    rec, now = o.get("rec") or {}, (T.read_json(s.meta / "clean-now.json", None) or {}) if alive else {}
    n, wished = o.get("n"), {k["id"] for k in rec.get("known") or [] if k.get("wish")}
    root = lambda r: s.roots.get(r, r)
    if rec:
        line = root(rec["fix_of"]) if rec.get("fix_of") else n
    else:
        line = root(last["round"]) if last and not T.kept(last) and not (c and c["how"] not in ("fix", "pause")) else None
    name = lambda a: T.NAMES.get(a, a)
    who = lambda xs: " and ".join(name(a) for a in xs) or "the others"
    does = {"sort": f"{name(now.get('lead'))} is sorting it", "sortcheck": f"{who(now.get('check') or [])} checks the sorting",
            "repair": f"{name(now.get('lead'))} is repairing it" + (" again, because the check refused the first repair" if now.get("again") else ""),
            "recheck": f"The repair is being checked by {who(now.get('check') or [])}"}.get(now.get("step"), "")
    step = {"audit": "the check is running", "finish": "it is being finished"}.get(o.get("at"), f"{name(o.get('lead'))} is working on it")
    rows, extra, fresh = {}, [], {f"r{line}-{p['id']}": p for p in rec.get("problems") or []}
    have = {f["id"] for f in faults}
    for k, p in fresh.items():
        if k not in have and not p["fixed"]:
            extra.append({"id": k, "text": "", "full": p["text"], "place": "", "when": "", "by": [p["by"]], "round": n, "root": line, "aside": False,
                          "fixed": 0, "state": "open", "note": ""})
    for f in faults + small + extra:
        i, st, t, how = f["id"], f["state"], 0, ""
        must = "-P" in i and (st == "fixed" or f["root"] == line)
        kind = "small" if f.get("small") else "must" if must else "known"
        if st == "fixed":
            done = (data.get("fixed") or {}).get(i)
            group = "fixed"
            t = done["t"] if done else s.ended_at.get(f["fixed"], 0)
            how = done.get("how") or "" if done else s.fixed_how.get((f["fixed"], i), "")
            says = "Fixed in a clean-up" if done else f"Fixed in round {f['fixed']}"
        elif st == "gone":
            group, t, says = "closed", f["gone"]["t"], f"{f['gone']['why']} {name(f['gone']['by'])} said so, {name(f['gone']['checked'])} checked it."
        elif st == "left":
            group, says = "closed", "You left it as it is."
        elif f.get("ask"):
            group, says = ("open", "The study ended with this question open.") if ended else ("person", "Only you can decide this.")
        elif f.get("ai_decision") and not f.get("decision"):
            group, says = "open", "Decided by the AIs. You can change it in the logbook."
        elif must and rec:
            group = "doing"
            says = f"Being fixed in round {n}: " + ("the last check calls it fixed. It counts once the round passes" if (fresh.get(i) or {}).get("fixed") else step) + ("" if alive else ". The round is stopped, and goes on when this study works again")
        elif must:
            group, says = ("doing", f"Chosen for one more fix of round {last['round']}, which " + ("starts when you go on with this study" if s.paused() else "waits for its turn")) if c and c["how"] == "fix" else (
                "open", f"It stopped round {last['round']}. You choose how to go on.")
        elif does and i in (now.get("ids") or []):
            group, says = "doing", does
        elif i in wished:
            group, says = "doing", f"Chosen for round {n}, which " + ("runs now" if alive else "is stopped at the moment")
        elif i in data.get("pending", {}):
            group, says = repair_state(data["pending"][i])
        elif why := data.get("left_by_gpt", {}).get(i):
            group, says = "open", why
        elif st == "next":
            group, says = "doing", "Chosen for the next round"
        else:
            tries = (data.get("tries") or {}).get(i, 0)
            group, says = "open", "" if not tries else "A repair did not succeed. The next clean-up tries it once more." if tries < TRIES else (
                "Repairs did not succeed twice, so clean-ups leave it alone now.")
        row = rows[i] = {"group": group, "kind": kind, "says": says, "t": t, "how": how}
        if group in ("open", "person") and kind != "must" and not ended:
            omitted = data.get("sort_tries", {}).get(i, 0)
            if omitted >= TRIES:
                row["says"] = "Clean-up could not sort this twice."
            if (not alive and max(omitted, data["tries"].get(i, 0)) >= TRIES
                    and not (s.meta / "clean-merge.json").exists() and not T.locked(T.home() / "repairs.lock")):
                row["retry"] = True
    counts = {k: {g: 0 for g in ("open", "doing", "fixed", "closed")} for k in ("must", "known", "small")}
    for x in rows.values():
        row = counts[x["kind"]]
        row[x["group"]] = row.get(x["group"], 0) + 1
    says = ""
    if now.get("step") == "wait":
        says = f"The clean-up waits. {now['why']}."
    elif does:
        says = {"sort": f"{name(now.get('lead'))} is sorting the list.", "sortcheck": "The sorting is being checked."}.get(now["step"]) or (
            f"{name(now.get('lead'))} is repairing {len(now['ids'])} of them." if now["step"] == "repair" else f"The repairs of {len(now['ids'])} are being checked.")
        if now.get("credit"):
            says += " Claude is using credit."
    run = progress(T, s, data, now, on_list(s, True)) if now and (now.get("run") or {}).get("ids") else None
    if run and run["apart"] and says:
        says += " " + run["apart"] + "."
    return {"rows": rows, "extra": extra, "counts": counts, "run": run,
            "now": {"says": says, "done": run["done"] if run else now.get("done", 0), "of": run["of"] if run else now.get("of", 0), "end": run and run["end"]} if says else None,
            "fixed": [[x["t"], x["kind"] == "small"] for x in rows.values() if x["group"] == "fixed" and x["t"]]}
