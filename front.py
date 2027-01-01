"""What the first page shows: a card for each mode, what is left of each plan, what happened last, and
this PC. Nothing is worked out here that another page works out too: it only chooses and shortens."""
import datetime as dt, time
import sidework

NOW = {"propose": "new ideas", "critique": "the ideas are criticised", "reply": "answers to the critics", "rescore": "last scores",
       "work": "{lead} does the work", "audit": "the work is checked", "fix": "{lead} repairs the work",
       "own": "Trio checks the work itself", "mend": "{lead} repairs what Trio found", "finish": "Trio saves the round",
       "sort": "{lead} sorts the known faults", "sortcheck": "the sorting is checked", "repair": "{lead} repairs known faults", "recheck": "the repairs are checked",
       "words": "the last result is put into plain words", "wordscheck": "the plain words are checked"}
UNIT = {"5-hour": "5 hours"}


def idle(here, w):
    """What keeps the next round from starting, in the order the studies get their turn."""
    here = [s for s in here if not s.get("ending")]
    if not here:
        return "Start with a new study."
    for s in here:  # an approved test can start even when rounds are paused
        if s.get("waiting_card"):
            return f"{s['name']}: {s['waiting_card']}"
    by = {s["id"]: s for s in here}
    then = "" if w["on"] else " Then press Start for automatic rounds."
    if all(s.get("paused") for s in here):
        if len(here) == 1:
            return here[0].get("now", "Nothing planned") + ". Press Allow new rounds to continue." + then
        return "No new rounds start until you press Allow new rounds in a study." + then
    line = [by[i] for i in w["line"] if i in by and not by[i].get("paused")]
    if w.get("how") == "one" and (main := by.get(w.get("main"))):
        if main.get("close"):
            return f"{main['name']} has finished. Choose another study or start a new one."
        if not w.get("others", True):
            if main.get("paused"):
                return f"Press Allow new rounds in {main['name']} or choose another study." + then
            line = [main]
    for s in line:
        if s.get("limit"):
            return s["limit"]
    for s in line:
        if s["needs"]:
            need = s["needs"][0]
            if need["go"] == "say" and not need.get("answered"):
                return f"Answer the question in {s['name']} to go on."
            if need["go"] == "goon" or need.get("approval"):
                return f"Open {s['name']} and choose how to go on."
            return f"{s['name']}: {need['short']}"
    for s in line:
        if s.get("waits"):
            return f"{s['name']}: {s['now']} {s['next']}".strip()
    if line and all(s.get("close") or s.get("ready") is False for s in line):
        for s in line:
            if not s.get("close"):
                return f"Write a question in the brief for {s['name']}."
        if paused := next((s for s in here if s.get("paused") and not s.get("close")), None):
            return f"Press Allow new rounds in {paused['name']} to continue." + then
        return "All stages are done. Start a new study to go on."
    if w["on"] or any(s["queued"] for s in line):
        for s in line:
            i = s["id"]
            if w.get("works", True) and (why := w["why"].get(i)):
                return (f"Next is {s['name']}. " if w["kinds"].get(i) == "" else f"{s['name']}: ") + why
        if w.get("works", True):
            return "The next round starts when a study is ready."
        return "Automatic starts have stopped. Press Start to try again."
    return "Rounds wait until you start a study. Press Start for automatic rounds."


def action(n):
    return not n.get("answered") and (n.get("go") or n.get("ask") or n.get("hand") or n.get("action"))


def needs(here):
    """Keep distinct questions separate. Status reports stay on the study page."""
    rows = [n | {"id": s["id"], "name": s["name"]} for s in here if not s.get("ending")
            for n in s["needs"] if action(n)]
    shared = [x for x in rows if x.get("shared")]
    if shared:
        rows = [x for x in rows if not x.get("shared")] + [shared[0] | {"name": "All studies"}]
    return sorted(rows, key=lambda x: not x.get("approval"))


def amount(p):
    if p.get("unit") == "percent":
        return f"{p['done']}%"
    return f"{p['done']} of {p['total']} {p.get('unit', '')}".rstrip()


def signal(story, experiment):
    """Report a measured count or a round's step markers. Steps are not equal units of time."""
    if experiment:
        done, total = experiment.get("done"), experiment.get("total")
        if isinstance(done, (int, float)) and isinstance(total, (int, float)) and 0 <= done <= total and total > 0:
            out = {"done": done, "total": total}
            share = experiment.get("share")
            if type(share) is int and 0 <= share <= 100 and experiment.get("unit") != "percent":
                out["share"] = share
            return out
    elif story:
        marks = [step["mark"] for step in story.get("steps", [])]
        if "now" in marks:
            return {"marks": marks, "step": marks.index("now") + 1}
    return None


def more(xs):
    return f", and {len(xs) - 1} more" if len(xs) > 1 else ""


def extra_row(xs, at, name, color, now):
    """Work beside the rounds, in the same shape as a round."""
    x = xs[0]
    return {"name": name, "color": color, "star": False, "now": f"{x['names']}: {sidework.says(x)}{more(xs)}",
            "until": x["until"] if x["until"] and x["until"] > now else None, "at": at, "paused": False, "go": "",
            "signal": {"done": x["done"], "total": x["total"]} if x["total"] else None, "active": True}


def format_needs(rows):
    return [{"who": x["name"], "text": x["short"], "at": x["id"], "go": x["go"],
             "approval": bool(x.get("approval")), "retry": x.get("retry"),
             **{k: x[k] for k in ("fault", "seen", "later", "files", "recommend") if k in x},
             "button": {"say": "Answer", "": "Open"}.get(x["go"], "Read and decide")} for x in rows]


def research(look, names, now=None):
    """The studies: what each one that works does now, what needs the person, and what is new."""
    now, w = now or time.time(), look["work"]
    here = [s for s in look["studies"] if not s.get("missing") and not s.get("ending")]
    main, rows, quiet = w["main"] if w["how"] == "one" else None, [], []
    for s in here:
        extra = s.get("beside") or []
        if extra and not (s["working"] or s["turn"]):
            rows.append(extra_row(extra, s["id"], s["name"], s["color"], now) | {"star": s["id"] == main, "paused": bool(s.get("paused"))})
            continue
        if (s.get("paused") or s["id"] == main) and not (s["working"] or s["turn"] or s.get("waiting_card")):
            quiet.append({"at": s["id"], "name": s["name"], "color": s["color"], "now": s["now"],
                          "star": s["id"] == main, "quiet": True, "paused": bool(s.get("paused"))})
            continue
        t, tests = s["story"] or {}, [p for p in s["live"] if p.get("state") != "stuck"]
        if not s["working"] and not s["turn"] and not s.get("waiting_card"):
            continue
        says, end, meter = "", None, None
        if s["turn"] and t.get("who"):
            meter = signal(t, None)
            says = NOW.get(t["phase"], "working").format(lead=names.get(t["lead"], "the lead"))
            says, end = f"{t['part']}: {says}" if t["part"] else says, (t["ends"] or {}).get("about")
            if t["part"].startswith("Clean-up with GPT alone"):
                says = t["now"]
        elif tests:
            p = tests[0]
            meter = signal(None, p)
            says, end = "Experiment" + (" · " + amount(p) if meter else " running"), p.get("end")
        elif s["live"]:  # only stuck experiments remain
            p = s["live"][0]
            far = amount(p) if p.get("total") else "No count yet"
            last = f" Last change at {dt.datetime.fromtimestamp(p['last']):%H:%M}." if p.get("last") else ""
            says = f"{far}.{last} Looks stuck, so there’s no end time yet."
        elif s["turn"] and t.get("phase") == "own":
            meter = signal(t, None)
            says = f"{t['part']}: Trio checks the work itself" if t.get("part") else "Trio checks the work itself"
            end = (t["ends"] or {}).get("about")
        elif s["turn"] and t.get("plain") and (meter := signal(t, None)):
            # A round can be between two calls. Name the step without claiming an AI is speaking.
            says = t["part"] + " · " + t["steps"][meter["step"] - 1]["label"]
            end = (t["ends"] or {}).get("about")
        else:
            says = t.get("limit") or s.get("waiting_card") or (s["needs"][0]["short"] if s["needs"] else
                    f"{s['now']} {s['next']}" if s.get("waits") else "Resumes automatically")
        if s.get("paused") and not s["turn"]:
            says = s["now"]
        if extra:
            says += f". Also: {sidework.says(extra[0])}{more(extra)}"
        rows.append({"name": s["name"], "color": s["color"], "star": s["id"] == main, "now": says,
                     "until": end if end and end > now else None, "at": s["id"], "paused": bool(s.get("paused")), "go": "Experiments" if s.get("waiting_card") else "",
                     "signal": meter, "active": bool(meter or s["turn"] and t.get("who") or tests or extra)})
    n = sum(r["active"] for r in rows)
    rows.sort(key=lambda r: not r["star"])
    beside = look.get("beside") or {"live": [], "unknown": []}
    known = {s["id"] for s in here}
    for key in dict.fromkeys(x["key"] for x in beside["live"] if x["key"] not in known):
        xs = [x for x in beside["live"] if x["key"] == key]
        rows.append(extra_row(xs, "all", xs[0]["name"], 0, now) | {"other": True})
    for x in beside["unknown"]:
        rows.append({"name": "Something is running that Trio doesn’t know", "color": 0, "star": False, "now": x["names"] + (f", started by {x['by']}" if x["by"] else ""),
                     "until": None, "at": "all", "paused": False, "go": "", "signal": None, "active": True, "other": True})
    return {"says": f"{n} {'study' if n == 1 else 'studies'} working" if n else f"{len(here)} {'study' if len(here) == 1 else 'studies'}",
            "no_main": w["how"] == "one" and not main,
            "rows": rows, "quiet": quiet, "idle": "" if rows else "Nothing is running. " + (look.get("idle") or idle(here, w)), "at": "all", "new": {"text": "New study", "at": "all", "go": "new"},
            "needs": format_needs(needs(here)),
            "latest": [{"when": e["at"], "who": s["name"], "text": e["text"], "at": s["id"], "go": ""} for s in here for e in s["events"]]}


def left(look, plans, names, credit=None, saved=None):
    """What is left of each plan. Only the one that runs out first says for how many rounds it is enough."""
    fable = any(s.get("fable") for s in look.get("studies", ()))
    cost = (look.get("work") or {}).get("cost") or []
    out = []
    for a in names:
        x = look["limits"][a]["now"] or {}
        rows, previous = [], []
        old = (saved or {}).get(a, {})
        current = [r for r in x.get("rows") or [] if r["left"] is not None]
        missing = [r | {"old": True} for r in old.get("rows") or []
                   if not any(row["name"] == r["name"] for row in current)]
        for r in current + missing:
            name = r["name"]
            if r["left"] is None or not (name in ("5-hour", "Week") or fable and "fable" in name.lower()):
                continue
            reset = r.get("resets") or r.get("renewal")
            read = x.get("windows", {}).get(name) or (None if r.get("old") else x.get("at"))
            read = read or old.get("windows", {}).get(name) or old.get("at") or x.get("at")
            item = {"name": UNIT.get(name, name.replace("Week, ", "Week, only ")), "left": round(r["left"]),
                    "read": read, "resets": None if type(reset) in (int, float) and reset <= time.time() else reset}
            if x.get("failed") or r.get("old") or type(r.get("resets")) in (int, float) and 0 < r["resets"] <= time.time():
                previous.append(item)
            else:
                rows.append(item | {"low": r["left"] <= 1})
        out.append({"ai": a, "renewed": look.get("renewed", {}).get(a), "name": names[a], "plan": plans.get(a, ""), "keep": look["plan"]["keep"][a], "rows": rows,
                    "usual": look["plan"]["usual"][a], "until": look["plan"]["until"],
                    "exceptions": [e for e in look["plan"]["exceptions"] if e["ai"] == a],
                    "read": x.get("at"), "reading": look["limits"][a]["reading"], "warning": x.get("warning"),
                    "previous": previous, "rounds": cost[0]["rounds"] if not x.get("failed") and cost and cost[0]["ai"] == a else None})
        if a == "claude" and credit and (credit["on"] or credit["used"]):
            day = dt.date.fromisoformat(credit["expires"])
            used = "less than $0.01" if 0 < credit["used"] < .005 else f"${credit['used']:.2f}"
            out[-1]["credit"] = f"Claude credit: {used} of ${credit['limit']:g} used, until {day.day} {day:%B}"
    return out


def plan_name(text):
    """What a tool calls the plan, as a person would write it: max_5x becomes Max 5x."""
    text = " ".join(str(text or "").replace("_", " ").split())[:30]
    return text[:1].upper() + text[1:]
