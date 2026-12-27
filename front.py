"""What the first page shows: a card for each mode, what is left of each plan, what happened last, and
this PC. Nothing is worked out here that another page works out too: it only chooses and shortens."""
import datetime as dt, time

NOW = {"propose": "new ideas", "critique": "the ideas are criticised", "reply": "answers to the critics", "rescore": "last scores",
       "work": "{lead} does the work", "audit": "the work is checked", "fix": "{lead} repairs the work",
       "sort": "{lead} sorts the known faults", "sortcheck": "the sorting is checked", "repair": "{lead} repairs known faults", "recheck": "the repairs are checked",
       "words": "the last result is put into plain words", "wordscheck": "the plain words are checked"}
UNIT = {"5-hour": "5 hours"}


def research(look, names, now=None):
    """The studies: what each one that works does now, what needs the person, and what is new."""
    now, w, here = now or time.time(), look["work"], [s for s in look["studies"] if not s.get("missing")]
    main, rows, by = w["main"] if w["how"] == "one" else None, [], {s["id"]: s for s in here}
    for s in here:
        t, tests = s["story"] or {}, [p for p in s["live"] if p.get("state") != "stuck"]
        if not s["working"] and not s["turn"]:
            continue
        says, end = "", None
        if s["turn"] and t.get("who"):
            says = NOW.get(t["phase"], "working").format(lead=names.get(t["lead"], "the lead"))
            says, end = f"{t['part']}: {says}" if t["part"] else says, (t["ends"] or {}).get("about")
        elif tests:
            p = tests[0]
            says, end = "Its experiment is running" + (f", {p['done']} of {p['total']} {p.get('unit', '')}".rstrip() if p.get("total") else ""), p.get("end")
        else:
            says = "Waits: " + (s["needs"][0]["short"] if s["needs"] else "it goes on by itself")
        rows.append({"name": s["name"], "color": s["color"], "star": s["id"] == main, "now": says,
                     "until": end if end and end > now else None, "at": s["id"], "go": ""})
    rows.sort(key=lambda r: not r["star"])
    after = next((by[i] for i in w["line"] if i in by and not by[i]["turn"] and (
        by[i]["queued"] or w["on"] and w["kinds"].get(i, "?") in ("", "short", "long", "busy"))), None)
    idle = "Nothing is running. " + (f"Next is {after['name']}." + (" " + why if (why := w["why"].get(after["id"])) else "") if after else
                                     "Nothing starts by itself until you start a study." if here else "Start with a new study.")
    n = len(rows)
    return {"says": f"{n} {'study' if n == 1 else 'studies'} working" if n else f"{len(here)} {'study' if len(here) == 1 else 'studies'}",
            "rows": rows, "idle": "" if n else idle, "at": "all", "new": {"text": "New study", "at": "all", "go": "new"},
            "needs": [{"who": s["name"], "text": x["short"], "at": s["id"], "go": x["go"],
                       "button": {"say": "Answer", "": "Open"}.get(x["go"], "Read and decide")} for s in here for x in s["needs"]],
            "latest": [{"when": e["at"], "who": s["name"], "text": e["text"], "at": s["id"], "go": ""} for s in here for e in s["events"]]}


def left(look, plans, names, credit=None):
    """What is left of each plan. Only the one that runs out first says for how many rounds it is enough."""
    fable, cost = any(s.get("fable") for s in look["studies"]), look["work"]["cost"]
    out = []
    for a in names:
        x = look["limits"][a]["now"] or {}
        rows = [{"name": UNIT.get(r["name"], r["name"].replace("Week, ", "Week, only ")), "left": round(r["left"]), "resets": r["resets"]}
                for r in x.get("rows") or [] if r["left"] is not None and (r["name"] in ("5-hour", "Week") or fable and "fable" in r["name"].lower())]
        out.append({"ai": a, "name": names[a], "plan": plans.get(a, ""), "keep": look["plan"]["keep"][a], "rows": rows,
                    "read": x.get("at"), "reading": look["limits"][a]["reading"],
                    "rounds": cost[0]["rounds"] if cost and cost[0]["ai"] == a else None})
        if a == "claude" and credit and (credit["on"] or credit["used"]):
            day = dt.date.fromisoformat(credit["expires"])
            used = "less than $0.01" if 0 < credit["used"] < .005 else f"${credit['used']:.2f}"
            out[-1]["credit"] = f"Claude credit: {used} of ${credit['limit']:g} used, until {day.day} {day:%B}"
    return out


def plan_name(text):
    """What a tool calls the plan, as a person would write it: max_5x becomes Max 5x."""
    text = " ".join(str(text or "").replace("_", " ").split())[:30]
    return text[:1].upper() + text[1:]
