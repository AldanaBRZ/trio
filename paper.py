"""The paper page of a study, its logbook, and first looks.

PAPER.json is about one page: the question, the claims with their evidence, what is not ruled out, and what is missing.
The AI that leads a round keeps it, the others check it, and Trio compares its numbers with the saved results. Trio also
decides how far a claim may go: "shown" takes a plan that was fixed before the test, fresh data and two checkers.
The logbook is written by Trio alone, one line for each test and each round. A line is never changed: a correction is a
new line. A first look is a small test that one AI checks instead of two. It is never proof. `T` is trio.py."""
from collections import Counter
from decimal import Decimal
import csv
import json
import jsonl
import subprocess
import re
import time

import byhand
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
        proof = [{"test": str(e.get("test") or "")[:80], "says": few(e.get("says"), 40),
                  **({"field": str(e["field"])[:180]} if e.get("field") else {}), "sums": [str(s)[:80] for s in e.get("sums") or []][:6] if isinstance(e.get("sums"), list) else []}
                 for e in dicts(c.get("evidence"))[:5]]
        rows.append({"id": f"C{i + 1}", "text": few(c.get("text"), 40), "state": c.get("state") if isinstance(c.get("state"), str) and c["state"] in STATES else "idea", "evidence": proof})
    gaps = [{"id": str(g.get("id") or ""), "text": few(g.get("text"), 40)} for g in dicts(x.get("gaps"))[:8]]
    after = [{"gap": str(a.get("gap") or ""), "choice": a["choice"], "why": few(a.get("why"), 40)} for a in dicts(x.get("after_looks"))[:4] if isinstance(a.get("choice"), str) and a["choice"] in CHOICES]
    charts = [{"shows": few(c.get("shows"), 30), "file": str(c.get("file") or "")[:200]} for c in dicts(x.get("charts"))[:6]]
    return {"question": few(x.get("question"), 50), "why": few(x.get("why"), 60), "claims": rows, "others": texts(x.get("others"), few, 40, 5),
            "limits": texts(x.get("limits"), few, 40, 5), "gaps": gaps, "charts": charts, "after_looks": after, "files": texts(x.get("files"), few, 30, 15)}


def amounts(text):
    return [n.rstrip(",").replace(",", "") for n in NUMBER.findall(text)]


def old_lost(row, text):
    """The numbers of one piece of evidence that do not stand in the saved result. A sum counts if its parts stand there
    and Trio gets the same, and a share if it follows from an "9 of 144" beside it."""
    have = set(amounts(text))
    # Older papers compared digit strings. Count an exact decimal match too.
    same = {value for _, value in values(text)}
    for s in row["sums"]:  # "5 + 3 = 8"
        if m := re.fullmatch(r"\s*(\d+(?:\s*\+\s*\d+)+)\s*=\s*(\d+)\s*", s):
            parts = re.findall(r"\d+", m[1])
            if set(parts) <= have and sum(map(int, parts)) == int(m[2]):
                have.add(m[2])
    said = row["says"]
    shares = [100 * int(a) / int(b) for a, b in re.findall(r"(?<![\w.])(\d+) (?:out )?of (\d+)", said.replace(",", "")) if int(b) and {a, b} <= have]
    out = []
    for m in NUMBER.finditer(said):
        n = m[0].rstrip(",").replace(",", "")
        share = re.match(r"\s?(?:%|percent)", said[m.end():]) and any(round(p, len(n.partition(".")[2])) == float(n) for p in shares)
        if n not in have and not share and (Decimal(n), "") not in same:
            out.append(n)
    return list(dict.fromkeys(out))


VALUE = re.compile(r"(?<![\w.+−-])([+−-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?:[eE][+-]?\d{1,4})?)(?![\d_-]|\.\d)")
UNIT = re.compile(r"\s*(%|(?:percentage points?|percent|pp|ms|milliseconds?|seconds?|sec|s|minutes?|hours?|kg|mg|g|cm|km|mm|m|points?)\b)", re.I)
COUNT = re.compile(r"\s+(?:runs?|tests?|steps?|groups?|models?|trials?|cases?|examples?|sets?|times?|ways?|parts?|methods?|pairs?|conditions?)\b", re.I)


def values(text):
    """Signed amounts and clear units. Ignore identifiers, ordinals and short counts of things in the design."""
    for m in VALUE.finditer(text):
        tail = text[m.end():m.end() + 50]
        n = m[1].replace(",", "").replace("−", "-")
        u = UNIT.match(tail)
        if not u and (re.match(r"\w", tail) or len(n) == 1 and COUNT.match(tail)):
            continue
        if n[0].isdigit() and re.search(r"\b(fell|decreased|dropped|declined) by\s*$", text[max(0, m.start()-24):m.start()], re.I):
            n = "-" + n
        unit = u[1].lower() if u else ""
        if unit not in ("ms", "s"):
            unit = unit.removesuffix("s")
        unit = {"percent": "%", "percentage point": "pp", "millisecond": "ms", "sec": "s", "second": "s"}.get(unit, unit)
        yield n, (Decimal(n), unit)


def lost(row, text):
    """Compare only like amounts. Each addend needs its own occurrence in the result."""
    have = Counter(value for _, value in values(text))
    counts = Counter({n: k for (n, unit), k in have.items() if not unit})
    for s in row.get("sums", []):
        if m := re.fullmatch(r"\s*(\d+(?:\s*\+\s*\d+)+)\s*=\s*(\d+)\s*", s):
            parts = [int(x) for x in m[1].split("+")]
            if Counter(parts) <= counts and sum(parts) == int(m[2]):
                have[int(m[2]), ""] += 1
    said = row["says"]
    shares = [100 * int(a) / int(b) for a, b in re.findall(r"(?<![\w.+−-])(\d+) (?:out )?of (\d+)\b", said.replace(",", ""))
              if int(b) and (int(a), "") in have and (int(b), "") in have]
    missing = []
    for raw, value in values(said):
        share = value[1] == "%" and any(round(p, len(raw.partition(".")[2])) == float(raw) for p in shares)
        if value not in have and not share:
            missing.append(raw)
    return list(dict.fromkeys(missing))


def checked_numbers(T, s, claim, verified):
    """A checked explanation can cover a derived count. It never upgrades the claim."""
    for e in claim["evidence"]:
        key = e["test"]
        if not e["lost"] or e.get("field") or e.get("problem") or not verified.get(key):
            continue
        words = inwords.show(s, T, key, verified)
        if not words or not words["by"] or not words["check"] or words["by"] == words["check"]:
            continue
        # A number merely mentioned elsewhere is not a check of this statement.
        if e["says"] == words["why"]:
            e.update(lost=[], checked=words["check"])
    if any(e.get("checked") for e in claim["evidence"]) and not any(e["lost"] for e in claim["evidence"]):
        if claim["note"] in ("Its numbers do not stand in the saved result.", "It names no saved test whose numbers Trio could find."):
            claim["note"] = "The count was checked separately. It is not direct evidence for this claim."


def field_value(s, id, field, verified):
    """One scalar at a dotted path in a verified JSON file. Never fall back to another field."""
    m = re.fullmatch(r"([\w.-]+\.json):\s*([\w.-]+)", field)
    if not m or m[1] in ("run.json", "progress.json"):
        return ""
    f = f"results/{id}/{m[1]}"
    if f not in verified.get(id, {}):
        return ""
    try:
        x = json.loads((s.dir / f).read_text(), parse_float=str, parse_int=str)
        for k in m[2].split("."):
            x = x[k]
        return x if isinstance(x, str) and VALUE.fullmatch(x.strip()) else ""
    except (OSError, ValueError, TypeError, KeyError):
        return ""


CHANGED = "The saved result has changed or is missing. Restore it to check the claim."


def result(s, id, verified=None, legacy=False):
    """The text of a saved result and of what two AIs read in it, for looking up numbers. "" if there is none."""
    if not re.fullmatch(r"r\d+-[\w.-]+", id) or not (s.dir / "results" / id).is_dir():
        return ""
    files = None if legacy else (s.verified() if verified is None else verified).get(id, {})
    more = s.dir / "results" / f"{id}-read-by-ais"
    return "\n".join(inwords.read(s.dir / "results" / id, files) + (inwords.read(more, files) if more.is_dir() else []))


def record(T, s, job):
    m = re.match(r"r(\d+)-", job["id"])
    return m and T.read_json(s.meta / "rounds" / f"{int(m[1]):03}.json", None) or {}


def data_of(s, job):
    """The files with questions or texts that the script of an experiment names."""
    files = clean.code_of(s, job["commit"])
    text = "\n".join(files.get(f, "") for f in clean.uses(job["script"], files))
    return {f for f in re.findall(r"(?<![\w/-])data/[\w./-]+\.\w+", text)}


def entries(path, text):
    """Compare whole entries, independent of order, file name and JSON formatting."""
    if path.endswith(".json"):
        rows = json.loads(text)
        if isinstance(rows, dict):
            batches = [v for v in rows.values() if isinstance(v, list)]
            rows = [item for batch in batches for item in batch] if batches else [rows]
        if not isinstance(rows, list):
            rows = [rows]
    elif path.endswith(".jsonl"):
        rows = list(jsonl.values(text.split("\n")))
    elif path.endswith((".csv", ".tsv")):
        rows = list(csv.reader(text.splitlines(), delimiter="," if path.endswith(".csv") else "\t", strict=True))
        if rows and any(x.lower() in ("id", "text", "question", "prompt", "answer", "label") for x in rows[0]):
            rows.pop(0)
    elif path.endswith((".txt", ".md")):
        rows = [line.strip() for line in text.splitlines() if line.strip()]
    else:
        return set()
    return {json.dumps(row, sort_keys=True, ensure_ascii=False) for row in rows}


def inputs(s, job):
    """Use the script and data as they were committed for this test. Unknown is never fresh."""
    paths, rows, known = set(), set(), True
    try:
        ref = job["commit"]
        files = clean.code_of(s, ref)
        for f in clean.uses(job["script"], files):
            if f.endswith((".py", ".sh", ".js")):
                for path in re.findall(r"(?<![\w/-])data/[\w./-]*", files[f]):
                    paths.add(path)
        for path in paths:
            info = s.git("ls-tree", ref, "--", path).split()
            if len(info) < 3 or info[1] != "blob":
                known = False
                continue
            rows.add("blob " + info[2])
            text = files[path] if path in files else s.git("show", f"{ref}:{path}")
            batch = entries(path, text)
            rows.update(batch)
            known &= bool(batch)
    except (KeyError, ValueError, csv.Error, subprocess.CalledProcessError):
        known = False
    return paths, rows, known and bool(rows)


def freshness(T, s, job):
    paths, rows, known = inputs(s, job)
    unknown = "" if known else job["id"]
    jobs = s.state["jobs"]
    at = jobs.index(job)
    for i, earlier in enumerate(jobs):
        if earlier["status"] not in T.ENDED or earlier["id"] == job["id"]:
            continue
        # Older records only give us the order of the jobs when there is no run time.
        if earlier.get("ended") and job.get("ended"):
            if earlier["ended"] >= job["ended"]:
                continue
        elif i > at:
            continue
        old, seen, sure = inputs(s, earlier)
        if paths & old or rows & seen:
            return f"It uses data already used by {earlier['id']}."
        if not sure:
            unknown = earlier["id"]
    return f"Freshness is not known. Trio could not identify all the data of {unknown}." if unknown else ""


def plan_fixed(T, s, commit="HEAD"):
    """The round in which the plan got its present form, if two AIs checked that round, else None."""
    if not s.git("ls-tree", commit, "--", PLAN):
        return None
    blob = s.git("rev-parse", f"{commit}:{PLAN}").strip()
    for p in T.round_files(s.meta):
        r = T.read_json(p, {})
        if r.get("passed") and s.git("ls-tree", r["commit"], "--", PLAN) and s.git("rev-parse", f"{r['commit']}:{PLAN}").strip() == blob:
            return r["round"] if r.get("rule") == "full" and checkers(r) > 1 else None
    return None


def checked(v):
    rows = v.get("checked")
    return isinstance(rows, list) and any(isinstance(x, str) and x.strip() and x != byhand.ONLY_READ for x in rows)


def checker_names(rec):
    """Which AIs that did not do the work passed it last."""
    last = (rec.get("audits") or [{}])[-1]
    return {a for a, v in last.items() if v.get("verdict") == "pass" and not v.get("by_hand")
            and (rec.get("rules", 1) < 2 or checked(v) and not v.get("blocking"))} - {rec.get("lead"), rec.get("made_by")}


def checkers(rec):
    return len(checker_names(rec))


def short_of(T, s, id, strict=None):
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
    if strict is None:
        strict = rec.get("rules", 1) >= 2
    if strict:
        return freshness(T, s, job)
    return old_freshness(T, s, job)


def old_freshness(T, s, job):
    old = {f for j in s.state["jobs"] if j["id"] != job["id"] and s.completed(j)
           and record(T, s, j).get("rule") in ("first", "small") for f in data_of(s, j)}
    return "It uses data that a first look had already used." if old & data_of(s, job) else ""


SUBJECT = r"(?:(?:the|this|a|one|our|that) )?(?:test|run|experiment|pilot|trial|script|r\d+-[\w.-]+)"
FAILED = re.compile(rf"(?:{SUBJECT} (?:failed|crashed|timed out|ended in failure|stopped with an error)|(?:a )?failure (?:occurred|happened))", re.I)
UNCLEAR = re.compile(rf"(?:(?:{SUBJECT}|we|it) (?:could not|couldn['’]t|cannot|can['’]t) (?:tell|say|answer|decide|determine)"
                     rf"(?: (?:whether|if) [^.;!]+| (?:the|its) question)?|(?:{SUBJECT}|the result) (?:was inconclusive|gave no answer)|"
                     r"no answer(?: yet)?|inconclusive|can['’]t tell)", re.I)


def unsuitable(s, job, claim):
    """Only a statement about the test itself can rest on a failed or inconclusive test."""
    text = claim.strip().rstrip(".!")
    if not job:
        return "There is no record of this test."
    if s.no_answer(job):
        if not UNCLEAR.fullmatch(text) or re.search(r"\b(but|however|yet it|therefore)\b", text, re.I):
            return "This test could not tell. It supports only a claim saying so."
    elif job["status"] == "failed":
        if not FAILED.fullmatch(text):
            return "The test failed. It cannot support a finding about the effect."
    elif job["status"] != "finished":
        return "The test has not finished."
    return ""


def judge(T, s, x, rules=None, verified=None):
    """The page with what Trio itself can tell: how far each claim may go, and numbers that it did not find."""
    rules = s.evidence_rules() if rules is None else rules
    if verified is None:
        verified = s.verified() if rules.get("rules", 1) >= 2 else {}
    for c in x["claims"]:
        strict = view.stricter(rules, c)
        c["said"], c["note"], why = c["state"], "", []
        for e in c["evidence"]:
            field = e.get("field") if strict else ""
            text = field_value(s, e["test"], field, verified) if field else result(s, e["test"], verified, legacy=not strict)
            job = next((j for j in s.state["jobs"] if j["id"] == e["test"]), None)
            problem = unsuitable(s, job, c["text"]) if strict else ""
            if strict and not e["says"]:
                problem = 'Say what the test found in "says".'
            if strict and not text:
                if job and e["test"] not in verified:
                    problem = CHANGED
                elif field:
                    problem = f"No numeric value at {field}."
                elif job and job["status"] == "failed" and not problem:
                    text = "The test failed."  # the status itself records this
                else:
                    problem = problem or "There is no saved result."
            e["there"] = bool(text)
            e["lost"] = (lost if strict else old_lost)(e, text) if text else []
            e["first"] = MARK if job and record(T, s, job).get("rule") in ("first", "small") else ""
            if problem:
                e["problem"] = problem
                c["note"] = c["note"] or problem
            if c["state"] in ("shown", "out"):
                why.append(problem or (short_of(T, s, e["test"], strict) if text and not e["lost"] else "Its numbers do not stand in the saved result."))
        good = [e for e in c["evidence"] if e["there"] and not e["lost"] and not e.get("problem")]
        incomplete = (any(why) or len(good) != len(why)) if strict else all(why)
        if strict and good and (missing := lost({"says": c["text"]}, "\n".join(e["says"] for e in good))):
            c.update(state="idea", note=c["note"] or "The evidence does not give these numbers in the claim: " + ", ".join(missing) + ".")
        elif c["state"] in ("shown", "out") and (not why or incomplete):
            reason = next(filter(None, why), "It names no test." if not why else "The evidence is incomplete.")
            c.update(state="first" if good else "idea", note=c["note"] or reason)
        elif c["state"] == "first" and not good:
            c.update(state="idea", note=c["note"] or "It names no saved test whose numbers Trio could find.")
    return x


def wrong(T, s, text, rules=None, proved=None):
    """What is wrong with the page, one line each, for the AI that leads."""
    if text is None:
        return [f"{PAPER} is missing. Write it as your task said, at most 5,000 characters."]
    x, out = read(text), []
    if x is None:
        return [f"{PAPER} is not a JSON object."]
    if len(text) > TOP:
        out.append(f"{PAPER} has {len(text):,} characters. Shorten it to at most 5,000.")
    out += [f"{PAPER} has nothing in \"{k}\", or it is too long." for k in ("question", "why", "claims", "gaps") if not x[k]]
    strict = {c["id"] for c in x["claims"] if view.stricter(rules or {}, c)}
    for c in judge(T, s, x, rules)["claims"]:
        if proved is not None and c["id"] in strict and c["state"] in ("shown", "out"):
            proved.update(e["test"] for e in c["evidence"])
        if not c["text"]:
            out.append(f"Claim {c['id']} in {PAPER} is empty or has more than 40 words.")
        for e in c["evidence"]:
            if e.get("problem"):
                out.append(f"Claim {c['id']}, {e['test']}: {e['problem']}")
            elif not e["there"]:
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
    for p in T.round_files(s.meta):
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
    if not stay and v.get("verdict") != "pass":
        v = v | {"way": "", "way_why": ""}
    return v | {"blocking": stay, "known": [*old, *({"text": t, "place": "", "when": ""} for t in go)],
                "verdict": "block" if stay else "pass", **({"moved": go} if go else {})}


def later_results(s, results, roles, rounds, verified, replaced, page, claims, book):
    """Attach pointers to the display copies only. A shared stage or a later date alone says nothing."""
    jobs = {j["id"]: j for j in s.state["jobs"]}
    times = {key: s.result_time(j, verified) for key, j in jobs.items() if verified.get(key)}
    by = {r["id"]: r for r in results}
    updates, counted = {}, {}
    for key, (end, text) in s.summary["recounts"].items():
        if key in by:
            counted[key] = end
            by[key].update(recount=text, label=view.RECOUNT, answer=text, words=None, count=None, charts=[], reading="",
                           explanation="", told="", verdict="")
            updates[key] = {"test": key, "text": view.RECOUNT + ".", "recount": True}

    # Use the same source as the study, including a result chosen by the person.
    # Older answers can identify related questions, never the current answer.
    target = s.summary.get("answer_test")
    if (target in by and target not in counted and by[target]["label"] == "Finished"
            and times.get(target) and roles[target]["role"] == "main"
            and not roles[target]["small"] and not roles[target]["first"]
            and not view.plain_answer(s.summary["answer"]).startswith("Can't tell")):
        mains = s.main_times({key: files for key, files in verified.items() if jobs[key].get("script")})
        answers = {r["answer_test"] for r in rounds if r["passed"] and r["rule"] == "full" and r["answer"]
                   and r["rules"] >= 2 and view.answer_ready(r, mains)}
        question = view.asks(s.handed_in(jobs[target])) if jobs[target].get("script") else ""
        for key, r in by.items():
            if (not times.get(key) or times[target] <= max(times[key], counted.get(key, 0))
                    or r["label"] not in ("Finished", "Can't tell", view.RECOUNT)):
                continue
            if question and jobs[key].get("script") and view.asks(s.handed_in(jobs[key])) == question:
                text = "A later main test has a result for the same question."
                before, after = r["words"] or {}, by[target]["words"] or {}
                if (key not in counted and before.get("question") == after.get("question")
                        and {before.get("answer"), after.get("answer")} == {"yes", "no"}):
                    text = "A later main test gave the opposite answer."
            elif key in answers and target in answers:
                text = "A later test was used to answer the study question."
            else:
                continue
            updates[key] = {"test": target, "text": text}
        for row in replaced:
            if row["by"] == target:
                updates[row["id"]] = {"test": target, "text": "A later test replaced this one."}

    def mark(row, keys, evidence=False):
        keys = [k if k in jobs else k.removesuffix("-read-by-ais") for k in keys]
        if evidence:
            for key in keys:
                if key in counted:
                    row["update"] = {"test": key, "text": view.RECOUNT + ".", "recount": True}
                    return by[key]["recount"]
        for key in keys:
            if (change := updates.get(key)) and (change.get("recount") or change["test"] not in keys):
                row["update"] = change
                break

    for row in results + replaced + [x for x in book if x["kind"] == "Test" and not x.get("interrupted")]:
        mark(row, [row["id"]])
        if row.get("kind") == "Test" and row["id"] in counted:
            row.update(result=by[row["id"]]["recount"], number="", means="", next="", drawn=None)
    for c in (page or {}).get("claims", []):
        if text := mark(c, [e["test"] for e in c["evidence"]], evidence=True):
            c.update(state="out", text=text, evidence=[], note="")
    for chart in (page or {}).get("charts", []):
        if chart["chart"] and (text := mark(chart, [chart["file"].split("/")[1]], evidence=True)):
            chart.update(chart=None, shows=text)
    for c in claims:
        keys = re.findall(r"(?<![\w/.-])results/(r\d+-[\w.-]+?)(?=/|[\s,;)`\]]|\.$|$)", c["evidence"])
        if text := mark(c, keys, evidence=True):
            c.update(status="overturned", title=text, text="", evidence="", confidence="", overturn="")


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


def of_test(T, s, j, verified=None):
    """The line for an experiment. Without the words that two AIs agreed on, it is what the script itself wrote."""
    verified = s.verified() if verified is None else verified
    files = verified.get(j["id"], {})
    card = view.experiment([s.handed_in(j)], j["script"], "")
    why = s.declined(j["id"])
    result = s.test_result(j, verified)
    said, w = result["answer"], result["words"]
    state = "Not run" if why is not None else result["label"]
    chart = next((f for f in files if re.fullmatch(r"chart[\w-]*\.json", f.rsplit("/", 1)[-1])), "")
    return {"id": j["id"], "kind": "Test", "asks": (w or {}).get("question") or card["asks"] or card["what"], "did": card["what"], "state": state,
            "result": said or (w["answer"].capitalize() + ". " + w["why"] if w else f"You declined it. {why}".strip() if why is not None else ""),
            "number": "; ".join(f"{b['label']}: {b['count']} of {b['of']}" for b in w["bars"]) if w else "",
            "means": (result["explanation"] or "The script finished.") if why is None else "", "next": (w or {}).get("next") or "",
            "first": MARK if record(T, s, j).get("rule") in ("first", "small") else "", "chart": chart}


def interruption(T, s, j, info):
    """One interrupted attempt, separate from a later result with the same test id."""
    key = j["id"]
    marker = T.read_json(s.meta / "jobs" / f"{key}.stop", {})
    attempt = info.get("attempt") or str(info.get("at", "unknown"))
    waiting = info["status"] == "waiting"
    requested = isinstance(marker, dict) and marker.get("attempt") == attempt and marker.get("status") == info["status"]
    if requested:
        reason = "You took back approval before it started." if waiting else "You stopped this test."
    else:
        reason = "The wait ended, cause not known." if waiting else "The test stopped early, cause not known."
    progress = info.get("progress") or {}
    count = f"{progress['done']} of {progress['total']} {progress['unit']}" if progress.get("total") else ""
    return {"id": key, "kind": "Test", "attempt": attempt, "interrupted": True, "number": count,
            "at": info.get("ended") or 0, "asks": view.test_name(s.handed_in(j)),
            "state": "Not run" if waiting else "Not finished", "result": reason,
            "means": "Another run needs your approval." if requested else ""}


def record_stop(T, s, j, info):
    """The supervisor holds this attempt's lock until the entry is safe."""
    row = interruption(T, s, j, info)
    if not any(x.get("attempt") == row["attempt"] and x["id"] == row["id"] for x in lines(s.meta)):
        jsonl.append(s.meta / "logbook.jsonl", row)


def lines(meta):
    return [x for x in jsonl.records(meta / "logbook.jsonl") if x.get("id")]


def of_decision(key, d, override=None, fault_text=""):
    """The logbook line for a method decision made by the AIs, or changed by the person."""
    about = fault_text or d.get("about") or ""
    why = d.get("why") or ""
    if d.get("stricter"):
        why = (why + " " if why else "") + "The two AIs differed, so the stricter decision counted."
    if override:
        return {"id": f"decision {key}", "kind": "Decision", "fault": key, "by": "person",
                "seen": [override["answer"], override.get("answered")], "asks": about,
                "did": "You changed a decision made by the AIs.", "state": "Changed by you",
                "result": override["answer"], "number": "",
                "means": f"Your answer goes first. Earlier, the AIs decided: {d['decision']}" + (f" Reason: {why}" if why else ""),
                "next": "", "first": "", "chart": ""}
    return {"id": f"decision {key}", "kind": "Decision", "fault": key, "by": "ai",
            "seen": [d["decision"], d.get("t")], "asks": about,
            "did": "Decided by the AIs during clean-up, not by you.", "state": "Decided by the AIs",
            "result": d["decision"], "number": "", "means": why, "next": "", "first": "", "chart": ""}


def due(T, s, final=False, verified=None):
    """What belongs into the logbook and is not in it, oldest first: rounds and tests that have ended, and new facts about old lines."""
    verified = s.verified() if verified is None else verified
    have, out = {}, []
    for x in lines(s.meta):
        if not x.get("interrupted"):
            have[x["id"]] = x
    for p in T.round_files(s.meta):
        r = T.read_json(p, None)
        if r and r.get("proposals"):
            got = of_round(r)
            if r.get("accepted"):
                got["state"] = "Accepted by you"
            out.append((p.stat().st_mtime if got["id"] not in have else time.time(), got))
    for j in s.state["jobs"]:
        if j["id"] not in verified:
            continue
        ended = j["status"] in T.ENDED
        if ended or s.declined(j["id"]) is not None:
            run = s.dir / "results" / j["id"] / "run.json"
            out.append((run.stat().st_mtime if run.exists() and j["id"] not in have else time.time(), of_test(T, s, j, verified) | {
                "waits": ended and not final and j["status"] == "finished" and not inwords.show(s, T, j["id"], verified)}))
    data = clean.read(s.meta)
    decided = data.get("decided") or {}
    if decided:
        need_text = any(isinstance(d, dict) and d.get("decision") and not d.get("about") for d in decided.values())
        texts = {f["id"]: f.get("plain") or f["text"] or f["full"][:200] for f in clean.on_list(s, True)} if need_text else {}
        for key, d in decided.items():
            if not isinstance(d, dict) or not d.get("decision"):
                continue
            ov = (data.get("person") or {}).get(key)
            override = ov if isinstance(ov, dict) and ov.get("answer") and ov.get("by") == "person" else None
            got = of_decision(key, d, override, texts.get(key, ""))
            at = (override.get("answered") if override else d.get("t")) or time.time()
            out.append((at, got))
    new = []
    for at, x in sorted(out, key=lambda r: r[0]):
        old, waits = have.get(x["id"]), x.pop("waits", False)
        if old and x["state"] == T.UNCLEAR and old["state"] in ("Failed", "No answer yet", "Finished: can't tell yet"):
            continue  # the old entry is read as complete, without adding a correction
        if old is None or old["state"] != x["state"] or (x["kind"] == "Decision" and old.get("result") != x["result"]) or not old["result"] and x["result"]:
            new.append(x | {"at": at, "waits": waits, **({"corrects": True} if old else {})})
    return new


def write(T, s, final=False):
    """Adds what is due. Called only by the one that works on the study, so two never write at once."""
    first = not (s.meta / "logbook.jsonl").exists()
    rows = [x for x in due(T, s, final) if not x["waits"]]
    for x in rows:
        x.pop("waits")
        jsonl.append(s.meta / "logbook.jsonl", x | ({"later": True} if first else {}))


def book(T, s, verified=None):
    """The logbook as the page shows it, newest first, with what has ended and is not written down yet."""
    verified = s.verified() if verified is None else verified
    rows = lines(s.meta)
    jobs = {j["id"]: j for j in s.state["jobs"]}
    for x in rows:
        if x.get("interrupted") or x["kind"] != "Test":
            continue
        if x["id"] not in verified:
            x.update(result=CHANGED, number="", means="", chart="", next="")
        elif (j := jobs.get(x["id"])) and j["status"] in T.ENDED:
            # Show the current reading without rewriting the original entry.
            current = s.test_result(j, verified)
            x["state"] = current["label"]
            if j.get("reading"):
                for field in ("next", "means", "did", "result"):
                    if view.reading_wait(x.get(field, "")):
                        x[field] = ""
            if current["answer"]:
                x["result"] = current["answer"]
            if current["explanation"]:
                x["means"] = current["explanation"]
    have = {x["id"] for x in rows if not x.get("interrupted")}
    # A supervisor killed outright could not write its last line. Its own file
    # remains until the next start, which records this attempt before replacing it.
    for j in s.state["jobs"]:
        if j["status"] != "waiting":
            continue
        info = s.job_now(j["id"])
        if not info or info["live"]:
            continue
        if info["status"] in T.ENDED:
            # The result itself must wait for collection and verification.
            rows.append({"id": j["id"], "kind": "Test", "at": info.get("ended") or 0,
                         "state": "Awaiting collection", "result": "The test ended. Trio has yet to collect the result."})
        else:
            row = interruption(T, s, j, info)
            if not any(x.get("attempt") == row["attempt"] and x["id"] == row["id"] for x in rows):
                rows.append(row)
    return [*reversed(rows + [x | {"open": x["waits"]} for x in due(T, s, verified=verified)
                              if x["waits"] or x["kind"] == "Decision" or x["kind"] == "Test" and x["id"] not in have])]
