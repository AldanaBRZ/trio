"""The paper page of a study, its logbook, and first looks.

PAPER.json is about one page: the question, the claims with their evidence, what is not ruled out, and what is missing.
The AI that leads a round keeps it, the others check it, and Trio compares its numbers with the saved results. Trio also
decides how far a claim may go: "shown" takes a plan that was fixed before the test, fresh data and two checkers.
The logbook is written by Trio alone, one line for each test and each round. A line is never changed: a correction is a
new line. A first look is a small test that one AI checks instead of two. It is never proof. `T` is trio.py."""
import json
import re
import time

import clean
import inwords
import view

PAPER, PLAN = "PAPER.json", "PLAN.md"
TOP = 5500  # characters that the page may have
STATES = {"idea": "Idea", "first": "Seen in a first test", "shown": "Shown", "out": "Ruled out"}
CHOICES = {"plan": "fix the plan", "question": "change the question", "drop": "drop the claim"}
STAGES = ("Exploring", "Plan fixed", "Proving")
MINUTES, LOOKS = 60, 3  # the most that a first look may take, and how many one gap may get
MARK = "First look, not proof"
NUMBER = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


# -- the paper page

def texts(xs, few, words, most):
    return [t for x in (xs if isinstance(xs, list) else [])[:most] if (t := few(x, words))]


def read(text):
    """The page as Trio can use it, or None if it is not there or no JSON object. Parts that do not fit are left out."""
    try:
        x = json.loads(text or "")
    except ValueError:
        return None
    if not isinstance(x, dict):
        return None
    few, rows, dicts = view.few, [], lambda xs: [r for r in xs if isinstance(r, dict)] if isinstance(xs, list) else []
    for i, c in enumerate(dicts(x.get("claims"))[:3]):
        proof = [{"test": str(e.get("test") or "")[:80], "says": few(e.get("says"), 40), "sums": [str(s)[:80] for s in e.get("sums") or []][:6] if isinstance(e.get("sums"), list) else []}
                 for e in dicts(c.get("evidence"))[:5]]
        rows.append({"id": f"C{i + 1}", "text": few(c.get("text"), 40), "state": c.get("state") if c.get("state") in STATES else "idea", "evidence": proof})
    gaps = [{"id": str(g.get("id") or ""), "text": few(g.get("text"), 40)} for g in dicts(x.get("gaps"))[:8]]
    after = [{"gap": str(a.get("gap") or ""), "choice": a["choice"], "why": few(a.get("why"), 40)} for a in dicts(x.get("after_looks"))[:4] if a.get("choice") in CHOICES]
    charts = [{"shows": few(c.get("shows"), 30), "file": str(c.get("file") or "")[:200]} for c in dicts(x.get("charts"))[:6]]
    return {"question": few(x.get("question"), 50), "why": few(x.get("why"), 60), "claims": rows, "others": texts(x.get("others"), few, 40, 5),
            "limits": texts(x.get("limits"), few, 40, 5), "gaps": gaps, "charts": charts, "after_looks": after, "files": texts(x.get("files"), few, 30, 15)}


def amounts(text):
    return [n.rstrip(",").replace(",", "") for n in NUMBER.findall(text)]


def lost(row, text):
    """The numbers of one piece of evidence that do not stand in the saved result. A sum counts if its parts stand there
    and Trio gets the same, and a share if it follows from an "9 of 144" beside it."""
    have = set(amounts(text))
    for s in row["sums"]:  # "5 + 3 = 8"
        if m := re.fullmatch(r"\s*(\d+(?:\s*\+\s*\d+)+)\s*=\s*(\d+)\s*", s):
            parts = re.findall(r"\d+", m[1])
            if set(parts) <= have and sum(map(int, parts)) == int(m[2]):
                have.add(m[2])
    said = row["says"]
    shares = [100 * int(a) / int(b) for a, b in re.findall(r"(?<![\w.])(\d+) of (\d+)", said.replace(",", "")) if int(b) and {a, b} <= have]
    out = []
    for m in NUMBER.finditer(said):
        n = m[0].rstrip(",").replace(",", "")
        share = re.match(r"\s?(?:%|percent)", said[m.end():]) and any(round(p, len(n.partition(".")[2])) == float(n) for p in shares)
        if n not in have and not share:
            out.append(n)
    return list(dict.fromkeys(out))


def result(s, id):
    """The text of a saved result and of what two AIs read in it, for looking up numbers. "" if there is none."""
    if not re.fullmatch(r"r\d+-[\w.-]+", id) or not (s.dir / "results" / id).is_dir():
        return ""
    more = s.dir / "results" / f"{id}-read-by-ais"
    return "\n".join(inwords.read(s.dir / "results" / id) + (inwords.read(more) if more.is_dir() else []))


def record(T, s, job):
    m = re.match(r"r(\d+)-", job["id"])
    return m and T.read_json(s.meta / "rounds" / f"{int(m[1]):03}.json", None) or {}


def data_of(s, job):
    """The files with questions or texts that the script of an experiment names."""
    files = clean.code_of(s, job["commit"])
    text = "\n".join(files.get(f, "") for f in clean.uses(job["script"], files))
    return {f for f in re.findall(r"(?<![\w/-])data/[\w./-]+\.\w+", text)}


def plan_fixed(T, s, commit="HEAD"):
    """The round in which the plan got its present form, if two AIs checked that round, else None."""
    if not s.git("ls-tree", commit, "--", PLAN):
        return None
    blob = s.git("rev-parse", f"{commit}:{PLAN}").strip()
    for p in sorted((s.meta / "rounds").glob("*.json")):
        r = T.read_json(p, {})
        if r.get("passed") and s.git("ls-tree", r["commit"], "--", PLAN) and s.git("rev-parse", f"{r['commit']}:{PLAN}").strip() == blob:
            return r["round"] if r.get("rule") == "full" and checkers(r) > 1 else None
    return None


def checkers(rec):
    """How many AIs that did not do the work passed it last."""
    last = (rec.get("audits") or [{}])[-1]
    return len({a for a, v in last.items() if v.get("verdict") == "pass" and not v.get("by_hand")} - {rec.get("lead"), rec.get("made_by")})


def short_of(T, s, id):
    """Why one test cannot show a claim, in plain words, or "" if it can."""
    job = next((j for j in s.state["jobs"] if j["id"] == id), None)
    if job and s.no_answer(job):
        return T.UNCLEAR + "."
    if not job or job["status"] != "finished":
        return "The test has no finished result."
    rec = record(T, s, job)
    if rec.get("rule") != "full":
        return f"{MARK}."
    if str(s.handed_in(job).get("role") or "") != "main":
        return "It was a check or a small trial, not the proving test."
    if checkers(rec) < 2:
        return "It waits for a second checker."
    now, then = s.git("ls-tree", "HEAD", "--", PLAN).split(), s.git("ls-tree", job["commit"], "--", PLAN).split()
    fixed = plan_fixed(T, s, job["commit"]) if then else None
    if fixed is None or fixed >= rec["round"]:
        return "Its plan was not fixed before the test."
    if now[:3] != then[:3]:
        return "The plan was changed after the test."
    old = {f for j in s.state["jobs"] if j["id"] != id and s.completed(j) and record(T, s, j).get("rule") in ("first", "small") for f in data_of(s, j)}
    return "It uses data that a first look had already used." if old & data_of(s, job) else ""


def judge(T, s, x):
    """The page with what Trio itself can tell: how far each claim may go, and numbers that it did not find."""
    for c in x["claims"]:
        c["said"], c["note"], why = c["state"], "", []
        for e in c["evidence"]:
            text = result(s, e["test"])
            e["there"], e["lost"], e["first"] = bool(text), lost(e, text) if text else [], ""
            job = next((j for j in s.state["jobs"] if j["id"] == e["test"]), None)
            e["first"] = MARK if job and record(T, s, job).get("rule") in ("first", "small") else ""
            if c["state"] in ("shown", "out"):
                why.append(short_of(T, s, e["test"]) if text and not e["lost"] else "Its numbers do not stand in the saved result.")
        good = [e for e in c["evidence"] if e["there"] and not e["lost"]]
        if c["state"] in ("shown", "out") and (not why or all(why)):
            c.update(state="first" if good else "idea", note=why[0] if why else "It names no test.")
        elif c["state"] == "first" and not good:
            c.update(state="idea", note="It names no saved test whose numbers Trio could find.")
    return x


def wrong(T, s, text):
    """What is wrong with the page, one line each, for the AI that leads."""
    if text is None:
        return [f"{PAPER} is missing. Write it as your task said, at most 5,000 characters."]
    x, out = read(text), []
    if x is None:
        return [f"{PAPER} is not a JSON object."]
    if len(text) > TOP:
        out.append(f"{PAPER} has {len(text):,} characters. Shorten it to at most 5,000.")
    out += [f"{PAPER} has nothing in \"{k}\", or it is too long." for k in ("question", "why", "claims", "gaps") if not x[k]]
    for c in judge(T, s, x)["claims"]:
        if not c["text"]:
            out.append(f"Claim {c['id']} in {PAPER} is empty or has more than 40 words.")
        for e in c["evidence"]:
            if not e["there"]:
                out.append(f"Claim {c['id']} in {PAPER} names the test {e['test'] or 'without a name'}, which has no saved result.")
            elif not e["says"]:
                out.append(f"\"says\" of {e['test']} under claim {c['id']} is empty or has more than 40 words.")
            elif e["lost"]:
                out.append(f"Under claim {c['id']}, these numbers do not stand in the result of {e['test']}: {', '.join(e['lost'])}. Correct them, or give the sum in \"sums\".")
        if c["said"] != c["state"]:
            out.append(f"Claim {c['id']} cannot be \"{c['said']}\" yet, only \"{c['state']}\": {c['note']}")
    ids = [g["id"] for g in x["gaps"]]
    if not all(re.fullmatch(r"G\d+", i) for i in ids) or len(set(ids)) < len(ids):
        out.append(f"Each of the \"gaps\" in {PAPER} needs an id of its own, such as G1.")
    out += [f"\"after_looks\" in {PAPER} has to say what follows for {g}, which had {LOOKS} first looks: \"plan\", \"question\" or \"drop\", and why."
            for g in used_up(T, s) if g in ids and not any(a["gap"] == g and a["why"] for a in x["after_looks"])]
    return out


def stage(T, s):
    """How far the study is, by what is saved: 0 exploring, 1 plan fixed, 2 proving."""
    n = plan_fixed(T, s)
    if n is None:
        return 0
    later = [j for j in s.state["jobs"] if record(T, s, j).get("round", 0) > n and str(s.handed_in(j).get("role") or "") == "main" and s.declined(j["id"]) is None]
    return 2 if later else 1


# -- first looks

def looks(T, s):
    """How many first looks each gap has had, by the rounds that passed with one."""
    out = {}
    for p in sorted((s.meta / "rounds").glob("*.json")):
        r = T.read_json(p, {})
        if r.get("rule") == "first" and r.get("passed") and (g := (r.get("first") or {}).get("gap")):
            out[g] = out.get(g, 0) + 1
    return out


def used_up(T, s):
    return [g for g, n in looks(T, s).items() if n >= LOOKS]


def first_look(T, s, summary, scripts):
    """Whether a round may go by the rule for first looks: ({"gap", "asks"}, "") or (None, why not). (None, "") if it does
    not ask for that. Trio decides this by itself; the auditor can only take it back."""
    said = summary.get("experiments") if isinstance(summary, dict) else None
    rows = [x for x in said if isinstance(x, dict)] if isinstance(said, list) else []
    if not any(x.get("first_look") for x in rows):
        return None, ""
    # Another changed script without an entry comes from the set-aside round that this one goes on from. It is never shown and cannot run.
    if len(rows) != 1 or scripts and rows[0].get("script") not in scripts:
        return None, "it hands in more than one script"
    x = rows[0]
    gap = x["first_look"].get("gap") if isinstance(x["first_look"], dict) else None
    if x.get("role") not in ("check", "pilot"):
        return None, "it is not a check or a pilot"
    if not isinstance(gap, str) or not re.fullmatch(r"G\d+", gap):
        return None, "it names no gap of the paper page"
    if gap in used_up(T, s):
        return None, f"{gap} has had {LOOKS} first looks already"
    if x.get("internet") or x.get("reads"):
        return None, "it asks for the internet or for other folders"
    if not view.asks(x):
        return None, "it has no short question"
    most = T.minutes(x.get("time"))
    if not most or most > MINUTES:
        return None, f"it does not say that it takes at most {MINUTES} minutes"
    return {"gap": gap, "asks": view.asks(x)}, ""


def sift(v):
    """An audit of a first look, with only those objections as a block that may be one: (a) harm outside the study, (b) a
    wrong or unreadable result, with a real case and what it would look like, (c) a limit that is passed. The rest is known."""
    stay, go = [], []
    for b in v.get("blocking") or []:
        t = str(b).strip()
        m = re.match(r"\(?([abc])\)", t)
        (stay if m and (m[1] != "b" or re.search(r"\bcase:\s*\S", t, re.I) and re.search(r"\bwrong result:\s*\S", t, re.I)) else go).append(t)
    old = v.get("known") if isinstance(v.get("known"), list) else []
    return v | {"blocking": stay, "known": [*old, *({"text": t, "place": "", "when": ""} for t in go)],
                "verdict": "block" if stay else "pass", **({"moved": go} if go else {})}


# -- the logbook

def of_round(r):
    """The line for a round, from its record."""
    did, passed = r.get("summary") or {}, bool(r.get("passed"))
    few, last = view.few, (r.get("audits") or [{}])[-1]
    plan, found = r["proposals"][0]["proposal"], view.told(did)
    plain = view.short(did)
    first = next((x for x in found.get("findings") or [] if x.get("text")), {})
    against = [str(p.get("text") if isinstance(p, dict) else p) for v in last.values() for p in v.get("plain") or []]
    return {"id": f"round {r['round']}", "kind": "Round", "asks": view.sentence(str(plan.get("plain") or plan["title"])),
            "did": found.get("did") or view.sentence(str(did.get("plain_summary") or did.get("summary") or "")),
            "state": "Passed" if passed else "Cut off" if r.get("cut") else "Set aside", "result": plain.get("short") or first.get("text") or "",
            "number": first.get("basis") or "" if passed else "", "means": first.get("text") or "" if passed else few(against[0], 60) if against else "The work was not taken into the study.",
            "next": found.get("missing") or "", "first": MARK if r.get("rule") == "first" else "", "chart": ""}


def of_test(T, s, j):
    """The line for an experiment. Without the words that two AIs agreed on, it is what the script itself wrote."""
    card, w, no = view.experiment([s.handed_in(j)], j["script"], ""), inwords.show(s, T, j["id"]), s.no_answer(j)
    why = s.declined(j["id"])
    said = view.answer(T.read_json(s.dir / "results" / j["id"] / "answer.json", None))
    state = "Not run" if why is not None else "Finished" if j["status"] == "finished" else T.UNCLEAR if no else "Failed"
    chart = next((f for f in j.get("files", {}) if re.fullmatch(r"chart[\w-]*\.json", f.rsplit("/", 1)[-1])), "")
    return {"id": j["id"], "kind": "Test", "asks": (w or {}).get("question") or card["asks"] or card["what"], "did": card["what"], "state": state,
            "result": (w["answer"].capitalize() + ". " + w["why"]) if w else said or (f"You declined it. {why}".strip() if why is not None else ""),
            "number": "; ".join(f"{b['label']}: {b['count']} of {b['of']}" for b in w["bars"]) if w else "",
            "means": card["outcomes"][0]["text"] if not w and state == "Finished" and len(card["outcomes"]) == 1 else "", "next": (w or {}).get("next") or "",
            "first": MARK if record(T, s, j).get("rule") in ("first", "small") else "", "chart": chart}


def lines(meta):
    out = []
    f = meta / "logbook.jsonl"
    for x in f.read_text().splitlines() if f.exists() else []:
        try:
            out.append(json.loads(x))
        except ValueError:
            continue  # a line that was cut off
    return [x for x in out if isinstance(x, dict) and x.get("id")]


def due(T, s, final=False):
    """What belongs into the logbook and is not in it, oldest first: rounds and tests that have ended, and new facts about old lines."""
    have, out = {}, []
    for x in lines(s.meta):
        have[x["id"]] = x
    for p in sorted((s.meta / "rounds").glob("*.json")):
        r = T.read_json(p, None)
        if r and r.get("proposals"):
            got = of_round(r)
            if r.get("accepted"):
                got["state"] = "Accepted by you"
            out.append((p.stat().st_mtime if got["id"] not in have else time.time(), got))
    for j in s.state["jobs"]:
        ended = j["status"] in T.ENDED
        if ended or s.declined(j["id"]) is not None:
            run = s.dir / "results" / j["id"] / "run.json"
            out.append((run.stat().st_mtime if run.exists() and j["id"] not in have else time.time(), of_test(T, s, j) | {
                "waits": ended and not final and j["status"] == "finished" and not inwords.show(s, T, j["id"])}))
    new = []
    for at, x in sorted(out, key=lambda r: r[0]):
        old, waits = have.get(x["id"]), x.pop("waits", False)
        if old and x["state"] == T.UNCLEAR and old["state"] in ("Failed", "No answer yet"):
            continue  # the old entry is read as complete, without adding a correction
        if old is None or old["state"] != x["state"] or not old["result"] and x["result"]:
            new.append(x | {"at": at, "waits": waits, **({"corrects": True} if old else {})})
    return new


def write(T, s, final=False):
    """Adds what is due. Called only by the one that works on the study, so two never write at once."""
    first = not (s.meta / "logbook.jsonl").exists()
    rows = [x for x in due(T, s, final) if not x["waits"]]
    if rows:
        with open(s.meta / "logbook.jsonl", "a") as f:
            for x in rows:
                x.pop("waits")
                f.write(json.dumps(x | ({"later": True} if first else {}), ensure_ascii=False) + "\n")


def book(T, s):
    """The logbook as the page shows it, newest first, with what has ended and is not written down yet."""
    rows = lines(s.meta)
    unclear = {j["id"] for j in s.state["jobs"] if s.no_answer(j)}
    for x in rows:
        if x["id"] in unclear:
            x["state"] = T.UNCLEAR
    have = {x["id"] for x in rows}
    return [*reversed(rows + [x | {"open": x["waits"]} for x in due(T, s)
                              if x["waits"] or x["kind"] == "Test" and x["id"] not in have])]
