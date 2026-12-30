"""Always cleans up one paused study, slowly, beside the ones that do research. Off unless the person wants it.

A paused study starts no rounds. Its known faults can still be repaired, because that changes nothing in its
question, its design or its results. The program that starts the rounds asks next_() what to do here, and only
when no round could use the place or waits for an AI. One study at a time, one pass at a time. The AI with most
of its week left repairs, the next one, of another company, checks. It never chooses a way to go on after a
round that did not pass: it only starts a fix that the person has already chosen. `T` is trio.py."""
import time

LEAST = 30  # percent of an AI's week, below which this does not use it. The person can change it.
AGAIN = 1800  # seconds until a study is tried again after an AI could not go on


def wanted(w):
    """What the person chose, from the plan: (on, the least that an AI must have left of its week)."""
    n = w.get("tidy_least", LEAST)
    return w.get("tidy") is True, n if isinstance(n, int) and not isinstance(n, bool) and 0 <= n <= 100 else LEAST


def week(T, ais, age=300):
    """{ai: percent of its week that is left}, only where that could be read."""
    out = {}
    for a, rows in T.readings(ais, age).items():
        left = next((r["left"] for r in rows if r["name"] == "Week" and r["left"] is not None), None)
        if left is not None:
            out[a] = left
    return out


def by_week(awake, left, least):
    return sorted((a for a in awake if left.get(a, -1) >= least), key=lambda a: -left[a])


def pair(T, s, age=300):
    """The AIs that may clean this study, the one with most of its week left first, and why there are not two."""
    least = wanted(T.work())[1]
    on = [a for a in T.AIS if not s.is_off(a)]
    left = week(T, on, age)
    good = by_week(s.awake(), left, least)
    if len(good) > 1:
        return good, ""
    low = [f"{T.NAMES[a]} has {left[a]:.0f}% of its week left" for a in on if a in left and left[a] < least]
    unread = [f"what {T.NAMES[a]} has left could not be read" for a in on if a not in left]
    rests = [f"{T.NAMES[a]} waits for its limit" for a in on if left.get(a, -1) >= least and a not in good]
    why = " and ".join(low + unread + rests) or "fewer than two AIs are switched on in this study"
    return good, f"{why[0].upper()}{why[1:]}" + (f", and this needs two with at least {least}%" if low else "") + "."


def fix_chosen(s):
    """Whether the person has chosen one more fix for its last round, and it has not begun yet."""
    c = s.choice_made()
    return bool(c and c["how"] == "fix" and not c["sent"] and c.get("by") != "night")


def left_to_do(T, s):
    """The faults and remarks that a pass could still work on, as one text to compare."""
    data = T.clean.read(s.meta)
    new, fix = T.clean.next_ones(s, data, None, True)
    return " ".join(sorted([f["id"] for f in new + fix] + ["?" + f["id"] for f in T.later.waiting(s, data)]))


def ready_again(T, s, data, was):
    """The queue and the scheduler must agree on when an unchanged list can resume."""
    if not was or was[0] != left_to_do(T, s):
        return True
    if was[2] != "cut":
        return False
    last = (data["runs"] or [{}])[-1]
    wake = s.state["rest"].get("gpt", 0)
    retry = wake if last.get("mode") and wake > last["t"] else was[1] + AGAIN
    return time.time() >= retry


def available(T, s, rows):
    """Current weeks above reserve, without refreshing limits or consuming wake files."""
    keep, now = T.plan()["keep"], time.time()
    left = {a: r["left"] for a, xs in rows.items() for r in xs
            if r["name"] == "Week" and r["left"] is not None and r["left"] > keep[a] and not r.get("old")
            and (not r["resets"] or r["resets"] > now)}
    for a in T.clean.low(T, list(left), rows):
        left.pop(a, None)
    awake = [a for a in T.AIS if not s.is_off(a) and a not in s.state.get("out", [])
             and (s.state["rest"].get(a, 0) <= now or (s.meta / f"wake-{a}").exists())]
    return awake, left


def preview(T, s, limits, digest):
    """What a pause or a switch could allow. Read saved limits only. In particular,
    awake() consumes wake files and the scheduler's readings can contact providers."""
    w, night, path = T.work(), T.night(), str(s.dir)
    tidy, least = wanted(w)
    alone = s.option("alone") is True
    if (not (night or w["on"]) or path not in w["order"] or T.reopened(s.dir)
            or (not tidy and (not alone or night and path not in night.get("clean", [])))):
        return {}
    small = tidy or bool(night and night.get("clean_small"))
    if s.busy() or T.clean.why_not(T, s, digest=digest, small=small):
        return {}
    data = T.clean.read(s.meta)
    status = T.read_json(T.home() / "night-now.json", {}) if T.locked(T.home() / "night.lock") else {}
    done = (status.get("idle") or {}).get("done", {})
    if not ready_again(T, s, data, done.get(path)):
        return {}
    pending = T.later.waiting(s, data)
    retry = pending and "retry" in data["pending"][pending[0]["id"]]
    last = (data["runs"] or [{}])[-1]
    resume = last.get("mode") == "alone" and last.get("why") in ("stop", "cut", "")
    prepare = alone and T.later.todo(s, data, small)
    if (pending or alone) and T.locked(T.home() / "repairs.lock"):
        return {}
    rows = limits.rows()
    awake, left = available(T, s, rows)

    def roles(on):
        good = by_week(on, left, least)
        if pending or alone:
            gpt = "gpt" in good
            others = [a for a in good if a != "gpt"]
            if pending and others and (gpt or len(others) > 1) and not (prepare and resume):
                if retry:
                    return "GPT tries the repair again" if gpt else ""
                return f"{T.NAMES[others[0]]} checks GPT’s repairs"
            if prepare and gpt:
                return "GPT prepares repairs for another AI to check"
        elif len(good) >= 2:
            if len(good) == 2:
                return f"{T.NAMES[good[0]]} repairs, {T.NAMES[good[1]]} checks"
            return f"{T.NAMES[good[0]]} repairs, {T.NAMES[good[1]]} and {T.NAMES[good[2]]} check"
        # A new plan may not have readings yet. Never guess which AI will have most left.
        if not rows:
            if pending and len(on) >= 2:
                if retry:
                    return "GPT tries the repair again" if "gpt" in on else ""
                return "another AI checks GPT’s repairs"
            if prepare and "gpt" in on:
                return "GPT prepares repairs for another AI to check"
            if not alone and not pending and len(on) >= 2:
                return "one AI repairs, another checks"
        return ""

    current = roles(awake)
    switches = {}
    if s.paused():
        for a in T.AIS:
            if s.is_off(a) and a not in s.state.get("out", []):
                if after := roles([x for x in T.AIS if x in awake or x == a]):
                    switches[a] = after
    # A possible start merits a warning before a switch, but only a known team belongs in the queue.
    return {"pause": current, "switch": switches, "ready": current if rows else ""}


def repair_wait(T, s, pending):
    """Explain a refused repair from saved readings only. Never wake an AI for a message."""
    rows, least, keep = T.Limits().rows(), wanted(T.work())[1], T.plan()["keep"]
    reasons = []
    for a in T.AIS if pending else ["gpt"]:
        name = T.NAMES[a]
        if s.is_off(a):
            continue
        left = next((r["left"] for r in rows.get(a, []) if r["name"] == "Week"), None)
        if left is None:
            reasons.append(f"{name}'s week could not be read.")
        elif left < least or left <= keep[a]:
            need = f"at least {least}%" if least > keep[a] else f"more than {keep[a]}%"
            reasons.append(f"{name} has {left:g}% of its week left and needs {need}.")
        elif low := T.too_low([a], rows):
            reasons.append(low[0]["text"] + ".")
        elif s.state["rest"].get(a, 0) > time.time():
            reasons.append(f"{name} waits for its limit to reset.")
    why = " ".join(reasons) or ("Another AI must be free to check GPT’s repairs." if pending else "GPT must be available to prepare repairs.")
    return f"{s.name} waits. {why} {s.credit_notice}".rstrip()


def next_(T, order, last, done, skip=(), only=False, beside=0):
    """What to do now: {"path", "do": "clean" or "fix"} or {"path": None}, with why it rests and which studies ask something.
    order: the paths of all studies. last: the one that it worked on. done: {path: [what was left when it ended, when]}."""
    asks, low, some = [], "", False
    for path in sorted(order, key=lambda p: p != last):
        try:
            s = T.Study(path)
        except (SystemExit, OSError, ValueError):
            continue
        if not s.paused() or T.reopened(s.dir) or s.busy() or path in skip or only and not T.later.enabled(s):
            continue
        n = T.night() if only else None
        if n and path not in n.get("clean", []):
            continue
        small = not only or bool(n and n.get("clean_small"))
        rec = s.last_record()
        if rec and not T.kept(rec) and not (s.meta / "open.json").exists():
            if only:
                continue
            if not fix_chosen(s):
                if not (c := s.choice_made()) or c["how"] == "pause":
                    asks.append(path)
                continue
            do = "fix"
        elif T.clean.why_not(T, s, small=small):
            continue
        else:
            do, data = "clean", T.clean.read(s.meta)
            if not ready_again(T, s, data, done.get(path)):
                continue
            pending = T.later.waiting(s, data)
            if T.later.enabled(s) or pending:
                if T.locked(T.home() / "repairs.lock"):
                    some, low = True, "Another repair is still running."
                    continue
                some = True
                retry = pending and "retry" in data["pending"][pending[0]["id"]]
                prepare = T.later.enabled(s) and T.later.todo(s, data, small)
                gpt = (prepare or retry) and T.later.gpt(T, s, beside)
                if (prepare and gpt) or (pending and (not retry or gpt) and T.later.checker(T, s, beside, True, quiet=True)):
                    return {"path": path, "do": do, "asks": asks, "why": "", "later": True, "small": small}
                low = low or repair_wait(T, s, pending)
                continue
        some = True
        ais, why = pair(T, s)
        if len(ais) > 1:
            return {"path": path, "do": do, "asks": asks, "why": ""}
        low = low or f"{s.name}: {why}"
    return {"path": None, "do": "", "asks": asks, "why": low if some else "No paused study is ready for another clean-up right now."}
