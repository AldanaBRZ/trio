"""GPT prepares one repair per commit. Only an independent check can move the study on."""
import re
import subprocess
import temporary
import time
from pathlib import Path

import clean

BRANCH = "refs/heads/repairs-to-check"
STALE = "written for an older state"
BUSY = "Another study is preparing or checking repairs. Try again when it finishes."


def enabled(s):
    return s.paused() and s.option("alone") is True


def waiting(s, data):
    """Include faults fixed since preparation so even the last repair can be discarded at the check."""
    if not (pending := data.get("pending")):
        return []
    rows = [f for f in clean.on_list(s, True) if f["id"] in pending and f["state"] in ("open", "next", "fixed")]
    return sorted(rows, key=lambda f: clean.WEIGHTS.index(f.get("weight") or "detail"))


def todo(s, data, small):
    new, fix = clean.next_ones(s, data, small=small)
    return fix + new


def gpt(T, s, beside):
    """Preparing a repair respects both the clean-up minimum and the personal reserve."""
    if "gpt" not in s.awake():
        return False
    rows = T.readings(["gpt"], 60)
    week = next((r["left"] for r in rows.get("gpt", []) if r["name"] == "Week"), None)
    keep = T.plan()["keep"]["gpt"]
    if week is None or week < T.idle.wanted(T.work())[1] or week <= keep:
        return False
    return not clean.low(T, ["gpt"], rows) and not (
        beside and T.tight(["gpt"], beside + 1, weekly=False))


def on_credit(s, quiet=False):
    return "claude" in s.awake() and s.credit_ready("check-gpt", s.choice("claude")["model"], quiet=quiet)


def checker(T, s, beside, kept, requested=False, paid=None, quiet=False):
    """A button needs one checker. An automatic check waits for a pair."""
    if s.ended():
        return None
    if paid is None:
        paid = on_credit(s, quiet)
    if paid and (requested or gpt(T, s, beside)):
        return "claude"
    ais = clean.able(T, s, beside, kept)
    keep = T.plan()["keep"]
    week = T.idle.week(T, [a for a in ais if a != "gpt"], 60)
    others = [a for a in ais if a != "gpt" and week.get(a, 0) > keep[a]]
    if paid:
        return "claude" if any(a != "claude" for a in others) else None
    if others and (requested or len(others) > 1 or gpt(T, s, beside)):
        return others[0]


def tip(data):
    return next((x["ref"] for x in reversed(data["pending"].values()) if x.get("ref")), None)


def branch(s, data):
    """clean.json goes first. A restart can finish moving the branch without calling GPT again."""
    if tip(data) or data.get("branch"):
        target = tip(data) or s.head()
        old = s.git("for-each-ref", "--format=%(objectname)", BRANCH).strip()
        if old != target:
            if old != data.get("branch", ""):
                raise clean.Cut("The branch for repairs was changed by hand.")
            s.git("update-ref", BRANCH, target, old)
        data["branch"] = target


def fit(s, ref, onto):
    """Replay just this fault. Its neighbours on the branch have no say in the check."""
    if s.git("rev-parse", ref + "^").strip() == onto:
        return ref
    return s.refit(ref, onto, single=True)


def leave(data, i, why, failed=False):
    data["pending"].pop(i, None)
    data.setdefault("tried", {})[i] = data.setdefault("left_by_gpt", {})[i] = " ".join(str(why).split())[:300]
    if failed:
        data["tries"][i] = clean.TRIES
    for run in data["runs"]:
        run.get("waiting", {}).pop(i, None)


def archive(s, i, ref):
    """Keep earlier versions too if the same fault has to move more than once."""
    name = "refs/trio-old-repairs/" + i
    old = s.git("for-each-ref", "--format=%(objectname)", name).strip()
    if old != ref:
        if old:
            s.git("update-ref", name + "-" + old, old)
        s.git("update-ref", name, ref, old)


def rebuild(s, data, parent):
    """After a check, keep exactly the repairs still waiting, in their original order."""
    for i, x in list(data["pending"].items()):
        if x.get("ref"):
            ref = fit(s, x["ref"], parent)
            if ref != x["ref"]:
                archive(s, i, x["ref"])
            if ref:
                parent = x["ref"] = ref
            else:
                leave(data, i, STALE)


def refresh(T, s):
    """Under the study lock. Finish any interrupted move before starting a new one."""
    if job := T.read_json(s.meta / "clean-merge.json"):
        finish(T, s, job)
    data = clean.read(s.meta, strict=True)
    pending = data.setdefault("pending", {})
    if not pending and not data.get("branch"):
        return data
    if s.git("branch", "--show-current").strip() == "repairs-to-check":
        raise clean.Cut("Switch back to the study before moving repairs.")
    branch(s, data)
    head = s.head()
    for f in waiting(s, data):
        if f["state"] == "fixed":
            i = f["id"]
            if ref := pending.pop(i).get("ref"):
                archive(s, i, ref)
    rebuild(s, data, head)
    if s.head() != head:
        raise clean.Cut("The study changed while moving repairs.")
    save(T, s, data)
    return data


def after_round(T, s):
    """A damaged or hand-edited repair branch must not undo the round itself."""
    try:
        refresh(T, s)
    except (clean.Cut, OSError, ValueError, subprocess.CalledProcessError) as e:
        T.say(f"The round was saved. Trio could not move the waiting repairs. {e}")


def start(T, s, step, rows, checker=None, again=False, paid=False):
    s.step(step)
    clean.note(T, s, step, ids=[f["id"] for f in rows], lead="gpt", check=[checker] if checker else [], again=again, credit=paid)
    task = "sorting" if step.startswith("sort") else "repair"
    T.say(f"clean-up: gpt leads the {task} of {len(rows)} known faults")


def current(s, head):
    """Include edits by hand in the sorting without staging or committing them."""
    if not s.git("status", "--porcelain"):
        return head
    with temporary.directory() as tmp:
        idx = Path(tmp) / "index"
        s.git("read-tree", head, index=idx)
        s.git("add", "-A", index=idx)
        return s.git("write-tree", index=idx).strip()


def sort(T, s, data, p, rows, ref):
    start(T, s, "sort", rows)
    out, _ = clean.ask(T, s, "gpt", "sort", clean.SORT, "faults", ref, faults__json=clean.sort_rows(rows, data["person"]))
    got = out["faults"] if isinstance(out.get("faults"), list) else []
    s.talk("sort", "gpt", [], out | {"lines": clean.words(got, lambda r: f"{r.get('is')}, {r.get('weight')}. {r.get('why')}")})
    by = {x["id"]: x for x in got if isinstance(x, dict) and isinstance(x.get("id"), str)}
    handled = set()
    for f in rows:
        i = f["id"]
        x = by.get(i, {})
        text = lambda k: " ".join(x[k].split())[:400] if isinstance(x.get(k), str) else ""
        kind = x.get("is")
        valid = (
            kind == "matters"
            or (kind == "person" and x.get("topic") in clean.TOPICS and bool(text("ask")) and bool(text("recommend")))
            or (kind == "decide" and bool(text("decision")) and bool(text("why")))
            or (kind == "gone" and text("kind") in clean.KINDS and bool(text("why")) and bool(text("check")))
        )
        if not valid:
            tries = data.setdefault("sort_tries", {})
            tries[i] = tries.get(i, 0) + 1
            continue
        handled.add(i)
        data.get("sort_tries", {}).pop(i, None)
        item = {"weight": x["weight"] if x.get("weight") in clean.WEIGHTS else "conclusion", "why": text("why"), "t": time.time()}
        data["sorted"][i] = item
        if kind == "person":
            later = bool((data["person"].get(i) or {}).get("later"))
            data["person"][i] = item | {"ask": text("ask"), "recommend": text("recommend"), "topic": x["topic"]} | ({"later": True} if later else {})
            p["person"].append(i)
        elif not (data["person"].get(i) or {}).get("answer"):
            data["person"].pop(i, None)
            if kind == "decide":
                data["pending"][i] = {"decide": item | {"id": i, "is": "decide", "decision": text("decision")}}
            elif kind == "gone" and f["state"] != "next" and i not in data["gone"]:
                data["pending"][i] = {"gone": item | {"id": i, "is": "gone", "kind": text("kind"), "check": text("check")}}
    return handled


def together(rows, data):
    """Use the places as hints only. Unknown places and retries get a copy of their own."""
    batch, used = [], set()
    for f in rows:
        item = data["sorted"].get(f["id"])
        if not item or item.get("single"):
            break
        files = set(re.findall(r"\b[\w.-]+\.[a-zA-Z]\w*\b", " ".join((f["place"], f["full"], f["text"]))))
        if files and not used & files:
            batch.append(f)
            used.update(files)
        elif not batch:
            break
        if len(batch) == clean.BATCH:
            break
    return batch or rows[:1]


def separate(s, parent, ref, ids, out, files):
    """Only split a batch if every changed path belongs to exactly one repair. Never split a recount."""
    rows = out["faults"]
    if out["recounts"] or len(rows) != len(ids) or any(x.get("done") is not True or not isinstance(x.get("files"), list)
                                                       or not x["files"] or x.get("id") not in ids for x in rows):
        return
    by = {x["id"]: x for x in rows}
    paths = [f for x in rows for f in x["files"]]
    if len(by) != len(ids) or not all(isinstance(f, str) for f in paths) or sorted(paths) != sorted(files):
        return
    pending = {}
    with temporary.directory() as tmp:
        idx = Path(tmp) / "index"
        s.git("read-tree", parent, index=idx)
        for i in ids:
            s.git("--literal-pathspecs", "reset", "-q", ref, "--", *by[i]["files"], index=idx)
            tree = s.git("write-tree", index=idx).strip()
            one = s.git("commit-tree", tree, "-p", parent, "-m", f"clean-up: {i}").strip()
            if sorted(changed(s, parent, one)) != sorted(by[i]["files"]):
                return
            pending[i] = {"ref": one, "out": out | {"faults": [by[i]]}, "again": False}
            parent = one
    return pending


def repair(T, s, data, batch, parent, keep, done):
    """One commit per fault, so even after a stop each can be checked or dropped on its own."""
    ids = [f["id"] for f in batch]
    i = ids[0]
    old = data["pending"].get(i, {})
    again = "retry" in old
    base = fit(s, old["ref"], parent) if old.get("ref") else parent
    if not base:
        archive(s, i, old["ref"])
        return leave(data, i, STALE)
    start(T, s, "repair", batch, again=again)
    more = {"audits__json": {"auditor 1": old["retry"]}, "summary__json": old.get("out", {})} if again else {}
    apart = "\nKeep the repairs independent. If two would change the same file, leave one open. List every changed file under its fault."
    out, folder = clean.ask(T, s, "gpt", "repair", clean.REPAIR, "faults", base, clean.AGAIN if again else apart if len(ids) > 1 else "",
                            repair__json=clean.repair_rows(batch, data), keep__json=keep, finished__json=done, **more)
    for k in ("faults", "recounts"):
        out[k] = [x for x in out[k] if isinstance(x, dict)] if isinstance(out.get(k), list) else []
    out["faults"] = [x for x in out["faults"] if x.get("id") in ids]
    s.talk("repair", "gpt", [], out | {"lines": clean.words(out["faults"], lambda x: x.get("how", ""))})
    clean.tidy(s, folder, keep, s.git("ls-tree", "-r", "--name-only", parent).splitlines(), parent)
    if len(ids) > 1:
        ref = s.capture(folder, "clean-up: known faults", parent)
        files = changed(s, parent, ref)
        if not protected(T, files, keep) and (parts := separate(s, parent, ref, ids, out, files)):
            data["pending"].update(parts)
            for i in ids:
                data.get("left_by_gpt", {}).pop(i, None)
        else:
            T.say("clean-up: cannot tell the repairs apart, so GPT will repair them one at a time")
            for i in ids:
                data["sorted"][i]["single"] = True
        return
    row = out["faults"][0] if len(out["faults"]) == 1 else {}
    if row.get("done") is True:
        ref = s.capture(folder, f"clean-up: {i}", parent)
        files = changed(s, parent, ref)
        if files and not protected(T, files, keep):
            row["files"] = files
            data.get("left_by_gpt", {}).pop(i, None)
            data["pending"][i] = {"ref": ref, "out": out, "again": again}
            return
    leave(data, i, row.get("how") if row.get("done") is False and row.get("how") else "GPT left no repair.", again)
    if not again:
        data["tries"][i] = data["tries"].get(i, 0) + 1


def protected(T, files, keep):
    return any(f in keep or f.split("/")[0] in (*T.PROTECTED, "stages.json", ".trio", "_trio") for f in files)


def changed(s, base, ref):
    return s.git("diff", "--no-renames", "--name-only", "-z", base, ref).split("\0")[:-1]


def summary(items):
    return {"summary": "\n".join(dict.fromkeys(str(x["out"].get("summary") or "") for x in items)),
            **{k: [r for x in items for r in x["out"][k]] for k in ("faults", "recounts")}}


def check(T, s, data, run, p, rows, checker, keep, done, paid=False):
    """Check a batch on today's study. Only merge the exact tree that passed."""
    if checker not in T.AIS or checker == "gpt":
        raise clean.Cut("Only another AI can check GPT's repairs.")
    pending, head = data["pending"], s.head()
    ref = head
    first = pending[rows[0]["id"]]
    sort_kind = "gone" if "gone" in first else "decide" if "decide" in first else ""
    batch, used = [], set()
    for f in rows[:clean.BATCH]:
        i = f["id"]
        x = pending[i]
        x_kind = "gone" if "gone" in x else "decide" if "decide" in x else ""
        if x_kind != sort_kind or "retry" in x:
            continue
        if not sort_kind:
            if used.intersection(changed(s, x["ref"] + "^", x["ref"])):
                continue
            new = fit(s, x["ref"], ref)
            if not new or protected(T, files := changed(s, ref, new), keep):
                archive(s, i, x["ref"])
                leave(data, i, STALE if not new else "This repair would change a file that has to stay as it is.")
                continue
            if used.intersection(files):
                continue
            used.update(files)
            ref = new
        batch.append(f)
    if not batch:
        rebuild(s, data, head)
        return head
    ids = [f["id"] for f in batch]
    items = [pending[i] for i in ids]
    start(T, s, "sortcheck" if sort_kind else "recheck", batch, checker, paid=paid)
    out = None
    if sort_kind:
        said = [x[sort_kind] for x in items]
        r, _ = clean.ask(T, s, checker, "sortcheck", clean.SORTCHECK, "faults", check_gpt=paid,
                         faults__json=clean.sort_rows(batch, data["person"]), sorted__json=said)
        got = r["faults"] if isinstance(r.get("faults"), list) else []
        s.talk("sortcheck", checker, ["gpt"], {"lines": clean.words(got, lambda x: x.get("why", ""))})
        closed, _, decided, matters = clean.resolve(batch, said, got, "gpt", checker, time.time())
        data["sorted"].update(matters)
        for f in clean.on_list(s, True):
            if f["state"] != "open":
                closed.pop(f["id"], None)
        about = {f["id"]: (f.get("plain") or f["text"] or f["full"][:200]) for f in batch}
        for i, x in decided.items():
            x["about"] = about.get(i, "")
        for i in closed.keys() | decided.keys() | matters.keys():
            if not (data["person"].get(i) or {}).get("answer"):
                data["person"].pop(i, None)
        data["gone"].update(closed)
        data["decided"].update(decided)
        p["gone"], p["decided"] = list(closed), list(decided)
        bad = set(ids) - closed.keys() - decided.keys()
    else:
        out = summary(items)
        r = clean.recheck(T, s, checker, "gpt", ref, out, clean.repair_rows(batch, data), done, check_gpt=paid)
        clean.add_known(s, data, run, p, {checker: r})
        bad = {i for i in ids if [x.get("fixed") is True for x in r["faults"] if x.get("id") == i] != [True]}
        if r.get("blocking") or r["verdict"] != "pass":
            named = {i for i in ids if isinstance(r.get("from"), list) and i in r["from"]}
            bad.update(named or (ids if r.get("blocking") or not bad else []))
        if own := clean.missing_counts(s, out["recounts"], ref, changed(s, "HEAD", ref), done):
            bad, r = set(ids), {"blocking": own}
        if bad:
            ref = head  # check the others again on their own
        else:
            p["fixed"], p["recounts"] = ids, clean.recounts(out, done)
            for i in ids:
                how = pending[i]["out"]["faults"][0].get("how")
                data["fixed"][i] = {"by": "gpt", "checked": checker, "how": " ".join(str(how or "").split())[:300], "t": time.time()}
    p["step"] = s.steps[-1]
    for i in p["gone"] + p.get("decided", []) + p["fixed"]:
        del pending[i]
    for i in bad:
        if pending[i].get("again"):
            why = next((x.get("why") for x in r.get("faults", []) if x.get("id") == i and x.get("fixed") is not True), "")
            leave(data, i, why or next(iter(r.get("blocking") or []), "The second repair did not pass."), True)
        else:
            pending[i]["retry"] = r
    if p["fixed"] or p["gone"] or p.get("decided"):
        if s.head() != head or s.git("status", "--porcelain") or not set(p["fixed"] + p["gone"] + p.get("decided", [])) <= {f["id"] for f in clean.open_(clean.on_list(s, True))}:
            raise clean.Cut("The study changed during the check.")
        clean.note(T, s, "finish")
        ref = with_log(T, s, ref, p, batch, out, data["decided"])
    rebuild(s, data, ref)
    if ref != head:
        p["end"] = time.time()
        job = {"base": head, "ref": ref, "data": data}
        T.write_json(s.meta / "clean-merge.json", job)
        finish(T, s, job)
        if p.get("decided"):
            s.logbook()
    return ref


def with_log(T, s, ref, p, rows, out, decided=None):
    """Put the log after the checked repairs, so one fast-forward takes both."""
    names = {f["id"]: f["text"] or f["full"][:300] for f in rows}
    with temporary.directory() as tmp:
        folder, idx = Path(tmp), Path(tmp) / "index"
        log = s.git("show", "HEAD:LOG.md") if s.git("ls-tree", "HEAD", "LOG.md") else ""
        (folder / "LOG.md").write_text(log + clean.log_text(T, p, names, out, decided).rstrip() + "\n\n")
        s.git("read-tree", ref, tree=folder, index=idx)
        s.git("add", "LOG.md", tree=folder, index=idx)
        tree = s.git("write-tree", tree=folder, index=idx).strip()
    return s.git("commit-tree", tree, "-p", ref, "-m", "clean-up: log").strip()


def save(T, s, data):
    clean.save(T, s, data)
    old = data.get("branch")
    branch(s, data)
    if old != data.get("branch"):
        clean.save(T, s, data)


def finish(T, s, job):
    """A stop on either side of the merge must not cost a second check or a second log entry."""
    if s.head() == job["base"]:
        s.check_results()
        s.git("merge", "-q", "--ff-only", job["ref"])
    if s.head() != job["ref"]:
        if s.git("merge-base", "HEAD", job["ref"]).strip() != job["ref"]:
            (s.meta / "clean-merge.json").unlink()  # the study moved, so check afresh
            return
    data = job["data"]
    if not data["pending"]:
        data["runs"][-1].update(why="checked", ended=time.time())
    save(T, s, data)
    (s.meta / "clean-merge.json").unlink()


def go(T, s, night, small, kept, requested):
    def unavailable(why):
        if requested:  # The page shows the reason even if this changed after the click.
            raise SystemExit(why)
        T.say("clean-up: " + why)

    if s.ended():
        return
    with open(T.home() / "repairs.lock", "a") as lock:
        if not T.hold(lock):
            return unavailable(BUSY)
        try:
            if s.git("branch", "--show-current").strip() == "repairs-to-check":
                return unavailable("The study is using the copy being repaired. Switch back to the study before checking.")
            data = refresh(T, s)
            pending = data["pending"]
            rows = waiting(s, data)
            if requested and not rows:
                return
            last = (data["runs"] or [{}])[-1]
            resume = last.get("mode") == "alone" and last.get("why") in ("stop", "cut", "")
            small = small or bool(resume and last.get("small"))
            if why := clean.why_not(T, s, small=small):
                return unavailable(why)
            alone = not requested and enabled(s) and todo(s, data, small) and (not rows or resume or not checker(T, s, len(T.at_work()), kept))
            if not alone and not rows:
                return unavailable("Nothing waits for a check.")
            if not data.get("branch") and not tip(data) and s.git("for-each-ref", "--format=%(objectname)", BRANCH):
                return unavailable("Another set of repairs already uses the saved copy.")
            s.check_results()
            run = clean.started(T, s, small=small)
            ids = [f["id"] for f in (clean.open_(clean.on_list(s, small)) if alone else rows) if not alone or f["id"] not in pending]
            run.update(mode="alone" if alone else "check", night=night, kept=kept, ids=ids, start=len(ids))
            title = "Clean-up with GPT alone" if alone else "Clean-up, checking GPT's work"
            s.part, s.deaf, s.cleaning = f"{title}, {T.now()}", True, run
            data["runs"] = data["runs"][-19:] + [run]
            clean.seconds(T, seed=True)
            work(T, s, data, run, requested)
        except (clean.Cut, T.Unavailable) as e:
            T.say(f"clean-up: cut off. {e}")
        finally:
            clean.note(T, s)


def work(T, s, data, run, requested):
    """Give the place back between steps. Keep each finished answer before looking for a stop."""
    pending, alone, seen = data["pending"], run["mode"] == "alone", set()
    kept, small = run["kept"], run["small"]
    head, paused, active = None, s.paused(), T.work()["on"]
    read_at, plan_only = None, False

    def ready(beside):
        w = T.work()
        if (paused and not s.paused() or alone and not enabled(s)
                or kept and (not T.in_force() or not T.idle.wanted(w)[0] and not enabled(s))
                or active and not w["on"] or w.get("paused_at", 0) > run["t"]):
            raise SystemExit(0)
        if repair_now:
            if gpt(T, s, beside):
                return "gpt", False
            raise clean.Cut("GPT has too little left.")
        paid = not plan_only and on_credit(s)
        if other := checker(T, s, beside, kept, requested, paid):
            return other, paid
        raise clean.Cut("No other AI can check the repairs now.")

    def plans(beside):
        who, paid = ready(beside)
        return [] if paid else [who]  # only plans have to leave room for a film

    try:
        save(T, s, data)
        while True:
            s.check_stop()
            if alone:
                rows = [f for f in todo(s, data, small) if f["id"] in run["ids"] and f["id"] not in seen]
            else:
                rows = waiting(s, data)
            if not rows:
                break
            f, i = rows[0], rows[0]["id"]
            repair_now = alone or "retry" in pending[i]
            clean.place(T, s, head is None and not run["night"], ready=plans)
            try:
                beside = len(T.at_work()) - 1
                who, paid = ready(beside)
                if head is None:
                    if not alone:
                        s.settle()
                        s.commit("edits by hand")
                    head = s.head()
                    # The study may have moved by hand while we waited for a place.
                    first = next((x["ref"] for x in pending.values() if x.get("ref")), None)
                    if first and s.git("rev-parse", first + "^").strip() != head:
                        rebuild(s, data, head)
                        save(T, s, data)
                        continue
                if head != read_at:
                    read_at, files = head, clean.code_of(s)
                    live = current(s, head) if alone else head
                    keep, done = clean.kept_files(s, files), clean.finished(s, files)
                    if live != head:
                        keep = sorted(set(keep) | set(clean.kept_files(s, clean.code_of(s, live))))
                s.check_results()
                before, began = {} if paid else T.readings([who]), time.time()
                if s.head() != head:
                    raise clean.Cut("The study changed while the clean-up ran.")
                p = {"t": began, "fixed": [], "gone": [], "person": [], "decided": [], "added": [], "recounts": [], "back": ""}
                run["passes"].append(p)
                if alone:
                    if (i not in data["sorted"] and i not in data["gone"]) or clean.old_question(data["person"].get(i)):
                        batch = rows[:clean.BATCH]
                        handled = sort(T, s, data, p, batch, live)
                        seen.update(x["id"] for x in batch if x["id"] not in handled)
                    else:
                        batch = together(rows, data)
                        repair(T, s, data, batch, tip(data) or head, keep, done)
                        if len(batch) == 1 or i in pending:
                            seen.update(x["id"] for x in batch)
                elif repair_now:
                    repair(T, s, data, [f], head, keep, done)
                    rebuild(s, data, head)
                else:
                    try:
                        head = check(T, s, data, run, p, rows, who, keep, done, paid)
                    except T.credit.Refused:
                        # The reservation or request failed after selection. Start
                        # the check afresh, with all the usual plan and place tests.
                        run["passes"].pop()
                        plan_only = True
                        continue
                    plan_only = False
                p["end"] = time.time()
                save(T, s, data)
                s.save()
                if not paid:
                    s.note_drops(before, began, beside > 0, clean=True)
            finally:
                s.line.leave()
            s.check_stop()
            if (kept or run["night"]) and (not alone or len(seen) >= clean.BATCH):
                break
        run["why"] = "prepared" if alone else "checked"
    except (clean.Cut, T.Unavailable, SystemExit) as e:
        data = clean.read(s.meta)  # only finished steps count
        run = data["runs"][-1]
        run.update(why="stop" if isinstance(e, SystemExit) else "cut", reason=str(e)[:300] if not isinstance(e, SystemExit) else "")
        s.save()
        raise
    finally:
        if run["why"]:
            run["waiting"] = {i: clean.waits(x) for i, x in data["pending"].items() if i in run["ids"]}
            run["ended"] = time.time()
            save(T, s, data)
    T.say(f"clean-up: finished. {clean.current_report(s, run, data)['says']}")
