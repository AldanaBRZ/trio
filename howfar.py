"""Six steps shared by all studies. These never control work or give approval."""
import datetime as dt
import fcntl
import functools
import hashlib
import json
from pathlib import Path

import sidework
import view


STEPS = (
    ("Question", "What do we want to know?"),
    ("First look", "Does the effect show up at all?"),
    ("Main test", "Enough cases for a Yes or No"),
    ("Checked again", "Counted again by the others, and a second model"),
    ("Final test", "Fresh material, plan fixed beforehand"),
    ("Write-up", "A short paper you can share"),
)
WORDS = {"done": "Yes", "now": "Being planned", "again": "Needs another try",
         "ready": "Waits for your yes", "later": "Not started"}
FILE = "how-far.json"


def stamp(text):
    return hashlib.sha256(text.encode()).hexdigest()


def proof(plan, text, tests):
    """Keep the outcome of the existing strict paper check. Never repeat it on a page."""
    if tests and plan and plan.strip() and text:
        return {"plan": stamp(plan), "paper": stamp(text), "tests": sorted(tests)}
    return {}


def purpose(entry):
    # 'step' is a position in this particular brief. It has no meaning here.
    return {k: entry[k] for k in ("second_model_for", "recount_of", "final_for")
            if isinstance(entry.get(k), str) and entry[k]}


def small(path):
    try:
        with sidework.regular(path) as f:
            data = f.read(65537)
        return data.decode() if len(data) <= 65536 else ""
    except (OSError, ValueError):
        return ""


def record(path):
    try:
        return json.loads(small(path))
    except (ValueError, RecursionError):
        return None


def settings(s):
    path = s.meta / FILE
    if not path.exists():
        return {}
    saved = record(path)
    if isinstance(saved, dict) and all(k in ("1", "2", "3", "4", "5", "6") and isinstance(v, dict)
            and all(isinstance(v.get(f), str) for f in ("state", "by", "when", "reason")) and v["state"] in WORDS
            for k, v in saved.items()):
        return saved
    raise ValueError("The saved steps could not be read.")


def automatic(T, s, brief, roles, changed, top, runs, rounds, waiting):
    """Use the page's already checked files, roles, result and open decisions."""
    jobs = {j["id"]: j for j in s.state["jobs"]}
    bad = {key for key, _ in changed}
    counts = [x for run in runs for p in run.get("passes", []) for x in p.get("recounts", []) if isinstance(x, dict)]
    corrected = {x["experiment"] for x in counts if x.get("changes") and isinstance(x.get("experiment"), str)}
    pin = top["basis"] == "main"
    source = top.get("source") if pin else None
    named = source and next((k for k, j in jobs.items() if source == k or source in j.get("files", {})), None)
    tests = {n: [] for n in range(2, 6)}
    unlabelled = []
    for k, r in roles.items():
        if r["small"] or r["state"] == "not run":
            continue
        if r["first"]:
            tests[2].append(k)
        elif purpose(r):
            continue
        elif r["role"] == "pilot":
            tests[2].append(k)
        elif r["role"] == "main" or k == named and not r["role"]:
            tests[3].append(k)
        elif not r["role"] and jobs[k]["status"] == "finished":
            unlabelled.append(k)

    def latest(keys):
        return max((k for k in reversed(keys) if k in jobs and jobs[k]["status"] in T.ENDED),
                   key=lambda k: jobs[k].get("ended") or 0, default=None)

    first = latest(tests[2])
    main = named if named in tests[3] else latest(tests[3])
    if main:
        for k, r in roles.items():
            if k == main or r["small"] or r["first"] or r["state"] == "not run" or len(purpose(r)) != 1:
                continue
            if main in (r.get("second_model_for"), r.get("recount_of")):
                tests[4].append(k)
            elif r.get("final_for") == main:
                tests[5].append(k)

    steps = [dict(name=name, question=q, state="later", label=WORDS["later"], why="No record yet.") for name, q in STEPS]

    def put(n, state, why, label=""):
        steps[n - 1].update(state=state, why=why, label=label or WORDS[state])

    question = view.question(brief)
    ready = view.ready(brief)
    if question and ready:
        put(1, "done", "The brief gives the question.")
    else:
        put(1, "later", "The brief has no question yet.")

    @functools.cache
    def problem(k):
        j = jobs[k]
        if k in bad or not j.get("files"):
            return "The result changed or is missing."
        if k in corrected:
            return "A new count changed the result."
        if j["status"] != "finished" or j.get("reading") == "failed":
            return "The test could not give an answer." if j["status"] == "unclear" else "The test did not finish."
        if not j.get("reading") and (j.get("approved_reading") or roles[k].get("reading")):
            return "The replies still need reading."
        path = f"results/{k}/progress.json"
        if path in j["files"]:
            p = view.progress(record(s.dir / path))
            if not p or any(x["done"] < x["total"] for x in p["parts"]):
                return "The count is incomplete."
        if not any(f.startswith(f"results/{k}/") and f.rsplit("/", 1)[-1] not in
                   ("run.json", "output.log", "progress.json") for f in j["files"]):
            return "No result was saved."
        return ""

    if first:
        why = problem(first)
        put(2, "again" if why else "done", why or f"First look finished · {first}")

    verdict = T.tables.answer(top["answer"])[0]
    # A pilot can have an inconclusive result of its own.
    main_answer = pin or top["basis"] == "round" or (main and top.get("source") == main)
    correction = not top.get("source") and any(x.get("changes") for x in counts)
    if pin and top["answer"] == "none":
        put(3, "again", "The main result changed or was withdrawn.")
    elif main in corrected:
        put(3, "again", "A new count changed the main result.")
    elif verdict == "can't tell" and (main_answer or correction):
        put(3, "again", "The main result says “Can’t tell”.")
    elif main:
        path = f"results/{main}/answer.json"
        answer = record(s.dir / path) if main not in bad and path in jobs[main].get("files", {}) else None
        script = T.tables.answer(view.answer(answer))[0]
        if why := problem(main):
            put(3, "again", why)
        elif script == "can't tell" and not jobs[main].get("reading"):
            put(3, "again", "The test says “Can’t tell”.")
        elif (verdict if pin else script) in ("yes", "no") and (not pin or named == main):
            put(3, "done", f"Main result · {main}")
        else:
            put(3, "now", f"No Yes or No recorded for {main}.", "Waiting for an answer")

    counted = main and any(x.get("experiment") == main and x.get("counted") is True
                           and x.get("changes") is False for x in counts)
    check = latest([k for k in tests[4] if roles[k].get("recount_of") == main])
    second = latest([k for k in tests[4] if roles[k].get("second_model_for") == main])
    if main in bad or main in corrected:
        put(4, "again", "The main result needs checking again.")
    elif second and problem(second):
        put(4, "again", "The test on a second model needs another try.")
    elif check and problem(check):
        put(4, "again", "The results need counting again.")
    elif (counted or check) and second:
        put(4, "done", f"Counted again · {main}. Second model · {second}.", "Yes, both")
    elif counted or check or second:
        put(4, "now", f"Counted again · {main}" if not second else f"Second model · {second}",
            "Still needs a second model" if not second else "Still needs a recount")

    checked = next((r.get("proof") for r in rounds if r["passed"]), None)
    final = latest(checked["tests"]) if checked else None
    if checked and (not final or checked["paper"] != stamp(small(s.dir / "PAPER.json"))):
        put(5, "again", "The final result was withdrawn.")
    elif final:
        if why := problem(final):
            put(5, "again", why)
        elif checked["plan"] != stamp(small(s.dir / "PLAN.md")):
            put(5, "again", "The plan changed or is missing.")
        else:
            put(5, "done", f"Fresh material and a plan fixed beforehand · {final}")
    elif final := latest(tests[5]):
        if why := problem(final):
            put(5, "again", why)
        else:
            put(5, "now", "The plan and fresh material still need checking.", "Awaiting checks")

    paper = small(s.dir / "PAPER.md")
    if paper.strip():
        put(6, "done", "The study has a short paper.")

    for n, keys in tests.items():
        if steps[n - 1]["state"] in ("done", "again"):
            continue
        if any(roles[k]["state"] == "running" for k in keys):
            put(n, "now", "A test is running.", "Running")
            steps[n - 1]["running"] = True
        elif any(k in waiting for k in keys):
            put(n, "ready", "A test waits for your yes.")

    # Remember what a person saw. A removed result, changed verdict or missing
    # half of a check must not silently inherit an old "done".
    result = [main, source, top["answer"], top["sentence"]] if pin else main
    checks = [main, check, second, bool(counted)] if main else None
    # Old results without roles never advance a step. If a person has marked one
    # done, ask for a new check when one of those results is no longer intact.
    unknown = tuple(k for k in unlabelled if k not in bad and k not in corrected)
    evidence = [(question or brief) if ready else "", first or unknown, result or unknown, checks or unknown, final or unknown, paper]
    return steps, evidence


def snapshot(item, previous=None):
    """Compare only the old unlabelled tests. Adding a new one withdraws nothing."""
    if isinstance(item, tuple) and item:
        if isinstance(previous, dict) and type(previous.get("count")) is int:
            item = item[:previous["count"]]
        return {"count": len(item), "stamp": stamp(json.dumps(item))}
    return stamp(json.dumps(item)) if item else None


def display(steps, evidence, saved):
    for n, step in enumerate(steps, 1):
        setting = saved.get(str(n))
        if not setting:
            continue
        state = setting["state"]
        keep = step["state"] == "again"
        if state == "done" and not keep:
            keep = step["state"] == "ready" or step.get("running") or n == 1 and not evidence[0]
            old = setting.get("result")
            if old and old != snapshot(evidence[n - 1], old) and not (n == 4 and step["state"] == "done"):
                reason = step["label"] if n == 4 and step["state"] == "now" else "The result changed or was withdrawn."
                step.update(state="again", label=WORDS["again"], why=reason)
                keep = True
        if not keep:
            label = "Yes, both" if n == 4 and state == "done" else WORDS[state]
            step.update(state=state, label=label, why=setting["reason"] if state == "again" else "")
        who = "Previously marked done by" if keep and state == "done" else "Set by"
        step["set"] = f'{who} {setting["by"]} · {setting["when"]}'
        if setting["reason"] and setting["reason"] != step["why"]:
            step["set"] += " · " + setting["reason"]
    done = next((i for i, step in enumerate(steps) if step["state"] != "done"), len(steps))
    return {"done": done, "steps": steps}


def arguments(sub):
    p = sub.add_parser("how-far", help="show or set the six study steps")
    p.add_argument("study")
    p.add_argument("step", nargs="?", type=int, choices=range(1, 7))
    p.add_argument("state", nargs="?", choices=[*WORDS, "auto"])
    p.add_argument("reason", nargs="?", default="")
    p.add_argument("--by", default="you")


def command(T, a):
    if a.step and not a.state:
        raise ValueError("Give a state for this step.")
    path = Path(a.study).expanduser().resolve()
    s = T.CardStudy(path if (path / ".trio").is_dir() else sidework.place(T, a.study))
    if s.warning:
        raise ValueError(s.warning)
    page = T.Page(str(s.dir))
    rounds = page.rounds(s)
    roles, changed = s.roles(rounds), s.changed_results(page.digest)
    free = set()
    for j in s.waiting():
        if not s.has_yes(j["id"]) and not s.auto_tests(j) and s.job_record(j):
            free.add(j["id"])
    brief = (s.dir / "BRIEF.md").read_text()
    runs = T.clean.read(s.meta)["runs"]
    top = T.tables.headline(T, page, s, roles, changed, rounds, runs)
    steps, evidence = automatic(T, s, brief, roles, changed, top, runs, rounds, free)
    if a.step:
        by, reason = " ".join(a.by.split()), " ".join(a.reason.split())
        if not by or len(by) > 60 or len(reason) > 200:
            raise ValueError("Give a name up to 60 characters and a reason up to 200.")
        if s.meta.is_symlink():
            raise ValueError("The study folder for these steps is a link.")
        with (s.meta / "how-far.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            saved = settings(s)
            key = str(a.step)
            if a.state == "auto":
                saved.pop(key, None)
            else:
                when = dt.datetime.now().strftime("%d %b %Y at %H:%M")
                saved[key] = dict(state=a.state, by=by, when=when, reason=reason)
                if a.state == "done":
                    saved[key]["result"] = snapshot(evidence[a.step - 1])
            T.write_json(s.meta / FILE, saved)
    status = display(steps, evidence, settings(s))
    print(f"How far: {status['done']} of 6 done")
    for i, x in enumerate(status["steps"], 1):
        print(f'{i} {x["name"]} · {x["state"]} · ' + " · ".join(filter(None, (x["label"], x["why"], x.get("set")))))
