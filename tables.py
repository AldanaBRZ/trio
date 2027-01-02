"""A fresh, read-only view of the queue and studies. The page renders all strings as text.

Only the existing feed cursor, round records and file digests are cached. Neither a proposal
nor the last good page is evidence that a step is still ahead of us.
"""
import concurrent.futures as cf
import datetime as dt
import functools
import hashlib
import json
import re
import time

import clean
import front
import howfar
import lineup
import sidework
import upnext
import view


NONE = "none", "No answer yet.", ""
UNKNOWN = "none", "The latest result could not be checked.", ""
IDLE = "nothing planned"
PERSON = "waits for the person"
AUTO = "starts by itself"


def whole(text):
    """Keep the whole sentence or leave it out, including when a second sentence qualifies it."""
    text = view.few(text, 30)
    if text and not re.search(r"…|\.\.\.|[.!?]\s|[,;:–-]$", text):
        return text if text.endswith((".", "!", "?")) else text + "."
    return ""


def answer(text):
    """Only an explicit verdict can supply polarity. 'No difference' is not a no."""
    text = view.plain_answer(text)
    m = re.match(r"^(yes|no|can't tell)(?=$|\s*[,.:!–—-](?:\s|$))", text, re.I)
    if not m:
        return "none", whole(text) or UNKNOWN[1]
    why = text[m.end():].lstrip(" ,.:!–—-")
    return m[1].lower(), whole(why[:1].upper() + why[1:]) or "The round gave no separate short explanation."


def source(s, name, verified, digest):
    """Tie a saved answer to the whole verified run or to the exact file named."""
    for j in s.state["jobs"]:
        if j["id"] == name:
            if not verified.get(name) or not s.completed(j):
                raise ValueError("Choose a finished test with unchanged results.")
            record = [j["status"], j.get("ended"), verified[name]]
            return name, hashlib.sha256(json.dumps(record, sort_keys=True).encode()).hexdigest(), name
    path = s.dir / name
    if not path.is_relative_to(s.dir) or path.resolve() != path or not path.is_file():
        raise ValueError("Choose a test or a file inside this study.")
    rel = str(path.relative_to(s.dir))
    job = next((k for k, files in verified.items() if rel in files), None)
    if not job and any(rel in j.get("files", {}) for j in s.state["jobs"]):
        raise ValueError("This test's result has changed.")
    return rel, digest(path), job


def save_main(T, s, a):
    answer, sentence, left, checked = (" ".join(v.split()) for v in (a.answer, a.sentence, a.open, a.checked))
    if not answer or not sentence or max(map(len, (answer, sentence, left, checked))) > 160:
        raise ValueError("Give an answer and a sentence. Use at most 160 characters for each part.")
    page = T.Page(str(s.dir))
    name, stamp, _ = source(s, a.source, s.verified(page.digest), page.digest)
    T.write_json(s.meta / "main-result.json", dict(answer=answer, sentence=sentence, source=name, stamp=stamp,
                                                  open=left, checked=checked))


def main_result(T, page, s, verified, rounds):
    file = s.meta / "main-result.json"
    if not file.exists():
        return None
    saved = T.read_json(file)
    try:
        name, stamp, job = source(s, saved["source"], verified, page.digest)
        if stamp != saved["stamp"] or not all(isinstance(saved[k], str) and saved[k].strip() for k in ("answer", "sentence")):
            raise ValueError
        check = saved.get("checked", "").strip()
        checked = bool(check)
        if job and not check:
            words = T.inwords.show(s, T, job, verified)
            ended = s.result_time(next(j for j in s.state["jobs"] if j["id"] == job), verified)
            check = " ".join(view.result_check(words, rounds, job, ended)).strip()
        return dict(basis="main", answer=saved["answer"], sentence=saved["sentence"], source=name,
                    answer_test=job, open=saved.get("open", ""), checked=checked,
                    check=" · ".join(filter(None, (check, saved.get("open") and "Still open: " + saved["open"]))))
    except (ValueError, KeyError, TypeError, AttributeError, OSError, RuntimeError):
        return dict(basis="main", answer="none", sentence="This result has changed.", check="", invalid=True)


def citations(basis):
    return [f.rstrip(".") for f in re.findall(r"(?<![\w./-])results/[\w./-]+", basis)]


def newer_count(cited, verified, changes, began):
    return next((k for k, (end, _) in changes.items() if end >= (began or 0)
                 and any(f in verified[k] for f in cited)), None)


def findings(kept, verified, changes, files=None):
    """A finding can supply a headline without supplying a study answer."""
    other = None
    for x in kept["findings"]:
        if not (text := whole(x["text"])):
            continue
        basis = x["basis"]
        cited = citations(basis)
        if key := newer_count(cited, verified, changes, kept["began"]):
            text = changes[key][1]
        if files is not None:
            if cited and all(f in files for f in cited):
                return "none", text, "round"
            continue
        source = "reading" if not cited and re.search(r"https?://\S+", basis) else "round"
        if not other or other[2] == "reading" and source == "round":
            other = "none", text, source
    if files is None:
        return other or ("none", whole(kept["did"]) or NONE[1], "")


def knowledge(T, s, roles, rounds, row, known, verified):
    """A later finding about another test cannot replace the study answer."""
    kept = next((r for r in rounds if r["passed"] and r["rule"] not in ("small", "first")
                 and (r["answer"] or r["findings"])), None)
    since = (kept or {}).get("began") or 0
    if known["answer"]:
        key = row["answer_test"] = known["answer_test"]
        if key and since > known["answer_at"]:
            # Home can show a newer finding about this same measurement.
            if match := findings(kept, verified, {}, verified.get(key, {})):
                return match
        if known["provisional"]:
            return "none", known["answer"], "accepted"
        return (*answer(known["answer"]), "round")
    changes = row["recounts"]
    ended = []
    for j in s.state["jobs"]:
        role = roles[j["id"]]
        if role["small"] or role["first"] or role["role"] == "check":
            continue
        if j["status"] == "waiting" and (s.job_now(j["id"]) or {}).get("status") in T.ENDED:
            if not kept:
                return "none", "The latest test has ended and its result is waiting to be checked.", "test"
        if j["status"] in T.ENDED:
            ended.append((s.result_time(j, verified), j))
    ended.sort(key=lambda pair: pair[0])
    at = ended[-1][0] if ended else 0
    if kept:
        files = {f for end, j in ended if end < since and roles[j["id"]]["role"] != "pilot"
                 for f in verified.get(j["id"], {})}
        if match := findings(kept, verified, changes, files):
            return match
    fresh = not kept or bool(at and at >= since)
    # A pilot cannot replace a round's result. An older, unlabelled test
    # cannot replace an original finding either, but can supplement a reading.
    own = kept and not fresh and findings(kept, verified, changes)[2] == "round"
    for _, job in sorted(reversed(ended), key=lambda pair: roles[pair[1]["id"]]["role"] == "pilot"):
        key = job["id"]
        files = verified.get(key)
        if (kept and roles[key]["role"] == "pilot") or (own and not roles[key]["role"]):
            continue
        current = s.test_result(job, verified, summary=False)
        if current["answered"]:
            return "none", view.result_line(current), "test"
        if not s.completed(job):
            if fresh:
                return "none", view.result_line(current), "test"
            continue
        if not files:
            if fresh:
                return UNKNOWN
            continue
        words = current["words"]
        if current["label"] not in ("Finished", "Can't tell"):
            return "none", current["label"] + ". " + current["explanation"], "test"
        result = whole(current["answer"])
        if not result and re.match(r"^(Yes|No)\. ", current["answer"], re.I):
            result = view.few(current["answer"], 30)
        why = whole((words or {}).get("why"))
        if roles[key]["role"] == "main" and (current["label"] == "Can't tell" or result or why or current["reading"]):
            row["source"] = row["answer_test"] = key
        elif key in changes:
            return "none", changes[key][1], "test"
        if current["reading"] and not words:
            return "none", current["answer"], "test"
        if current["label"] == "Can't tell":
            return "can't tell", current["answer"].removeprefix("Can't tell").lstrip(". ") or why or current["explanation"], "test"
        if why:
            return "none", why, "test"
        if fresh:
            return "none", result or "The latest test awaits a checked explanation.", "test"
        if result:
            return "none", result, "test"
    if not kept:
        kept = next((r for r in rounds if r["passed"] and r["rule"] == "full" and r["did"]), None)
    return findings(kept, verified, changes) if kept else NONE


NOTICE = "There is a recount. Its link to the answer is unclear."


def recounts(s, runs, verified):
    """Resolve completed counts to the verified results available at the time."""
    changes, counted = {}, set()
    times = {j["id"]: s.result_time(j, verified) for j in s.state["jobs"]
             if verified.get(j["id"]) and s.completed(j)} if runs else {}
    unclear = {}
    for end, count in clean.counts(runs):
        key = count.get("experiment")
        if not key:
            # A legacy count without an id is safe only with one possible result.
            possible = {k for k, at in times.items() if 0 < at < end}
            if len(possible) != 1:
                if count.get("changes") is True:
                    for k in possible - counted - changes.keys():
                        unclear.setdefault(k, end)
                continue
            key = possible.pop()
        if not isinstance(key, str) or not 0 < times.get(key, 0) < end:
            continue
        if key in counted or key in changes:
            continue
        if count.get("changes") is False and count.get("counted") is True:
            counted.add(key)
        elif count.get("changes") is True:
            text = count.get("plain")
            text = " ".join(text.split()) if isinstance(text, str) else ""
            changes[key] = end, text or "No new figures were given."
    return changes, sorted(counted), unclear


def correct_findings(findings, verified, top):
    recounts = top["recounts"]
    out = []
    for finding in findings:
        cited = citations(finding["basis"])
        key = newer_count(cited, verified, recounts, finding.get("began"))
        if key:
            if not top.get("answer_recounted") or key != top.get("source"):
                out.append(dict(text=recounts[key][1], basis=view.RECOUNT, checked=False, source="recount"))
        elif cited or not top.get("answer_recounted"):
            out.append(finding)
    return out


def headline(T, page, s, roles, changed, rounds, runs):
    """Decide once what to show, what supports it and whether it settles the study."""
    verified = s.verified(changed=changed)
    changes, counted, unclear = recounts(s, runs, verified)
    pin = main_result(T, page, s, verified, rounds)
    times, why = page.answer_times(s, roles, verified)
    # A pin keeps the findings and open decisions, never a competing round answer.
    stale = changed or s.state["round"] and (not rounds or rounds[0]["round"] != s.state["round"])
    known = view.known(rounds, {} if pin or stale else times, T.read_json(s.meta / "told.json", {}))
    since = known["answer_at"] or 0
    candidates = set()
    if known["answer"] and not known["answer_test"]:
        candidates = {k for k, end in times.items() if 0 < end < since}
        if len(candidates) == 1:
            known["answer_test"] = next(iter(candidates))
    if not times and why:
        known["why"] = why

    row = pin or {"recounts": changes}
    if pin:
        eligible = row.pop("checked", False) and row.get("answer_test") in times
    else:
        row["answer"], row["sentence"], row["basis"] = UNKNOWN if stale else knowledge(T, s, roles, rounds, row, known, verified)
        eligible = bool(known["answer"])
    target = row.get("answer_test")
    if target:
        candidates = {target}  # including a pin on an otherwise unlabelled test
    original = known["answer"].removeprefix(view.PROVISIONAL) or row["answer"]
    newer = {k for k, (end, _) in changes.items() if end > since}
    ambiguous = {k for k, end in unclear.items() if end > since}
    overturned = target in newer
    if overturned:
        row.update(answer=view.RECOUNT, sentence=changes[target][1], answer_recounted=True,
                   source=target, check="", open="")
    elif candidates & (newer | ambiguous):
        row["recount_note"] = NOTICE
        row["sentence"] += " " + NOTICE
        if known["answer"]:
            known["answer"] += " " + NOTICE

    if row["answer"] != "none":
        text = row["sentence"]
        row["sentence"] = text[:1].upper() + text[1:]
    known["answer_test"] = target
    if row.get("source") or row.get("invalid"):
        prefix = row["answer"]
        prefix = "" if prefix == "none" else prefix + (" " if prefix.endswith((".", "!", "?")) else ". ")
        first, *more = re.split(r"(?<=[.!?])\s+", view.capitals(row["sentence"]), maxsplit=1)
        text = prefix + first
        known.update(answer=text[:1].upper() + text[1:], source=row.get("source"),
                     why=row.get("check", "Test result · not checked by a round"), provisional=False)
        if more:
            known["more"] = more[0]

    # Earlier recounts still describe the experiment, but cannot undo a later answer.
    corrected = changes.keys() if overturned else newer | (changes.keys() - candidates)
    verdict = answer(original)[0] if not overturned and (pin or candidates) else "none"
    uncertain = overturned or verdict == "can't tell" or "recount_note" in row or "invalid" in row
    row.update(known=known, verdict=verdict, unclear=uncertain, answered=eligible and not uncertain,
               recounts=changes, counted=counted, corrected=sorted(corrected), times=times)
    row["text"] = " ".join(filter(None, (known["answer"], known.get("more"))))
    if not row["text"] and not changed and s.ended():
        # A person's takeaway can fill a blank copy without becoming a research answer.
        ending = T.read_json(s.meta / "ended.json")
        learned = ending.get("learned") if isinstance(ending, dict) else None
        row["text"] = learned[:200] if isinstance(learned, str) and learned.isprintable() else ""
        if text := whole(row["text"]):
            row.update(answer="none", sentence=text, basis="")
    return row


def summary(T, page, s, roles, changed, rounds, brief):
    runs = s.clean_runs if hasattr(s, "clean_runs") else clean.read(s.meta)["runs"]
    row = headline(T, page, s, roles, changed, rounds, runs)

    def progress():
        steps, evidence = howfar.automatic(T, s, brief, roles, changed, row, rounds, getattr(s, "needs_yes", ()))
        return howfar.display(steps, evidence, howfar.settings(s))

    row["how_far"] = None if getattr(s, "warning", "") else page.part("How far", progress)
    return row


def item(key, study, what, by, state, *, start=None, until=None, duration="", after="", wait="", progress=None):
    def timestamp(t):
        return t if type(t) in (float, int) and 0 < t < 1e11 else None
    return {"id": key, "study": study, "what": what, "by": by, "state": state, "from": timestamp(start),
            "until": timestamp(until), "duration": duration, "after": after, "wait": wait, "progress": progress}


def running(key, study, what, by, start, now, counts=None, until=None, *, timed=False):
    counts = counts or {}
    signal = front.signal(None, counts)
    if signal and all(type(n) in (int, float) and n < 1e15 for n in signal.values()):
        signal["unit"] = view.few(counts.get("unit"), 4)
    else:
        signal = None
    if counts.get("state") == "stuck":
        wait, until = "No recent progress.", None
    else:
        wait = ""
    end = until if type(until) in (float, int) and now < until < 1e11 else None
    if timed and not signal and end and type(start) in (float, int) and 0 < start <= now:
        signal = {"done": int(100 * (now - start) / (end - start)), "total": 100, "timed": True}
    return item(key, study, what, by, "running", start=start, until=end, wait=wait, progress=signal)


def experiments(s, sid, roles, plan, auto):
    """Return (order, worker, item) for each test, once. A live supervisor has
    precedence over the written row. Check the exact request even for old approvals."""
    path, now, live = str(s.dir), plan["now"], set()
    for j, info in s.active_jobs():
        key, cpu = j["id"], bool(info.get("cpu"))
        if info["status"] == "waiting" and s.declined(key) is not None:
            continue
        live.add(key)
        who, name = "trio" if cpu else "card", roles[key]["name"]
        uid = f"{sid}/{key}"
        if info["status"] == "running":
            p = s.test_progress(j, info)
            end = p.get("end") or (p.get("plan") or [None])[-1]
            if not end and (minutes := view.planned(s.handed_in(j).get("time"))):
                end = info["at"] + minutes[-1] * 60
                limit = info.get("deadline") or info["at"] + s.allowed(j) * 60
                if end > limit:
                    end, p = limit, p | {"capped": True}
            work = running(uid, sid, name, "unknown", info["at"], now, p, end)
            if p.get("capped"):
                work["capped"] = True
            yield (0,), who, work
        else:
            wait = info.get("why") or ""
            waiting = item(uid, sid, name, "unknown", "automatic", start=info.get("until"), wait=wait,
                           duration=view.few(s.handed_in(j).get("time"), 18))
            waiting["approved"] = upnext.says(starts="when the processor is free" if cpu else "once the card is quiet") + "."
            if info.get("other") and not cpu:
                waiting["other"] = True
            yield (1, not info.get("other"), not cpu and path != plan["main"], info["at"]), who, waiting
    for j in s.waiting():
        key = j["id"]
        if key in live or roles[key]["state"] != "waiting":
            continue
        n, saved = plan["yes"].get((path, key), (None, {}))
        try:
            approval = s.approval(j)
        except (ValueError, KeyError, TypeError, OSError):
            approval = None
        who = "trio" if approval and approval.get("cpu") else "card"
        written = bool(approval and n is not None and saved["request"] == approval["request"])
        if not approval:
            state, wait = "unknown", "The request cannot be checked."
        elif written:
            state = "automatic" if saved.get("starts") else "approved"
            wait = upnext.says(cpu=approval.get("cpu"), starts=saved.get("starts")) + "."
        elif n is None and s.auto_tests(j):
            state, wait = ("automatic" if auto else "planned"), "When a round starts or ends."
        else:
            state, wait = "needs yes", "The request changed and needs a new yes." if n is not None else ""
        work = item(f"{sid}/{key}", sid, roles[key]["name"], "person" if written else "trio",
                    state, duration=view.few((approval or {}).get("asked", {}).get("time"), 18), wait=wait)
        if written and state == "automatic":
            work.update(approved=wait, wait="")
        elif state == "approved":
            work["start"] = dict(id=key, request=approval["request"], cpu=bool(approval.get("cpu")))
        yield (2, n) if written else (3, state != "automatic"), who, work


def round_now(page, s, sid, on, pool, now):
    st = getattr(s, "round_story", None)
    if not st:
        story = page.follow(s.meta / "feed.jsonl")
        story.pool = pool()
        st = page.tell(story, True, on, {}, 0, s.cfg["loop"]["max_fixes"], True, (),
                       (s.meta / "open.json").exists(), s.paused(), s.option("discuss"))
    ends = st["ends"] or {}
    end = ends.get("about") or (ends.get("late") or [None])[0]
    key = sid + "/round"
    step = front.signal(st, None)
    suffix = f" · step\u00a0{step['step']}\u00a0of\u00a0{len(step['marks'])}" if step else ""
    progress = step and dict(done=step["marks"].count("done"), total=len(step["marks"]), unit="steps")

    def task(what, since):
        title = what.rstrip(". ") + suffix if suffix else what
        return running(key, sid, title, "trio", since, now, progress, end) | {"round_end": ends}

    calls = [(a, task(view.NAMES[a] + " " + x["does"], x["since"]))
             for a, x in st["ais"].items() if x["since"] is not None]
    if not calls:
        what = st["now"] if st["phase"] and st["phase"] != "done" else "Trio is working on the round."
        calls.append(("trio", task(what, st["since"] or page.story.run)))
    return calls


def clean_now(T, s):
    """A later lock holder does not revive a clean-up cut off in an earlier run."""
    f = s.meta / "clean-now.json"
    try:
        if f.stat().st_mtime < (s.meta / "lock").stat().st_mtime - 2:  # same tolerance as Story.state
            return
    except FileNotFoundError:
        return
    note = T.read_json(f)
    if isinstance(note, dict) and note.get("step") in (*clean.STEPS, "wait", "finish"):
        return note


def clean_activity(story, note):
    """Use the same live workers for the study, its row and the queue."""
    step = note["step"]
    workers = [note.get("lead")] if step in ("sort", "repair") else note.get("check")
    workers = [a for a in workers or [] if a in view.AIS and step != "finish"]
    if story.phase == step and story.part.startswith("Clean-up"):
        # One of several checkers may already have finished this very step.
        workers = [a for a in workers if a not in story.waves or story.ai[a]["working"]]
    task = view.LINES[step][0] if workers else "finishing the clean-up"
    if note.get("credit") and "claude" in workers:
        task += " on credit"
    detail = f"{view.names(workers)} {'is' if len(workers) == 1 else 'are'} {task}" if workers else task.capitalize()
    return workers, task, detail


def cleaning(T, page, s, row, note, now):
    """A running clean-up holds the study lock, even between turns. Pending repairs alone
    promise no check. Only a live runner waiting for a place resumes on its own."""
    sid, step = row["id"], note["step"]
    key = sid + "/clean"
    if step == "wait":
        if (s.meta / "STOP").exists():
            row.update(next="clean-up stopping", detail="The clean-up was asked to stop.")
            return []
        if note.get("needs_two") and len(T.AIS) - len(row["off"]) < 2:
            row.update(next=PERSON, detail="Switch on at least two AIs.")
            return []
        wait = view.few(note.get("why"), 30) or "Waiting for a free place."
        row.update(next=AUTO, detail=wait)
        return [((6,), "trio", item(key, sid, "Clean up known faults", "trio", "automatic", wait=wait))]
    counts = note
    if (note.get("run") or {}).get("ids") and note.get("t"):
        progress = clean.progress(T, s, clean.read(s.meta), note, clean.on_list(s, True))
        if progress["of"]:
            counts = progress
    progress = {"done": counts.get("done"), "total": counts.get("of"), "unit": "faults"}
    workers, task, detail = clean_activity(page.follow(s.meta / "feed.jsonl"), note)
    extra = " · " + counts["apart"] if counts.get("apart") else ""
    row.update(next="clean-up running", detail=detail + extra, cleaning=workers, clean_start=(note.get("run") or {}).get("t"))
    end = (counts.get("end") or [None])[-1]
    return [((0,), a, running(key, sid, task.capitalize() + extra, "trio", row["clean_start"] or note.get("t"), now, progress, end)
             | {"clean_end": counts.get("end") or []}) for a in workers or ["trio"]]


def written_step(T, s, roles, note=None):
    """A test that ended after the note supersedes it, even before collection."""
    if note is None:
        note = s.step_note()
    if not note:
        return {}
    try:
        at = note.get("at") or (s.meta / "step.json").stat().st_mtime
        for job in s.state["jobs"]:
            key = job["id"]
            if roles[key]["state"] in ("done", "no answer yet", "failed"):
                if key in note.get("waiting", []):
                    return {}
                if job["status"] == "waiting":
                    run = s.meta / "jobs" / f"{key}.json"
                    end = T.read_json(run, {}).get("ended") or run.stat().st_mtime
                else:
                    end = s.result_time(job, {key: job.get("files", {})})
                if end >= at:
                    return {}
    except FileNotFoundError:
        return {}
    return note


def _needs_feed(page, s, busy):
    """Avoid parsing a cold feed.jsonl on Home for idle studies with no feed question or set-aside round."""
    if busy or page.told:
        return True
    f = s.meta / "feed.jsonl"
    if not f.is_file():
        return False
    try:
        raw = f.read_bytes()
    except OSError:
        return True
    if b"they need an answer from you:" in raw:
        return True
    n = s.state["round"]
    last = page.round_one(s, n) if n else None
    return bool(last and not last["passed"] and not last["accepted"])


def study(T, house, about, row, plan, pool, snapshot=None, *, home=False, followup=None):
    """Recompute both rows together, including decisions made without another round."""
    path, sid = about["path"], row["id"]
    s = snapshot or T.CardStudy(path)
    page = house.for_path(path)
    ended = s.ended()
    row.update(ended=ended, paused=s.paused(), auto_tests=s.auto_tests())
    if row["paused"]:
        row["pause_label"] = s.pause_label()
    if s.warning:
        raise ValueError(s.warning)
    row["resting"] = upnext.note(T, s).get("rests") is True
    row["off"] = [a for a in T.AIS if s.is_off(a)]
    row["limits"] = {a: wake for a, wake in s.state["rest"].items()
                     if wake > plan["now"] and not (s.meta / f"wake-{a}").exists()}
    now, busy = plan["now"], s.busy()
    on = [a for a in T.AIS if a not in row["off"]]
    if home and not ended and not row["resting"] and not hasattr(s, "card_rounds"):
        s.card_rounds = page.rounds(s)
    if not ended and not hasattr(s, "home_needs"):
        base_story = page.follow(s.meta / "feed.jsonl") if (not home or _needs_feed(page, s, busy)) else page.story
        story = page.recalled(s, base_story, busy)
        asked = s.ready_jobs()
        approved = page.row(s, asked)
        free = [j for j in asked if j["id"] not in approved]
        requests = page.part("needs", lambda: page.needs(s, busy, on, free, story, followup=followup), None)
        if requests is None:
            row["unread"] = True
            requests = []
        s.home_needs = [n for n in requests if front.action(n) and not n.get("local")]
        s.local_questions = [n for n in requests if n.get("local")]
    if home:
        row["home_needs"] = [n | {"id": sid, "name": about["name"]} for n in getattr(s, "home_needs", ())]
        if ended:
            return []
        if row["resting"]:
            # Keep warnings on Home. Decisions can wait in the study.
            needs = row["home_needs"]
            row["home_needs"] = [n for n in needs if not (n.get("approval") or n.get("retry")
                                 or n.get("ask") or n.get("hand") or n["go"] in ("say", "goon"))]
            row["resting_questions"] = len(s.local_questions) + len(needs) - len(row["home_needs"])
            if busy and (note := clean_now(T, s)):
                tests = list(experiments(s, sid, s.roles(page.rounds(s)), plan, False))
                return tests + cleaning(T, page, s, row, note, now)
            out = []
            if any(True for _ in s.active_jobs()):
                out.extend(experiments(s, sid, s.roles(page.rounds(s)), plan, False))
            limit = page.limit(s, busy)
            if busy and not limit and about["name"] in plan["working"]:
                out.extend(((0,), a, x) for a, x in round_now(page, s, sid, on, pool, now))
            return out
    brief = (s.dir / "BRIEF.md").read_text()
    if not home:
        row["question"] = view.short_question(brief, about.get("ask")) or "No question yet."
    rounds = page.rounds(s)
    roles, changed = s.roles(rounds), s.changed_results(page.digest)
    row.update(getattr(snapshot, "summary", None) or summary(T, page, s, roles, changed, rounds, brief))
    if not home:
        row["faults"] = clean.board(T, s, False)["counts"]
        row["questions"] = sum(group.get("person", 0) for group in row["faults"].values())
        row["events"] = recent(T, page, s, roles, rounds, plan["since"], changed, row["recounts"])
    for field in ("recounts", "counted", "corrected", "known", "verdict", "unclear", "text", "times"):
        row.pop(field, None)
    if row["ended"]:
        # Its unresolved faults remain on file, but there is no form to answer them.
        for group in row["faults"].values():
            group["open"] += group.pop("person", 0)
        row["questions"] = 0
        row["detail"] = T.read_ending(s.meta / "ended.json", answered=row["answered"])["text"]
        return []

    row["local_questions"] = s.local_questions
    if busy and (note := clean_now(T, s)):
        tests = list(experiments(s, sid, roles, plan, False))
        return tests + cleaning(T, page, s, row, note, now)
    need = next(iter(s.home_needs), None)
    limit = page.limit(s, busy)
    turn = busy and not limit and about["name"] in plan["working"]
    ticket = path in plan["tickets"]
    active = path in plan["auto"] and not row["paused"]
    done = active and not busy and not ticket and s.all_done()
    if done and row["main"]:
        plan["auto"].clear()  # Night.pick stops automatic rounds at the end of the main study
    blocked = s.stuck() or (s.held_up() if not row["paused"] else "")
    if not view.ready(brief) or changed:
        blocked = "The results have changed." if changed else "Write the question first."
    if len(on) < 2:
        active = False  # Page.needs says when switching one on is actually needed.
    auto = turn or ticket or active and not done and not blocked
    tests = sorted(experiments(s, sid, roles, plan, auto), key=lambda x: x[0])
    rank, _, first = tests[0] if tests else ((), None, None)
    prior = first if rank and rank[0] <= 1 else None  # a live test supervisor, including one waiting for the card
    night = plan.get("night", {})
    tidy = path in night.get("clean", []) and not row["paused"]
    if not home and not busy and not ticket and row["paused"] and path in plan.get("idle_order", []):
        preview = s.cleanup if hasattr(s, "cleanup") else T.idle.preview(T, s, page.limits, page.digest)
        if team := preview.get("ready"):
            plan["cleanups"][path] = sid, team
    if not busy and not ticket and tidy:
        run = clean.started(T, s, night["since"], night.get("clean_small", False))
        awake, left = T.idle.available(T, s, page.limits.rows())
        if len(left.keys() & awake) >= 2 and not run["why"] and not clean.why_not(T, s, run, page.digest):
            tests.append(((6, len(plan["auto"])), "trio", item(sid + "/clean", sid, "Clean up known faults",
                          "trio", "automatic", wait="When there is room for a clean-up.")))
            row.update(next=AUTO, detail="A clean-up can start when there is room.")
    if turn:
        calls = round_now(page, s, sid, on, pool, now)
        tests.extend(((0,), a, x) for a, x in calls)
    if first and first["state"] == "running":
        row.update(next="test running", detail=first["what"])
        # Share the supervisor's measurements with the overview. Never infer
        # test progress from elapsed time or the number of research stages.
        row["run"] = {k: first.get(k) for k in ("progress", "until", "capped", "wait")}
    elif turn:
        row.update(next="round running", detail=calls[0][1]["what"])
    elif first and first["state"] == "planned":
        row.update(next="planned", detail=first["what"])
    elif first and first["state"] == "approved":
        row.update(next="approved", detail=first["wait"], start=first["start"])
    elif first:
        row.update(next=AUTO if first["state"] == "automatic" else IDLE,
                   detail=first.get("approved") or first["wait"])

    test_first = first and first["state"] in ("running", "automatic", "approved")
    if turn or test_first and not (ticket or active and not done and not blocked):
        return tests
    if not test_first and (need or any(x["state"] == "needs yes" for _, _, x in tests)):
        detail = need.get("test") or need["short"] if need else "A test needs your yes."
        row.update(next=PERSON, detail="Choose whether to try again." if need and need.get("retry") else detail)
    if blocked and not ticket:
        if not first and not need:
            row.update(detail=blocked)
        return tests
    # Taking in a finished test also holds the study lock. That alone promises no round.
    if done:
        if not first:
            row.update(detail="All stages are done.")
    elif limit or ticket or active:
        wait = limit or ("A film plan goes first." if T.studio_goes_first() else "Waiting for a turn.")
        if not ticket and not limit:
            wait = plan["why"].get(path) or wait
        if not home:
            saved = T.chosen(path)
            what = "One more fix" if saved == "fix" else "Resume the round" if (s.meta / "open.json").exists() else "Next round"
            length = T.step_times(pool()[0], s.option("discuss"), s.cfg["loop"]["max_fixes"])["fix" if saved == "fix" else "round"]
            if ticket:
                rank = (4, plan["tickets"].index(path))
            elif limit:
                rank = (5,)
            else:
                rank = (6, plan["auto"].index(path))
            rest = {a: s.state["rest"].get(a, 0) for a in on if not (s.meta / f"wake-{a}").exists()}
            available = sum(rest.get(a, 0) <= now for a in on)
            for a in on:
                if (busy or (s.meta / "open.json").exists()) and a in s.state.get("out", []):
                    continue
                wake = rest.get(a, 0)
                if wake > now and available >= 2:
                    continue
                start = max(wake, (prior or {}).get("until") or 0)
                tests.append((rank, a, item(sid + "/round", sid, what, "person" if ticket else "trio",
                                            "automatic", start=start if start > now else None, duration=length,
                                            after=prior["id"] if prior else "", wait=wait)))
        if not test_first and (row["next"] != PERSON or ticket or limit):
            row.update(next=AUTO, detail=wait)
    elif not first and not need and s.choice_made() and T.chosen(path):
        row.update(next="planned", detail="Your choice is saved for the next round.")
    if not first and row["next"] == IDLE and (s.meta / "open.json").exists():
        row["unfinished"] = True
        if not row["detail"]:
            row["detail"] = view.paused_round(T.read_json(s.meta / "open.json", None), paused=row["paused"])
    elif not first and row["next"] == IDLE and (note := written_step(T, s, roles)):
        row.update(next=IDLE if note.get("nothing_planned") is True else "planned", detail=note["text"])
        if note.get("short"):
            row["short"] = note["short"]
    return tests


def schedule(T, now, *, home=False):
    """Same priority as the live line and Night.pick. An away plan selects its own subset."""
    w, n = T.work(), T.in_force() or {}
    main = w["main"] if w["how"] == "one" else None
    order = n.get("studies", [])
    if main in order and not w["others"]:
        order = [main]
    auto = list(order) if home else sorted(order, key=lambda p: (p != main, not T.chosen(p), T.turn_rank(p)))
    status = T.read_json(T.home() / "night-now.json", {}) if T.locked(T.home() / "night.lock") else {}
    why = {}
    if now - 60 < status.get("at", 0) <= now:
        # A question, a pause and a test are read afresh, never from the scheduler's last pass.
        why = {p: text for p, text in status.get("why", {}).items()
               if status.get("kinds", {}).get(p) == "" and isinstance(text, str)}
        auto = [p for p in auto if status.get("kinds", {}).get(p) != "time"]
    last = (status.get("idle") or {}).get("path")
    return {"now": now, "main": main, "auto": auto, "why": why, "tickets": T.queue(), "night": n,
            "idle_order": sorted(w["order"], key=lambda p: p != last) if n else [], "cleanups": {},
            "working": T.at_work().values(), "yes": {(x["study"], x["job"]): (i, x)
                                                    for i, x in enumerate(upnext.read(T))}}


def recent(T, page, s, roles, rounds, since, changed, changes=None):
    """Use the log's original round times when available, including after a later acceptance."""
    s.known()
    runs = clean.read(s.meta, strict=True)["runs"]
    verified = s.verified(changed=changed)
    if changes is None:
        changes = recounts(s, runs, verified)[0]
    events = []
    for r in rounds:
        at = s.ended_at.get(r["round"], r["at"])
        if at >= since:
            outcome = "passed" if r["passed"] else "was accepted with open notes" if r["accepted"] else "was set aside"
            events.append((at, f"Round {r['round']} {outcome}. " + (r["did"] or r["short"])))
    for j in s.state["jobs"]:
        if j["status"] in T.ENDED and (at := s.result_time(j, verified)) >= since:
            key = j["id"]
            outcome = view.RECOUNT + ". " + changes[key][1] if key in changes else view.result_line(s.test_result(j, verified))
            events.append((at, roles[key]["name"] + " " + outcome))
        elif j["status"] == "waiting" and (info := s.job_now(j["id"])) and info["status"] in T.ENDED:
            if (at := info.get("ended") or 0) >= since:
                events.append((at, roles[j["id"]]["name"] + " The test ended. Its result has yet to be collected."))
    for run in runs:
        if (at := run.get("ended") or 0) >= since:
            fixed = sum(len(p.get("fixed", [])) for p in run["passes"])
            events.append((at, f"Clean-up ended. {fixed} fixed."))
    return events


def result(x):
    if x["state"] == "done" and (text := whole(x.get("result"))) and text != "Finished.":
        return text
    return ""


def other_result(T, path):
    return max(((x.get("ended") or x["began"], text) for x in sidework.entries(T, history="all")
                if x["where"] == path and (text := result(x))), default=(0, ""))[1]


def beside(T, now, studies, warnings, history, *, home=False, live_runs=None, queue_notes=None, sightings=None):
    """Include side work once, even if it fulfils a note, and never resurrect a lost runner."""
    # A study's only result may predate the home page's recent history.
    need = {k for k, row in studies.items() if not row["missing"] and row["basis"] in ("", "reading")
            and row["sentence"] != UNKNOWN[1] and (not row["ended"] or row["sentence"] == NONE[1])}
    # The writer binds first, then publishes the run. Read in reverse order so a
    # concurrent start cannot appear both here and under the old pending note.
    if home and not need and live_runs is not None:
        runs = {x["id"]: x for x in live_runs}
    else:
        runs = {x["id"]: x for x in sidework.entries(T, history="all" if (not home or need) else False)}
    if queue_notes is not None:
        notes = queue_notes
    else:
        try:
            notes = lineup.read(T)
        except ValueError as e:
            warnings.append(str(e))
            notes = []
    links = {x["run"]: x for x in notes if "run" in x}
    for key in links.keys() - runs.keys():
        if x := sidework.one(T, key):
            runs[key] = x
        else:
            bound = links[key].get("bound")
            if type(bound) not in (int, float):
                ns = int(key.partition("-")[0])
                bound = ns / 1e9 if ns > 1e15 else 0
            if not (0 <= now - bound < 10):
                warnings.append(f"The work for note {links[key]['id']} could not be found.")
    states = {x["id"]: "unknown" for x in links.values()}
    newest = {}
    for key, x in runs.items():
        link = links.get(key, {})
        sid = lineup.study_key(T, x["where"])
        row = studies.get(sid)
        if history is not None and x["state"] != "running" and (end := x.get("ended")) and history["since"] <= end <= now:
            history["items"].append({"when": end, "who": (row or {}).get("name") or sidework.WHERE.get(sid, "Other work"),
                                     "text": " · ".join(filter(None, [x["what"], x["state"], x.get("result")]))})
        if sid in need and (text := result(x)):
            end = x.get("ended") or x["began"]
            if type(end) in (int, float) and newest.get(sid, 0) < end < 1e11:
                row.update(answer="none", sentence=text, basis="beside")
                newest[sid] = end
        if not link and x["state"] != "running":
            continue
        uid, by = link.get("id", key), link.get("by", x.get("by", "unknown"))
        states[uid] = x["state"]
        if x["state"] == "running":
            raw_who = [w for w in x["who"] if isinstance(w, str)]
            active_raw = [w for w in (x.get("now") if isinstance(x.get("now"), list) and x.get("now") else raw_who)
                          if isinstance(w, str) and w in raw_who] or raw_who
            active_workers = {lineup.worker(w) for w in active_raw}
            active_names = " and ".join(sidework.WHO[w] for w in active_raw if w in sidework.WHO)
            doing = " ".join(x["doing"].split()) if isinstance(x.get("doing"), str) and x["doing"].strip() else ""
            short = " ".join(x["short"].split()) if isinstance(x.get("short"), str) and 0 < len(x["short"].strip()) <= 60 else ""
            work = running(uid, sid, doing or x["what"], by, x["began"], now, x, x.get("until"), timed=True)
            if not doing and short:
                work["short"] = short
            if row and not row["ended"]:
                row["beside"] = x["what"]
                if short:
                    row["beside_short"] = short
            for who in dict.fromkeys(lineup.worker(w) for w in raw_who):
                if who in active_workers:
                    yield (0,), who, work
                elif active_names:
                    yield (0,), who, {"state": "waiting_beside", "study": sid, "active": active_names}
        else:
            work = item(uid, sid, x["what"], by, x["state"], start=x["began"], until=x.get("ended"))
            for who in dict.fromkeys(lineup.worker(w) for w in x["who"] if isinstance(w, str)):
                yield (0,), who, work
    unknown_list = sidework.unknown(T) if sightings is None else sightings
    for x in sidework.unaccounted(unknown_list, runs.values(), studies.values()):
        yield (0,), lineup.worker(x["ai"]), running(f"unknown/{x['ai']}/{x['began']}", "trio",
                                                    "Unidentified work", "unknown", x["began"], now)
    earliest = {}
    for order, x in enumerate(notes):
        if "run" in x:
            continue
        sid, start = x["study"], x["from"]
        row = studies.get(sid)
        study_ok = sid in sidework.WHERE or bool(row and not row["missing"] and not row["ended"])
        state, wait, after = lineup.note_state(x, states, now, study_ok)
        if row and state != "unknown" and row["next"] in (IDLE, "planned"):
            rank = (bool(after or x.get("follows")), start or now, order)
            if sid not in earliest or rank < earliest[sid][0]:
                earliest[sid] = rank, state, x["what"]
        states[x["id"]] = state
        work = item(x["id"], sid, x["what"], x["by"], state, start=start, after=after, wait=wait,
                    duration=T.in_words(x["minutes"]) if x["minutes"] else "")
        work.update(order=order, when=x.get("when"), follows=x.get("follows"))
        if now - x.get("added", now) > 2 * 86400:
            work["since"] = x["added"]
        for who in lineup.workers(x["who"]):
            yield (7,), who, work
    for sid, (_, state, what) in earliest.items():
        if studies[sid]["next"] == IDLE or state == "automatic":
            studies[sid].update(next=AUTO if state == "automatic" else "planned", detail=what)


def read(T, house, snapshots=None):
    now, warnings, studies, entries, listed = time.time(), [], {}, [], []
    try:
        listed = house.listed()
        plan = schedule(T, now)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        warnings.append("The order of studies could not be read.")
        plan = dict(now=now, main=None, auto=[], why={}, tickets=[], working=[], yes={})
    yesterday = dt.datetime.fromtimestamp(now).date() - dt.timedelta(days=1)
    plan["since"] = dt.datetime.combine(yesterday, dt.time(20)).timestamp()
    history = {"since": plan["since"], "items": []}
    pool = functools.cache(house.times)
    for x in sorted(listed, key=lambda x: x["path"] != plan["main"]):
        sid = x["id"]
        row = studies[sid] = {"id": sid, "name": x["name"], "main": x["path"] == plan["main"],
                              "missing": False, "ended": False, "paused": False, "question": "Question unknown.",
                              "answer": UNKNOWN[0], "sentence": UNKNOWN[1], "basis": "", "next": IDLE, "detail": ""}
        try:
            entries.extend(study(T, house, x, row, plan, pool, (snapshots or {}).get(x["path"])))
        except (SystemExit, Exception):
            # Never fall back to a cached card or lose the other studies.
            row.update(missing=True, next=IDLE, detail="This study could not be read.")
            warnings.append(f"{row['name']} could not be read.")
    # Only one paused study gets a place. A live clean-up already occupies it.
    if not any(x["id"].endswith("/clean") for _, _, x in entries):
        for path in plan.get("idle_order", []):
            if path not in plan["cleanups"]:
                continue
            sid, roles = plan["cleanups"][path]
            row = studies[sid]
            if row["missing"]:
                continue
            wait = roles[0].upper() + roles[1:] + "."
            entries.append(((6, len(plan["auto"])), "trio", item(sid + "/clean", sid, "Clean up known faults",
                            "trio", "automatic", wait=wait)))
            if row["next"] in (IDLE, "planned"):
                row.update(next=AUTO, detail="Clean-up · " + wait)
            break
    try:
        entries.extend(beside(T, now, studies, warnings, history))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        warnings.append("Some work beside the rounds could not be read.")
    workers = {w: {"who": w, "now": [], "then": [], "ask": [], "other": []} for w in lineup.WORKERS}
    preceding = ""
    for rank, who, x in sorted(entries, key=lambda e: e[0]):
        if who not in workers:
            continue
        where = studies.get(x["study"], {}).get("name") or sidework.WHERE.get(x["study"], "Unknown study")
        if x["state"] == "waiting_beside":
            workers[who].setdefault("wait", f"Waits for {x['active']} in {where}")
            continue
        x["name"] = where
        state = x["state"]
        # A round or another decision can take the main line without hiding a waiting test.
        if x.get("approved") or state == "approved" or (state == "needs yes" and "order" not in x):
            row = studies[x["study"]]
            status = "Waits for you" if state == "needs yes" else x.get("approved") or x["wait"]
            line = x["what"] + " · " + status
            if row["next"] == PERSON and row["detail"] == x["what"]:
                if row.get("beside"):  # the label now says "Working now"
                    row["detail"] = line
            elif status != row["detail"] and not (x.get("start") and x["start"] == row.get("start")):
                row.setdefault("tests", []).append(line)
        part = ("now" if state == "running" else "ask" if state == "needs yes" else
                "then" if state in ("automatic", "approved", "planned") else "other")
        if who == "card" and rank[0] <= 2 and part in ("now", "then"):
            if part == "then" and preceding:
                x["after"] = preceding
            preceding = x["id"]
        workers[who][part].append(x)
    totals = dict(checked=0, pending=0, open=0, person=0, closed=0)
    for row in studies.values():
        for group in row.pop("faults", {}).values():
            for k, count in group.items():
                key = {"fixed": "checked", "doing": "open"}.get(k, k)
                totals[key] = totals.get(key, 0) + count
        history["items"].extend({"when": t, "who": row["name"], "text": text}
                                for t, text in row.pop("events", []) if t <= now)
    history["items"].sort(key=lambda x: -x["when"])
    card = workers["card"]
    if not card["now"]:
        if other := next((x for x in card["then"] if x.get("other")), None):
            card["use"] = other["wait"] or "Another program is using the graphics card."
        elif holder := T.Line.holder("card"):
            card["use"] = holder + " has the card. End not known."
    for a in T.AIS:
        here = [r for r in studies.values() if not r["missing"] and not r["ended"]]
        workers[a]["off"] = [r["name"] for r in here if a in r["off"]]
        workers[a]["allOff"] = bool(here) and len(workers[a]["off"]) == len(here)
        workers[a]["rests"] = [{"name": r["name"], "until": r["limits"][a]} for r in here if a in r["limits"]]
    return {"queue": [r for w, r in workers.items() if w not in ("trio", "studio") or any(r[k] for k in ("now", "then", "ask", "other")) or r.get("wait")],
            "history": history, "faults": totals,
            "studies": [studies[x["id"]] for x in listed], "warnings": warnings}


def _since(now):
    yesterday = dt.datetime.fromtimestamp(now).date() - dt.timedelta(days=1)
    return dt.datetime.combine(yesterday, dt.time(20)).timestamp()


def _compact_far(far):
    if not far:
        return None
    return {"done": far["done"],
            "steps": [{"name": st["name"], "state": st["state"], "label": st["label"],
                       **({"set": st["set"]} if st.get("set") else {})} for st in far["steps"]]}


def home(T, house):
    """Only what the home page shows: active study lines, resting count, running workers and urgent needs."""
    now, warnings, studies, entries, listed = time.time(), [], {}, [], []
    try:
        listed = house.listed()
        plan = schedule(T, now, home=True)
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        warnings.append("The order of studies could not be read.")
        plan = dict(now=now, main=None, auto=[], why={}, tickets=[], working=[], yes={})
    plan["since"] = _since(now)
    pool = functools.cache(house.times)
    live_runs = sidework.entries(T, history=False)
    queue_notes = None
    try:
        queue_notes = lineup.read(T)
    except ValueError as e:
        warnings.append(str(e))
    followup = {"live_beside": live_runs, "notes": queue_notes if queue_notes is not None else [], "tickets": plan["tickets"]}
    ordered = [x for x in sorted(listed, key=lambda x: x["path"] != plan["main"]) if not T.study_ended(x["path"])]

    def read_one(x, study_plan):
        sid = x["id"]
        row = {"id": sid, "name": x["name"], "main": x["path"] == study_plan["main"],
               "missing": False, "ended": False, "paused": False, "resting": False,
               "answer": UNKNOWN[0], "sentence": UNKNOWN[1], "basis": "", "next": IDLE, "detail": ""}
        local_entries, local_warnings, close = [], [], False
        try:
            s = T.CardStudy(x["path"])
            local_entries.extend(study(T, house, x, row, study_plan, pool, snapshot=s, home=True, followup=followup))
            if row["main"] and not row["missing"]:
                close = s.all_done()
        except (SystemExit, Exception):
            row.update(missing=True, next=IDLE, detail="This study could not be read.")
            local_warnings.append(f"{row['name']} could not be read.")
            local_warnings.append(f"The questions for {row['name']} could not be checked.")
        needs = row.pop("home_needs", ())
        if row.pop("unread", False):
            local_warnings.append(f"The questions for {row['name']} could not be checked.")
        return sid, row, local_entries, local_warnings, needs, close

    sightings = None
    results = []
    if len(ordered) > 1:
        with cf.ThreadPoolExecutor(max_workers=min(8, len(ordered) + 1)) as ex:
            unk_fut = ex.submit(sidework.unknown, T)
            futs = [ex.submit(read_one, x, plan | {"auto": list(plan["auto"])}) for x in ordered]
            results = [f.result() for f in futs]
            sightings = unk_fut.result()
    else:
        for x in ordered:
            results.append(read_one(x, plan | {"auto": list(plan["auto"])}))
    # If the main study finished all stages while in plan["auto"], Night.pick stops automatic rounds for others.
    main_stopped = any(row["main"] and close and not row["paused"] and not row["missing"]
                       and ordered[i]["path"] in plan["auto"] and ordered[i]["path"] not in plan["tickets"]
                       for i, (_, row, _, _, _, close) in enumerate(results))
    if main_stopped:
        quiet_plan = plan | {"auto": []}
        results = [read_one(ordered[i], quiet_plan) if not row["main"] and ordered[i]["path"] in plan["auto"]
                   else item for i, item in enumerate(results) for _, row, _, _, _, _ in (item,)]
    resting, resting_questions, raw_needs, main_close = 0, 0, [], False
    active_ids = []
    for sid, row, local_entries, local_warnings, needs, close in results:
        studies[sid] = row
        entries.extend(local_entries)
        warnings.extend(local_warnings)
        raw_needs.extend(needs)
        if row["main"]:
            main_close = close
        if row["resting"]:
            resting += 1
            resting_questions += row.get("resting_questions", 0)
        elif not row["ended"]:
            active_ids.append(sid)
    try:
        entries.extend(beside(T, now, studies, warnings, None, home=True, live_runs=live_runs,
                              queue_notes=queue_notes if queue_notes is not None else [], sightings=sightings))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        warnings.append("Some work beside the rounds could not be read.")
    workers = {w: {"who": w, "now": [], "then": []} for w in ("card", "gpt", "gemini", "claude")}
    for _, who, x in sorted(entries, key=lambda e: e[0]):
        if who not in workers:
            continue
        where = studies.get(x["study"], {}).get("name") or sidework.WHERE.get(x["study"], "Unknown study")
        if x["state"] == "waiting_beside":
            workers[who].setdefault("wait", f"Waits for {x['active']} in {where}")
            continue
        x["name"] = where
        if x["state"] == "running":
            workers[who]["now"].append({
                "name": x["name"], "what": x["what"],
                **({"short": x["short"]} if x.get("short") else {}),
                **({k: x[k] for k in ("until", "capped", "round_end", "clean_end") if x.get(k)})
            })
        elif who == "card" and (x.get("approved") or x.get("other")):
            workers[who]["then"].append(x)
    card = workers["card"]
    card_waiting = any(x.get("approved") for x in card["then"])
    if not card["now"]:
        if other := next((x for x in card["then"] if x.get("other")), None):
            card["use"] = other["wait"] or "Another program is using the graphics card."
        elif holder := T.Line.holder("card"):
            card["use"] = holder + " has the card. End not known."
    now_rows = []
    for w in ("card", "gpt", "gemini", "claude"):
        row = {"who": w, "now": workers[w]["now"]}
        if w == "card" and workers[w].get("use"):
            row["use"] = workers[w]["use"]
        if workers[w].get("wait"):
            row["wait"] = workers[w]["wait"]
        if w in T.AIS:
            rests = [{"name": r["name"], "until": r["limits"][w]}
                     for r in studies.values() if not r["missing"] and not r["ended"] and w in r.get("limits", {})]
            if rests:
                row["rests"] = rests
        now_rows.append(row)
    shared = [n for n in raw_needs if n.get("shared")]
    if shared:
        raw_needs = [n for n in raw_needs if not n.get("shared")] + [shared[0] | {"name": "All studies"}]
    raw_needs.sort(key=lambda n: not n.get("approval"))
    study_rows = [
        {"id": r["id"], "name": r["name"], "main": r["main"], "missing": r["missing"],
         "answer": r["answer"], "sentence": r["sentence"],
         **{k: r[k] for k in ("answer_recounted", "recount_note", "pause_label", "unfinished", "run") if k in r},
         "how_far": _compact_far(r.get("how_far")), "next": r["next"], "detail": r["detail"],
         **({"short": r["short"]} if r.get("short") else {}),
         **({"beside": r["beside"]} if r.get("beside") else {}),
         **({"beside_short": r["beside_short"]} if r.get("beside_short") else {})}
        for sid in active_ids for r in (studies[sid],)
    ]
    return {"studies": study_rows, "resting": resting, "resting_questions": resting_questions, "now": now_rows, "needs": raw_needs,
            "warnings": warnings, "card_waiting": card_waiting, "main_close": main_close}


def night(T, house):
    """Finished work since yesterday evening, loaded only when Last night is opened."""
    now = time.time()
    since = _since(now)
    items = []
    studies = {}
    for x in house.listed():
        sid, path = x["id"], x["path"]
        studies[sid] = x["name"]
        try:
            s = T.CardStudy(path)
            if s.warning:
                continue
            page = house.for_path(path)
            rounds = page.rounds(s)
            roles, changed = s.roles(rounds), s.changed_results(page.digest)
            for t, text in recent(T, page, s, roles, rounds, since, changed):
                if t <= now:
                    items.append({"when": t, "who": x["name"], "text": text})
        except (SystemExit, Exception):
            continue
    for x in sidework.entries(T, history="all"):
        if x["state"] != "running" and (end := x.get("ended")) and since <= end <= now:
            sid = lineup.study_key(T, x["where"])
            items.append({"when": end, "who": studies.get(sid) or sidework.WHERE.get(sid, "Other work"),
                          "text": " · ".join(filter(None, [x["what"], x["state"], x.get("result")]))})
    items.sort(key=lambda x: -x["when"])
    return {"since": since, "items": items}


def faults(T, house):
    """Known fault totals across all studies, loaded only when Known faults is opened."""
    totals = dict(checked=0, pending=0, open=0, person=0, closed=0)
    warnings = []
    for x in house.listed():
        try:
            s = T.CardStudy(x["path"])
            if s.warning:
                raise ValueError(s.warning)
            counts = clean.board(T, s, False)["counts"]
            ended = s.ended()
            for group in counts.values():
                if ended:
                    group["open"] += group.pop("person", 0)
                for k, count in group.items():
                    key = {"fixed": "checked", "doing": "open"}.get(k, k)
                    totals[key] = totals.get(key, 0) + count
        except (SystemExit, Exception):
            warnings.append(f"{x['name']} could not be read.")
    return {"faults": totals, "warnings": warnings}
