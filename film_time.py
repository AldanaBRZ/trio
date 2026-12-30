"""Film-loop estimates and budgets, in seconds of wall time including waits."""
import math
from statistics import median

import draft
import loop
from makers import MAKERS, scenes

SCENE = 360  # first estimate for writing a scene, in seconds


def end(d):
    return d.get("base_time", 0) + 60 * d["limits"]["minutes"]


def planning(d):
    n = len(loop.team(d))
    if d.get("routing"):
        return 60 * (n - len(d["routing"]["votes"]))
    if d["step"] > 3 or d.get("settled"):
        return 0
    # The first full debate and shot list took 18 minutes, the tool table one.
    total = 0
    for phases, count, typical in ((loop.DEBATE + ("decide",), 4*n+1, 1080), (loop.TOOLS, n+1, 60)):
        if d["cut"] and "decide" in phases:
            continue
        done = [r for r in d["requests"] if r["phase"] in phases and r["state"] == "done"]
        samples = [r["finished"] - r["started"] for r in done if r.get("finished", 0) > r.get("started", 0)]
        total += max(0, count - len(done)) * (median(samples) if samples else typical/count)
    return total


def review(d, phases, default):
    samples = [r["finished"] - r["started"] for r in d["requests"]
               if r["phase"] in phases and r["state"] == "done" and r.get("finished", 0) > r.get("started", 0)]
    return min(120, median(samples)) if samples else default


def plan_request(d):
    """Leave a plausible turn, even before the first timing is available."""
    return max(15, review(d, loop.DEBATE + ("decide",) + loop.TOOLS, 15))


def scene_times(d):
    return [o["took"] for o in d.get("orders", []) if o["makes"] == "scene" and o["state"] == "done" and o.get("took")]


def making(d, times, skip=(), remakes=0):
    """Count serial renders, one first scene and waves of up to three later writers."""
    orders = d.get("orders", [])
    samples = scene_times(d)
    scene = median(samples) if samples else SCENE
    compare = review(d, ("compare",), 40)
    writers, costs = {}, []
    for k, p in d["pieces"].items():
        if k in skip or p.get("state") in ("kept", "needs") or p.get("blocked"):
            continue
        row = d["table"].get(k, {})
        if p.get("state") == "checking" or k in d.get("provided", {}):
            costs.append(compare)
            continue
        if row.get("runs") == "hand":
            continue
        tool = row.get("tool")
        if not tool:
            # A rough local draft until the team has picked tools.
            tool = {"picture": "blender-picture", "clip": "blender-clip", "moving": "remotion-clip"}.get(p["kind"])
        m = MAKERS.get(tool)
        if tool in scenes.KEYS:
            if not loop.scene_for(d, k):
                writers.setdefault(p["shot"], set()).add(m.TOOL if p["kind"] != "moving" else "moving")
            cost = times[tool] * scenes.share(m.MAKES, p["seconds"])
        elif m and m.RUNS == "pc":
            cost = times[m.TOOL] + draft.cost(p["kind"], p["seconds"], times)
            if p["kind"] == "voice":
                cost += times["whisper"] + times["words"]
        else:
            cost = next((o["took"] for o in reversed(orders) if o["maker"] == tool and o.get("took")
                         and o["state"] == "done"), row.get("seconds", 120))
        costs.append(cost + compare)
    first = len(writers.pop(1, ()))
    count = sum(map(len, writers.values()))
    waves = first + max(math.ceil(count / max(1, len(loop.team(d)))), max(map(len, writers.values()), default=0))
    # Reserve one piece per extra try, including a rewrite for a scene.
    retry = max(costs, default=0) + (scene if waves else 0)
    return sum(costs) + waves * scene + remakes * retry


def costs(d, measured):
    times = draft.TIMES | {"blender-picture": 17} | measured
    n = len((d.get("cut") or d["brief"].get("reference", {})).get("shots", [])) or 1
    return times, times["join"] * n, 2 * len(loop.team(d)) * review(d, ("watch", "vote"), 40)


def estimate(d, measured):
    """Range for one pass of the outstanding work, without optional retries or waits."""
    if d["status"] in ("done", "your turn"):
        return [0, 0]
    if not d["pieces"] and not d.get("routing"):
        shots = d["brief"].get("reference", {}).get("shots", [])
        if not any(s[f] for s in shots for f in ("shot", "voice", "fx")):
            seconds = d["brief"]["seconds"]
            n = min(40, math.ceil(seconds / 5))
            shots = [dict(seconds=seconds / n, shot="", voice="", fx="") for _ in range(n)]
        d = dict(d, cut={"shots": [dict(s, id="") for s in shots], "music": ""})
        d["pieces"] = loop.pieces(d, {})
        plan = 1140 if not d["requests"] else planning(dict(d, cut=None))
    else:
        plan = planning(d)
    times, join, watch = costs(d, measured)
    if d["step"] == 5 and not loop.unfinished(d):
        w = d["watches"][-1]
        join = 0
        watch = sum(len(set(loop.team(d)) - set(w[x])) for x in ("watch", "vote")) * review(d, ("watch", "vote"), 40)
    return draft.between(plan + making(d, times) + join + watch, [])


def budget(d, measured):
    """Deadlines use cumulative film time. A restart must not move them forward."""
    _, join, watch = costs(d, measured)
    left = max(0, end(d) - d["elapsed"])
    cut = min(left / 3, max(15, 2 * join))
    check = min(left / 5, max(15, watch))
    return dict(plan=d["elapsed"] + min(left * .5, max(60, planning(d) * 1.25)),
                pieces=end(d) - cut - check, cut=cut, review=check)


def needs_fit(d):
    """Revisit deferred pieces once the first scene has a real writing time."""
    pace = d["pace"]
    return "skip" not in pace or (not pace.get("timed_scene")
                                  and any(not d["pieces"][k].get("take") for k in pace["skip"])
                                  and bool(scene_times(d)))


def fit(d, measured):
    """Keep the original list and all takes. Only defer work for this allowance."""
    pace = d["pace"]
    times, _, _ = costs(d, measured)
    room = pace["pieces"] - d["elapsed"]
    skip = pace["skip"] = {}
    pace["timed_scene"] = bool(scene_times(d))
    def fits():
        return making(d, times, skip, pace["remakes"]) <= room

    for n in range(min(2, d["max_remakes"]), -1, -1):
        pace["remakes"] = n
        if fits():
            return
    for k, p in reversed(d["pieces"].items()):
        if p["kind"] == "clip" and p["state"] == "todo" and not p.get("take") and d["table"][k]["runs"] == "pc":
            picture = f'{p["shot"]}-picture'
            if d["pieces"][picture].get("take") or d["table"][picture]["runs"] != "hand":
                skip[k] = "Use a slow move."
                if fits():
                    return
    for i in range(len(d["cut"]["shots"]), 1, -1):
        for k, p in d["pieces"].items():
            if p["shot"] == i and p["state"] == "todo" and not p.get("take"):
                skip[k] = "Left for later."
        if fits():
            return
    # Even a single picture is useful. Leave room to put it on screen.
    for k, p in d["pieces"].items():
        if p["state"] == "todo" and p["kind"] not in loop.VISUAL:
            skip[k] = "Left for later."
