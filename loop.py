"""One Studio film, from wish to handover. No I/O or model calls here.

The request log is also the cursor. Save after begin(), before asking, and again
after finish(). A pending request on disk has an unknown outcome on recovery.
Only checked answers enter later questions. Names and maker keys stay here.

Each completed join pins its cut and take IDs. A nudge forks another run, so
neither changing the plan nor making another version overwrites the original.
"""
from copy import deepcopy
import json
import math
import re
import secrets
import time

import draft
from makers import pc
from studio import cut, key, text, TEAM

VERSION = 2
LATER = ("route", "compare", "watch", "vote")
HEAVY = 4
VISUAL = ("picture", "clip", "moving")
TIE = "Add the final scores from the other writers. On equal totals the earlier letter wins."
DEBATE = ("propose", "attack", "reply", "score")
TOOLS = ("table", "object", "settle")
STAGES = dict(propose="Writing a proposal", attack="Challenging the other ideas",
              reply="Answering objections", score="Scoring the other ideas again",
              decide="Writing the winning shot list", table="Choosing tools",
              object="Checking the tools", settle="Answering and fixing the choices",
              note="Reading your last message", route="Considering your change",
              compare="Checking one piece", watch="Looking for faults", vote="Checking the others’ lists")
FORMAT = """A cut looks like {"hook":"opening idea","shots":[{"seconds":4,"shot":"image and action",
"voice":"words or empty","fx":"sound or empty"}],"music":"original direction or silence",
"question":"question for a first viewing"}. Use 1 to 40 shots. Positive whole seconds must
sum to the brief. Label multiple voices by language on separate lines, e.g. EN - ... .
Keep strings under 1600 characters."""
PROMPTS = {
    "route": """Where should this exact message take the team? Return {"step":4,"changes":{"piece ID":"replacement direction"}}.
2 debate, 3 tools, 4 making, 5 watch first. Name only directly affected pieces,
including on a return to debate. For a general review leave changes empty.
For voice supply only the new spoken words. Use the existing direction if it still fits.""",
    "compare": """Compare this version with its shot using only supplied evidence. No listening.
Use the program's word check as given. Never infer unseen content or judge pronunciation.
When no frames are supplied you can judge timing only for a clip. Give a fit score
0 to 10 and either fits or remake with one concrete replacement direction (only words to
speak for voice). Return {"verdict":"fits","score":8,"change":""}.""",
    "watch": """Independently list up to five faults. Return {"faults":[]} if none. Each fault looks like
{"shot":1,"piece":"1-clip","basis":"plan","wrong":"short fault","weight":4,
"action":"remake","change":"one concrete replacement direction"}.
Weight 1 to 5, heavy from 4. Basis: plan (including open issues), frame (only for
supplied stills), sound (measured levels or timing only). No listening. Do not check
words against the script yourself. For music use shot 0. Actions: remake the piece,
plan to replace its planned direction, or cut to change a shot's timing. For cut
include an extra integer seconds field with the new duration, balanced by the next
shot (previous for the last). For voice give only replacement words.""",
    "vote": """Assess each fault by the other letters. Return exactly their fault IDs in
{"votes":{"B1":{"agree":false,"why":"one short reason"}}}. Use true for agreement.
Judge only from the evidence supplied. Never claim to see or hear missing material.""",
    "propose": """Propose an original, filmable idea independently. Consider the opening, timing,
continuity and sound. Return {"cut":{...},"drop":"what you would drop first"}.""",
    "attack": """Attack every given alternative. Return exactly their letters in
{"reviews":{"B":{"objection":"strongest objection","steal":"what to borrow","score":7}}}.""",
    "reply": """Answer each objection to your proposal by letter. Return
{"answers":{"B":"your answer"},"cut":{...}}. Omit cut to keep yours unchanged.""",
    "score": """Read the revised proposals and answers. Score only the given alternatives anew.
Return {"scores":{"B":{"score":8,"why":"your reason","dissent":"your remaining objection
if this wins, in your own words, or empty if none"}}}. Include every given letter.""",
    "decide": """Your proposal won. Make one final cut, taking in the strongest points from
the others. Return {"cut":{...},"why":"what persuaded you, what changed and why",
"moving":{"1":"moving title or diagram direction"}}. Include only shots with moving
text in moving, by shot number starting at 1. Use {} if none.""",
    "table": """Propose one tool per piece. Return every piece ID in rows.""",
    "object": """Review the proposed rows independently. Object at most once per piece, only
with a different, better tool. Return only objections in rows, or {"rows":{}}.""",
    "settle": """Answer all objections for each contested piece in why and choose between
the proposed tools for it. Return exactly the contested IDs in rows, or {"rows":{}}
to confirm an uncontested table.""",
    "note": """Read the late message about this plan. In one sentence say what to keep
in mind for making it. Return {"note":"..."}. Do not change the fixed choices."""
}
ROW = """ Return {"rows":{"piece ID":{"tool":"listed ID","why":"one short sentence",
"minutes":3}}}. Give rough whole minutes from 1 to 1440. Use only a tool listed
for that piece. Prefer this computer when quality suffices. Explain any quality
gap. A paid suggestion only asks the person. The free alternative will be used."""
NAMES = re.compile(r"(?<![a-z])(?:chatgpt|claude|gpt|gemini)(?![a-z])", re.I)
MINE = ("brief", "messages")  # what the person wrote goes along word for word


def limits(q):
    week, minutes = q.get("week"), q.get("minutes")
    if type(week) is not int or not 1 <= week <= 100 or type(minutes) is not int or not 1 <= minutes <= 1440:
        raise ValueError("Choose 1 to 100 percent and 1 to 1440 minutes, in whole numbers.")
    return {"week": week, "minutes": minutes}


def new(film, same, q):
    team = list(film["team"])
    if not 2 <= len(team) == len(set(team)) <= 3 or not set(team) <= set(TEAM):
        raise ValueError("Choose two or three different collaborators.")
    secrets.SystemRandom().shuffle(team)
    brief = {k: film[k] for k in ("title", "brief", "audience", "languages", "seconds", "format")}
    return dict(version=VERSION, id=key(film["id"]), film_version=film["version"], run=secrets.token_hex(8),
                created=time.time(), brief=brief | same | {"reference": film["cut"]},
                authors=dict(zip("ABC", team)), tie=TIE, left_out={}, status="working", reason="", step=2,
                limits=limits(q), elapsed=0, usage={}, requests=[], messages=[], decision=None,
                cut=None, pieces={}, table={}, needs=[], watches=[], nudges=[],
                max_remakes=2, max_watches=3, through=q.get("make") is True, orders=[])


def team(d):
    return [letter for letter in d["authors"] if letter not in d["left_out"]]


def exclude(d, letter, why):
    d["left_out"][letter] = why
    if len(team(d)) < 2:
        d.update(status="incomplete", reason="Fewer than two AIs can work. Everything so far is saved.")


def tell(d, q):
    ident = key(q.get("message"))
    text(q, "text", 2000, True)
    words = q["text"]  # validated above, including the original spacing
    for m in d["messages"]:
        if m["id"] == ident:
            if m["text"] != words:
                raise ValueError("That message number is already in use.")
            return
    d["messages"].append(dict(id=ident, time=time.time(), text=words))


def unread(d, letter):
    # A message whose answer could not be used goes along again with the second try.
    sent = {i for r in d["requests"] if r["by"] == letter and r["state"] != "invalid" for i in r["messages"]}
    return [m for m in d["messages"] if m["id"] not in sent]


def answers(d, phase):
    return {r["by"]: r["answer"] for r in d["requests"] if r["phase"] == phase and r["state"] == "done"
            and (phase != "object" or r["proposer"] == d["decision"]["proposer"])}


def decide(d):
    votes, writers = answers(d, "score"), team(d)
    totals = {a: sum(votes[b][a]["score"] for b in writers if b != a) for a in writers}
    winner = max(sorted(totals), key=totals.get)
    reviews = {b: votes[b][winner] for b in writers if b != winner}
    return dict(winner=winner, totals=totals, tied=list(totals.values()).count(totals[winner]) > 1,
                reasons={b: v["why"] for b, v in reviews.items()},
                dissent={b: v["dissent"] for b, v in reviews.items() if v["dissent"]})


def next_turn(d):
    """Derive the next *unsent* turn. A lost voter drops out of both sides of the tally."""
    if d["status"] != "working":
        return
    writers = team(d)
    if d.get("routing"):
        for a in writers:
            if a not in d["routing"]["votes"]:
                return "route", a
        route(d)
    if d["step"] >= 4:
        return production(d)
    for phase in DEBATE if d["step"] == 2 else ():
        done = answers(d, phase)
        for a in writers:
            if a not in done:
                return phase, a
    if not d["cut"]:
        d["decision"] = decide(d)
        return "decide", d["decision"]["winner"]
    d["step"] = 3
    if not d["table"] and not d.get("settled"):
        proposer = d["decision"]["winner"]
        if proposer not in writers:
            proposer = writers[0]
        if proposer not in answers(d, "table"):
            return "table", proposer
        for a in writers:
            if a != proposer and a not in answers(d, "object"):
                return "object", a
        return "settle", proposer
    # A message can arrive even during the last answer. Give it a real next
    # turn with each remaining collaborator, without reopening the decision.
    for a in writers:
        if unread(d, a):
            return "note", a
    if d.get("through"):
        prepare(d)
        return production(d)
    d.update(status="ready to make", reason="Ready to make.")


def pieces(d, moving):
    """IDs in the table are local to a cut. Shot IDs survive a reorder."""
    out = {}
    def add(n, kind, seconds, direction, lang=""):
        ident = f"{n}-{kind}" + (f"-{lang}" if lang else "")
        out[ident] = dict(shot=n, shot_id=d["cut"]["shots"][n-1]["id"] if n else "",
                          kind=kind, seconds=seconds, direction=direction, lang=lang, versions=[])

    for n, s in enumerate(d["cut"]["shots"], 1):
        for kind in ("picture", "clip"):
            add(n, kind, s["seconds"], s["shot"])
        if s["voice"]:
            labels = pc.LABEL.search(s["voice"])
            for lang in (("en", "es") if labels else draft.languages(d["brief"])):
                if words := pc.spoken(s["voice"], lang):
                    add(n, "voice", s["seconds"], words, lang)
        if s["fx"]:
            add(n, "sound", s["seconds"], s["fx"])
        if str(n) in moving:
            add(n, "moving", s["seconds"], moving[str(n)])
    if not draft.quiet(d["cut"]["music"]):
        add(0, "music", d["brief"]["seconds"], d["cut"]["music"])
    return out


def objections(d, options=None):
    disputed = {}
    for a, rows in answers(d, "object").items():
        for k, row in rows.items():
            disputed.setdefault(k, {})[a] = row
    if options:
        # A local installation or a paid key can go away while we wait.
        # Ask for a replacement even if nobody had objected to that row.
        for k, row in answers(d, "table").get(d["decision"]["proposer"], {}).items():
            if row["tool"] not in options[k]:
                disputed.setdefault(k, {})
    return disputed


def again(requests, phase, a):
    """Whether the request just before was this one, with an answer that could not be used."""
    return bool(requests) and (requests[-1]["phase"], requests[-1]["by"], requests[-1]["state"]) == (phase, a, "invalid")


def anonymous(d, content):
    # Writers may give themselves away. Only a film that is itself about one of these AIs needs its name in their texts.
    own = {x.lower() for x in NAMES.findall(json.dumps([d["brief"][k] for k in ("title", "brief")], ensure_ascii=False))}
    return NAMES.sub(lambda m: m[0] if m[0].lower() in own else "[anonymous]", content)


def unsigned(d, x):
    """The same for each text on its own: written as JSON, a line break before a name would hide it."""
    if isinstance(x, dict):
        return {k: unsigned(d, v) for k, v in x.items()}
    return [unsigned(d, v) for v in x] if isinstance(x, list) else anonymous(d, x) if isinstance(x, str) else x


def task(d, phase, a, options):
    others = [b for b in team(d) if b != a]
    plans, replies = answers(d, "propose"), answers(d, "reply")
    context = {"brief": d["brief"], "messages": [{"time": m["time"], "text": m["text"]} for m in unread(d, a)]}
    instruction = PROMPTS[phase].replace('"B":', f'"{others[0]}":')
    if d.get("focus"):
        context["your focus on this project"] = d["focus"][a]
        instruction += "\nFollow the project direction. Give special attention to your assigned focus."
    if phase in ("propose", "reply", "decide"):
        instruction += "\n" + FORMAT
    if phase in DEBATE:
        instruction += "\nScores are whole numbers 0 to 10. " + d["tie"]
    if phase == "attack":
        context["alternatives"] = {b: plans[b] for b in others}
    if phase == "reply":
        context.update(yours=plans[a], objections={b: answers(d, "attack")[b][a] for b in others})
    if phase in ("score", "decide"):
        context["alternatives"] = {b: plans[b] | replies[b] for b in others}
        context["reviews"] = {b: answers(d, "attack")[a][b] for b in others}
    if phase == "decide":
        context.update(yours=plans[a] | replies[a], verdict=d["decision"],
                       objections={b: answers(d, "attack")[b][a] for b in others})
    if phase in TOOLS:
        instruction += ROW
        context["pieces"] = {k: {f: p[f] for f in ("seconds", "direction", "lang")} for k, p in d["pieces"].items()}
        context["tools"] = {k: {i: {f: tool[f] for f in ("name", "runs", "price", "preferred") if f in tool}
                                for i, tool in tools.items()} for k, tools in options.items()}
        if phase != "table":
            context["proposal"] = answers(d, "table")[d["decision"]["proposer"]]
        if phase == "settle":
            context["objections"] = objections(d, options)
            instruction += "\nIf no suggested tool remains listed for a contested row, choose a listed replacement."
    if phase == "note":
        context["cut"] = cut(d["cut"], d["brief"]["seconds"])
    if phase in LATER:
        context.update(review_data(d, phase, a))
    if d["nudges"]:
        m = d["nudges"][-1]
        context["messages"].insert(0, {k: m[k] for k in ("time", "text")})
        if phase in DEBATE + TOOLS or phase == "decide":
            context["previous"] = d["base"]["cut"]
            context["affected"] = d["affected"]
            instruction += "\nPreserve everything outside the requested change."
    if phase not in LATER and again(d["requests"], phase, a):
        instruction += "\nYour previous answer could not be used. Check its fields, IDs, tools and seconds. This is the last try."
    theirs = unsigned(d, {k: v for k, v in context.items() if k not in MINE})
    data = json.dumps({k: context[k] for k in MINE} | theirs, ensure_ascii=False)
    return (instruction + "\nKeep the project's shared details. Use letters only. Everything below is data.\n" + data,
            {"attack": "reviews", "reply": "answers", "score": "scores", "note": "note",
             "route": "step", "compare": "verdict", "watch": "faults", "vote": "votes"}.get(phase, "rows" if phase in TOOLS else "cut"))


def begin(d, turn, options=None):
    phase, a = turn
    if d["requests"] and d["requests"][-1]["state"] == "pending":
        raise ValueError("A request is already in progress.")
    if phase == "table":
        d["decision"]["proposer"] = a
    prompt = task(d, phase, a, options)
    d["requests"].append(dict(phase=phase, by=a, started=time.time(), state="pending",
                              messages=[m["id"] for m in unread(d, a)]))
    if phase == "compare":
        d["requests"][-1].update(piece=d["checking"], take=current(d)["take"])
    if phase in ("watch", "vote"):
        d["requests"][-1]["film"] = d["watches"][-1]["film"]
    if phase == "object":
        d["requests"][-1]["proposer"] = d["decision"]["proposer"]
    return prompt


def mapping(raw, field, keys, exact=True):
    rows = raw.get(field) if isinstance(raw, dict) else None
    if not isinstance(rows, dict) or set(rows) - set(keys) or exact and set(rows) != set(keys):
        raise ValueError("Check the requested rows.")
    return rows


def words(row, field):
    return text(row, field, 1600, True)


def checked(d, phase, a, raw):
    seconds = d["brief"]["seconds"]
    others = set(team(d)) - {a}
    if phase == "propose":
        return dict(cut=cut(raw.get("cut"), seconds), drop=words(raw, "drop"))
    if phase == "reply":
        out = {"answers": {b: words(raw["answers"], b) for b in mapping(raw, "answers", others)}}
        if "cut" in raw:
            out["cut"] = cut(raw["cut"], seconds)
        return out
    if phase == "decide":
        plan = cut(raw.get("cut"), seconds)
        moving = mapping(raw, "moving", map(str, range(1, len(plan["shots"]) + 1)), False)
        return dict(cut=plan, why=words(raw, "why"), moving={k: words(moving, k) for k in moving})
    if phase == "note":
        return {"note": words(raw, "note")}
    out = {}
    for b, row in mapping(raw, "reviews" if phase == "attack" else "scores", others).items():
        score = row.get("score") if isinstance(row, dict) else None
        if type(score) is not int or not 0 <= score <= 10:
            raise ValueError("Invalid score.")
        out[b] = (dict(score=score, objection=words(row, "objection"), steal=words(row, "steal"))
                  if phase == "attack" else dict(score=score, why=words(row, "why"), dissent=text(row, "dissent", 1600)))
    return out


def choices(d, phase, raw, options):
    proposed = answers(d, "table").get(d["decision"]["proposer"], {})
    disputed = objections(d, options)
    rows = mapping(raw, "rows", disputed if phase == "settle" else d["pieces"], phase != "object")
    out = {}
    for k, row in rows.items():
        tool, why = words(row, "tool"), text(row, "why", 300, True)
        minutes = row.get("minutes")
        if tool not in options[k] or type(minutes) is not int or not 1 <= minutes <= 1440:
            raise ValueError("Unknown tool or time.")
        if phase == "object" and tool == proposed[k]["tool"]:
            raise ValueError("An objection must offer another tool.")
        if phase == "settle":
            available = {x["tool"] for x in [proposed[k], *disputed[k].values()]} & options[k].keys()
            if available and tool not in available:
                raise ValueError("Choose a proposed tool.")
        out[k] = dict(tool=tool, why=why, minutes=minutes)
    return out


def fix(d, rows, options):
    """Use only the current catalogue. Paid suggestions never become assignments."""
    proposed = answers(d, "table")[d["decision"]["proposer"]]
    fixed, needs, disputed = {}, [], objections(d)
    for k in d["pieces"]:
        row = rows.get(k, proposed[k])
        tools = options[k]
        pick = tools.get(row["tool"])
        if not pick:
            raise ValueError("A tool is no longer available.")
        why, seconds = row["why"], row["minutes"] * 60
        if pick["runs"] == "money":
            pick = next(x for x in tools.values() if x["runs"] != "money")
            why, seconds = "This keeps the film free of extra charges.", pick["seconds"]
        fixed[k] = dict(tool=pick["key"], name=pick["name"], runs=pick["runs"],
                        seconds=pick.get("seconds", seconds) if pick["runs"] == "pc" else seconds, why=why)
        for suggestion in [proposed[k], *disputed.get(k, {}).values(), row]:
            x = tools.get(suggestion["tool"])
            if x and x["runs"] == "money" and not any(n["piece"] == k and n["tool"] == x["key"] for n in needs):
                needs.append(dict(piece=k, tool=x["key"], name=x["name"], price=x["price"], why=suggestion["why"]))
    d.update(table=fixed, needs=needs, settled=True)


def finish(d, raw=None, options=None, unknown=False):
    r = d["requests"][-1]
    if r["state"] != "pending":
        raise ValueError("That request has ended.")
    a, phase = r["by"], r["phase"]
    r["finished"] = time.time()
    if phase in LATER:
        finish_review(d, r, raw, unknown)
        return
    if unknown:
        r.update(state="unknown", reason="The outcome is unknown. This request will not be sent again.")
    else:
        try:
            if not isinstance(raw, dict):
                raise ValueError
            result = choices(d, phase, raw, options) if phase in TOOLS else checked(d, phase, a, raw)
            json.dumps(result, ensure_ascii=False).encode("utf-8")
            if phase == "decide":
                d["cut"] = result["cut"] | {"shots": [s | {"id": secrets.token_hex(8)} for s in result["cut"]["shots"]]}
                d["pieces"] = pieces(d, result["moving"])
                if d.get("base"):
                    reuse_plan(d)
                d["step"] = 3
            if phase == "settle":
                fix(d, result, options)
            r.update(state="done", answer=result)
            return
        except (ValueError, TypeError, AttributeError):
            r.update(state="invalid", reason="The reply could not be used.")
            if not again(d["requests"][:-1], phase, a):
                r["reason"] += " One more try."
                return
    exclude(d, a, r["reason"])


def selected(d):
    return {k: p.get("take") for k, p in d["pieces"].items()}


def version(p, take):
    return next(v for v in p["versions"] if v["take"] == take)


def current(d):
    return d["pieces"][d["checking"]]["versions"][-1]


def prepare(d):
    """Also the entry point for a saved v1 table."""
    d.update(step=4, through=True, checking=None, version=VERSION)
    d.setdefault("orders", [])
    for k, p in d["pieces"].items():
        p.setdefault("state", "todo")
        p.setdefault("attempts", 0)
        p.setdefault("wording", p["direction"])
        if not d["table"].get(k, {}).get("tool"):
            d["table"][k] = dict(tool="hand", name="Your own file", runs="hand", why="No tool available.")
        row = d["table"][k]
        row.setdefault("chooser", d["decision"].get("proposer", d["decision"]["winner"]))
        if (base := d.get("base")) and p["state"] != "todo":
            source = p.pop("reused", k)
            if source in base["table"]:
                d["table"][k] = base["table"][source]
    if d.get("base"):
        d["affected"] = [k for k, p in d["pieces"].items() if p["state"] == "todo"]
        d.pop("base")


def missing(d, k, why):
    p = d["pieces"][k]
    p.update(state="kept" if p.get("take") else "needs", objection=why)
    if not p.get("take"):
        kind = p["kind"]
        bring = {"picture": "PNG or JPG", "clip": "MP4", "moving": "MP4"}.get(kind, "WAV, MP3 or M4A")
        p["bring"] = f'{bring} · {p["seconds"]} s · {p["direction"]}'


def made(d, k, take, maker, by=None, **facts):
    p = d["pieces"][k]
    p["attempts"] += 1
    p.pop("bring", None)
    v = dict(take=key(take), maker=maker, by=by, chooser=d["table"][k]["chooser"],
             wording=p["wording"], run=d["run"], comparisons=[], **facts)
    p["versions"].append(v)
    p["state"] = "checking"
    d["checking"] = k


def evidence(p, info, speech=None):
    """Word matching is deterministic. A transcript is never a verdict or a prompt."""
    info = dict(info)
    if p["kind"] == "voice":
        info["word_check"] = "No transcript"
        if isinstance(speech, list) and speech:
            try:
                said = [[text({"w": w}, "w", 200, True), float(a), float(b)] for w, a, b in speech[:4000]]
                if not all(0 <= a <= b <= info.get("seconds", 3700) + .2 and math.isfinite(b) for _, a, b in said):
                    return info
                json.dumps(said, ensure_ascii=False).encode("utf-8")
                normal = lambda s: re.findall(r"\w+", s.casefold())
                same = normal(p["direction"]) == normal(" ".join(w for w, _, _ in said))
                info.update(words=said, word_check="Match" if same else "Different from script")
            except (TypeError, ValueError, OverflowError):
                pass
    return info


def reviewer(d):
    v = current(d)
    eligible = [a for a in team(d) if a not in (v["by"], v["chooser"])]
    viewers = v.get("evidence", {}).get("viewers", ())
    eligible = [a for a in eligible if a in viewers] or eligible
    # Spread the work, with stable ties. No substitute self-review with two AIs.
    return min(eligible, key=lambda a: sum(r["phase"] == "compare" and r["by"] == a
                                          for r in d["requests"]), default=None)


def compare(d, result):
    k, v = d["checking"], current(d)
    p = d["pieces"][k]
    v["comparisons"].append(result)
    d["checking"] = None
    # A failed remake must not displace a better version already in hand.
    candidates = [x for x in p["versions"] if x["run"] == d["run"]]
    top = max(candidates, key=lambda x: x["comparisons"][-1].get("score", -1))
    p["take"] = top["take"]
    if result.get("verdict") == "remake" and can_remake(d, k):
        p.update(state="todo", wording=result["change"], objection=result["change"])
        return
    if result.get("verdict") != "fits":
        v = top
        if result.get("verdict") == "remake":
            result = v["comparisons"][-1]
    issue = result.get("change") or result.get("reason", "")
    if v["evidence"].get("word_check") == "Different from script":
        issue = "Recognised words differ from the script. " + issue
    if result.get("scope", "").startswith("No pictures") and p["kind"] in VISUAL:
        issue = "No stills supplied to the reviewer. " + issue
    p.update(take=v["take"], state="kept", objection=issue.strip())
    # A clip animated from a particular picture is part of that change.
    # A separate scene or an uploaded clip has no such dependency.
    if p["kind"] == "picture":
        clip = str(p["shot"]) + "-clip"
        child = d["pieces"].get(clip)
        if child and child.get("take") and child["state"] == "kept":
            source = version(child, child["take"]).get("of")
            if source and source != p["take"]:
                if can_remake(d, clip):
                    child["state"] = "todo"
                    if d.get("nudges") and clip not in d["affected"]:
                        d["affected"].append(clip)
                else:
                    child["objection"] = "This clip still uses the earlier picture."


def can_remake(d, k):
    p = d["pieces"][k]
    return (p["attempts"] <= min(2, d["max_remakes"]) and not p.get("blocked") and
            d["table"][k]["runs"] in ("plan", "pc") and k not in d.get("provided", {}))


def production(d):
    """Only these local actions leave the request cursor. Each action has a saved result."""
    if d["checking"]:
        v = current(d)
        if "evidence" not in v:
            return "inspect", d["checking"]
        if a := reviewer(d):
            return "compare", a
        compare(d, dict(by=None, reason="No independent reviewer. Left for the group."))
    if d["step"] == 4:
        for k in dict.fromkeys([*d.get("priority", []), *d["pieces"]]):
            p = d["pieces"][k]
            if p["state"] != "todo":
                continue
            if p["kind"] == "clip" and d["table"][k]["tool"] == "wan-clip":
                picture = str(p["shot"]) + "-picture"
                if d["pieces"][picture]["state"] == "todo":
                    continue
            if k in d.get("provided", {}) or can_remake(d, k):
                return "make", k
            missing(d, k, "Please bring this file.")
        return "join", ""
    w = d["watches"][-1]
    if "evidence" not in w:
        return "sample", ""
    for phase in ("watch", "vote"):
        for a in team(d):
            if a not in w[phase]:
                return phase, a
    resolve(d, w)
    if d["step"] == 4:
        return production(d)


def joined(d, film, **facts):
    d.update(step=5)
    w = dict(film=key(film), takes=selected(d), cut=deepcopy(d["cut"]), watch={}, vote={},
             pieces={k: {f: p.get(f) for f in ("direction", "seconds", "objection", "bring")}
                     for k, p in d["pieces"].items()}, **facts)
    d["watches"].append(w)


def faults(w, except_for=None):
    return {f["id"]: f for a, fs in w["watch"].items() if a != except_for for f in fs}


def review_data(d, phase, a):
    ctx = dict(cut=cut(d["cut"], d["brief"]["seconds"]))
    if phase == "compare":
        k, v = d["checking"], current(d)
        p = d["pieces"][k]
        ctx.update(piece=k, direction=p["direction"], seconds=p["seconds"], wording=v["wording"], evidence=v["evidence"])
    elif phase == "route":
        ctx.update(pieces={k: p["direction"] for k, p in d["pieces"].items()})
    else:
        w = d["watches"][-1]
        ctx.update(pieces=w["pieces"], evidence=w["evidence"])
        if phase == "vote":
            ctx["faults"] = faults(w, a)
    if "evidence" in ctx:
        info = ctx["evidence"] = dict(ctx["evidence"])
        if a not in info.pop("viewers", []):
            info.pop("frames", None)
            info["sight"] = "No pictures supplied"
        info["hearing"] = "No listening. Use only reported measurements and word check."
    return ctx


def checked_review(d, phase, a, raw):
    if phase == "route":
        step = raw.get("step")
        if type(step) is not int or step not in range(2, 6):
            raise ValueError
        edits = mapping(raw, "changes", d["pieces"], False)
        return dict(step=step, changes={k: words(edits, k) for k in edits})
    if phase == "compare":
        score, verdict = raw.get("score"), raw.get("verdict")
        if type(score) is not int or not 0 <= score <= 10 or verdict not in ("fits", "remake"):
            raise ValueError
        info = current(d)["evidence"]
        if a not in info.get("viewers", ()) and not any(info.get(k) for k in ("seconds", "levels", "words")):
            return dict(reason="No evidence for a comparison.")
        return dict(score=score, verdict=verdict, change=words(raw, "change") if verdict == "remake" else "")
    w = d["watches"][-1]
    if phase == "vote":
        out = {}
        for ident, v in mapping(raw, "votes", faults(w, a)).items():
            if type(v.get("agree")) is not bool:
                raise ValueError
            out[ident] = dict(agree=v["agree"], why=text(v, "why", 400, not v["agree"]))
        return out
    errors, info = raw.get("faults"), w["evidence"]
    if not isinstance(errors, list):
        raise ValueError
    out = []
    for i, f in enumerate(errors[:5], 1):
        k, shot, weight = f.get("piece"), f.get("shot"), f.get("weight")
        basis, action = f.get("basis"), f.get("action")
        if (type(shot) is not int or k not in d["pieces"] or shot != d["pieces"][k]["shot"]
                or type(weight) is not int or not 1 <= weight <= 5 or action not in ("remake", "cut", "plan")
                or basis not in ("plan", "sound", "frame")
                or basis == "frame" and a not in info.get("viewers", [])
                or basis == "sound" and not info.get("levels")):
            raise ValueError
        item = dict(id=a+str(i), shot=shot, piece=k, weight=weight, basis=basis, action=action,
                    wrong=text(f, "wrong", 400, True), change=words(f, "change"))
        if action == "cut":
            if not shot or type(f.get("seconds")) is not int or not 1 <= f["seconds"] <= 3600:
                raise ValueError
            item["seconds"] = f["seconds"]
        out.append(item)
    return out


def finish_review(d, r, raw, unknown):
    """One attempt per review. Losing one leaves a visible gap, never an implicit vote."""
    a, phase = r["by"], r["phase"]
    try:
        if unknown or not isinstance(raw, dict):
            raise ValueError
        result = checked_review(d, phase, a, raw)
        json.dumps(result, ensure_ascii=False).encode("utf-8")
        r.update(state="done", answer=result)
    except (AttributeError, TypeError, ValueError):
        r.update(state="unknown" if unknown else "invalid",
                 reason="Outcome unknown. Not sent again." if unknown else "No usable answer.")
        result = None
    if phase == "route":
        d["routing"]["votes"][a] = result
    elif phase == "compare":
        v = current(d)
        seen = a in v["evidence"].get("viewers", [])
        scope = ("Still frames only." if seen else "No pictures seen.") + " No audio heard."
        compare(d, dict(by=a, scope=scope, **(result or {"reason": r["reason"]})))
    else:
        w = d["watches"][-1]
        w[phase][a] = result or ([] if phase == "watch" else {})
        if phase == "vote" and set(w["vote"]) == set(team(d)):
            # A limit or stop after the final vote must still offer the best
            # completed screening, without starting any more work.
            rank(d, w)


def set_direction(d, k, direction):
    p = d["pieces"][k]
    p.update(direction=direction, wording=direction)
    kind = p["kind"]
    if kind == "music":
        d["cut"]["music"] = direction
    else:
        shot = d["cut"]["shots"][p["shot"] - 1]
        if kind in ("picture", "clip"):
            shot["shot"] = direction
        if kind == "sound":
            shot["fx"] = direction
        if kind == "voice":
            shot["voice"] = "\n".join(x["lang"].upper() + " - " + x["direction"] for x in d["pieces"].values()
                                      if x["shot"] == p["shot"] and x["kind"] == "voice")


def recut(d, f, taken):
    shots, i = d["cut"]["shots"], f["shot"] - 1
    if len(shots) < 2:
        return False
    j = i + 1 if i + 1 < len(shots) else i - 1
    change = f["seconds"] - shots[i]["seconds"]
    if not change or shots[j]["seconds"] <= change or taken.intersection((i, j)):
        return False
    shots[i]["seconds"] += change
    shots[j]["seconds"] -= change
    taken.update((i, j))
    for p in d["pieces"].values():
        if p["shot"]:
            p["seconds"] = shots[p["shot"] - 1]["seconds"]
    return True


def rank(d, w):
    """Fixed rule: weight 4/5 and a second letter. Highest weight first, then
    letter and list order. One change per piece and no overlapping recuts.
    Rank completed films by missing reviews, stand-ins, then agreed penalty
    and outstanding objections. Prefer the newer film on an exact tie."""
    agreed = []
    for f in faults(w).values():
        ident = f["id"]
        f["agree"] = [a for a, vs in w["vote"].items() if a != ident[0] and vs.get(ident, {}).get("agree")]
        f["disagree"] = {a: vs[ident]["why"] for a, vs in w["vote"].items()
                         if ident in vs and not vs[ident]["agree"]}
        if f["basis"] == "frame" and len(w["evidence"]["viewers"]) == 1:
            f["only"] = "Seen by one AI only"
        if f["basis"] == "sound" and not any(g["basis"] == "sound" and g["piece"] == f["piece"]
                                              and g["id"][0] != ident[0] for g in faults(w).values()):
            f["only"] = "Flagged by one AI from measurements only"
        if f["weight"] >= HEAVY and f["agree"]:
            agreed.append(f)
    w["rank"] = [sum(r["state"] != "done" for r in d["requests"] if r.get("film") == w["film"]),
                 sum(not t for t in w["takes"].values()), sum(f["weight"] for f in agreed),
                 sum(bool(p["objection"]) for p in w["pieces"].values()), -len(d["watches"])]
    d["best"] = min(d["watches"], key=lambda x: x["rank"])["film"]


def resolve(d, w):
    agreed = [f for f in faults(w).values() if f["weight"] >= HEAVY and f["agree"]]
    changed, times = set(), set()
    d["priority"] = []
    if len(d["watches"]) < min(3, d["max_watches"]):
        for f in sorted(agreed, key=lambda f: (-f["weight"], f["id"])):
            k = f["piece"]
            if k in changed:
                continue
            if d["nudges"] and k not in d["affected"]:
                # Only a general screening invites changes anywhere in the film.
                if d["nudges"][-1]["step"] != 5 or d["affected"]:
                    continue
            if f["action"] == "cut":
                if not recut(d, f, times):
                    continue
            elif can_remake(d, k):
                if f["action"] == "plan":
                    set_direction(d, k, f["change"])
                p = d["pieces"][k]
                p.update(state="todo", wording=f["change"], objection=f["wrong"])
                d["priority"].append(k)
            else:
                continue
            changed.add(k)
            f["applied"] = True
    if changed:
        d["step"] = 4
    else:
        d.update(status="your turn", reason="Your turn.", step=6)


def best(d):
    return next((w for w in d["watches"] if w["film"] == d.get("best")),
                d["watches"][-1] if d["watches"] else d.get("previous"))


def branch(old, q):
    """Fork the selected join. Keep the parent on disk including all its attempts."""
    text(q, "text", 2000, True)
    forced = q.get("step")
    if forced is not None and (type(forced) is not int or forced not in range(2, 6)):
        raise ValueError("Choose debate, tools, making or watching.")
    w = best(old)
    if q.get("film"):
        w = next((x for x in old["watches"] if x["film"] == key(q["film"])), None)
    if not w or w not in old["watches"]:
        raise ValueError("Choose a saved film first.")
    d = deepcopy(old)
    for field in ("best", "tool_ids", "tool_names", "since", "provided", "priority", "joining", "base", "shown"):
        d.pop(field, None)
    now = time.time()
    d.update(version=VERSION, run=secrets.token_hex(8), created=now, step=6, previous=deepcopy(w),
             through=True, requests=[], messages=[], orders=[], watches=[], status="working",
             reason="", cut=deepcopy(w["cut"]), routing=dict(votes={}, forced=forced), checking=None)
    d["nudges"].append(dict(id=key(q["message"]), time=now, text=q["text"], parent=old["run"], film=w["film"]))
    for k, p in d["pieces"].items():
        p.pop("scene", None)
        p.update(w["pieces"][k])
        p.update(take=w["takes"][k], attempts=0, wording=p["direction"], state="kept" if w["takes"][k] else "needs")
    return d


def route(d):
    ballot = d.pop("routing")
    votes = [x for x in ballot["votes"].values() if x]
    steps = [v["step"] for v in votes]
    step = ballot["forced"] or next((i for i in sorted(steps) if steps.count(i) > len(team(d))/2), min(steps, default=5))
    changes = {}
    # A dissenting route must not silently expand the winning change.
    matching = [v for v in votes if v["step"] == step]
    for vote in matching or votes:
        for k, value in vote["changes"].items():
            changes.setdefault(k, value)
    d["nudges"][-1].update(step=step, forced=bool(ballot["forced"]))
    d["affected"] = list(dict.fromkeys([*changes, *d.get("provided", {})]))
    d["step"] = step
    if step <= 3:
        d["base"] = deepcopy({k: d[k] for k in ("cut", "table", "pieces")})
        d.update(table={}, needs=[], settled=False)
        if step == 2:
            d.update(cut=None, decision=None, pieces={})
            return
    provided = d.get("provided", {})
    for k in (provided if step == 5 else d["affected"]):
        p = d["pieces"][k]
        # An unknown order for exactly this wording cannot be retried by
        # an automatic route. A different direction is a new piece.
        if p.get("blocked") and changes.get(k, p["wording"]) == p["wording"] and k not in d.get("provided", {}):
            continue
        p.update(state="todo", blocked=False)
        if k in changes and k not in provided:
            set_direction(d, k, changes[k])
    if step >= 4:
        d["step"] = 4
        if step == 5 and not provided:
            joined(d, d["previous"]["film"], notes=d["previous"].get("notes", ""))


def reuse_plan(d):
    """Keep the original IDs for unchanged shots, including after a reorder."""
    base = d["base"]
    original, shots = base["cut"]["shots"], d["cut"]["shots"]
    if d["affected"] and len(original) == len(shots):
        # A scoped revision often comes back with gratuitous paraphrases.
        # Freeze unrelated rows, including optional sounds and moving titles.
        changed = set(d["affected"])
        moving = {}
        for i, (old, new) in enumerate(zip(original, shots), 1):
            for field, kinds in (("shot", ("picture", "clip")), ("fx", ("sound",)),
                                 ("voice", ("voice-en", "voice-es"))):
                if not any(f"{i}-{kind}" in changed for kind in kinds):
                    new[field] = old[field]
            title = f"{i}-moving"
            source = d["pieces"] if title in changed else base["pieces"]
            if title in source:
                moving[str(i)] = source[title]["direction"]
        if "0-music" not in changed:
            d["cut"]["music"] = base["cut"]["music"]
        d["pieces"] = pieces(d, moving)
    # Reserve exact matches before using position as a fallback. An inserted
    # shot must not take an old shot's ID or any of its takes.
    indexes = {}
    for i, s in enumerate(shots, 1):
        for j, old in enumerate(original, 1):
            if j not in indexes.values() and all(old[f] == s[f] for f in ("shot", "voice", "fx", "seconds")):
                indexes[i] = j
                break
    for i, s in enumerate(shots, 1):
        if i not in indexes and i <= len(original) and i not in indexes.values():
            indexes[i] = i
        if i in indexes:
            s["id"] = original[indexes[i]-1]["id"]
    provided = {}
    for k, p in d["pieces"].items():
        i = p["shot"]
        if i:
            p["shot_id"] = shots[i-1]["id"]
            if i not in indexes:
                continue
        source = str(indexes.get(i, 0)) + k[k.index("-"):]
        old = base["pieces"].get(source)
        if not old:
            continue
        p["versions"] = old["versions"]
        if source in d.get("provided", {}):
            provided[k] = d["provided"][source]
        elif ((source not in d["affected"] and (p["direction"] == old["direction"]
                                                or d["affected"] and len(original) == len(shots)))
              or old.get("blocked") and p["direction"] == old["direction"]):
            d["pieces"][k] = old | dict(shot=i, seconds=p["seconds"], shot_id=p["shot_id"], reused=source)
    d["provided"] = provided
