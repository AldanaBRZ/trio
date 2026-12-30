"""Studio's optional loop worker. Studio owns the edit lock, cancellation and queue.
All generation goes through Studio. Only local analysis uses the draft FFmpeg helper.
"""
import concurrent.futures as cf
import fcntl
import os
from pathlib import Path
import re
import secrets
import temporary
import threading
import time

import draft
import film_time
import hand
import loop
import media
from makers import MAKERS, scenes
from studio import Closing, NoLine, TEAM, key, read, write


def local_available(s, m):
    return bool(s.card) or (m.TOOL in scenes.TOOLS and m.TOOL not in scenes.CARD)


def catalogue(s, d):
    """Check capabilities, never open a tool. Stable aliases hide plan names from writers."""
    previous, times, account = s.choices(), draft.TIMES | s.times(), s.google.state()
    writers = [d["authors"][a] for a in loop.team(d)]
    allowed = [m for m in MAKERS.values() if m.MAKES != "scene" and s.offers(m) and
               (m.RUNS == "pc" and local_available(s, m) or m.RUNS == "plan" and s.call and m.AI in writers or m.RUNS == "money" and not d.get("batch"))]
    # Reviewers get the same list as the proposer, minus any tools since
    # withdrawn. Keep the display names for the conversation after restart.
    if "tool_ids" not in d:
        d["tool_ids"] = {m.KEY: f"t{i}" for i, m in enumerate(allowed, 1)}
        d["tool_names"] = {d["tool_ids"][m.KEY]: m.NAME for m in allowed}
    ids = d["tool_ids"]
    allowed = [m for m in allowed if m.KEY in ids]
    out = {}
    for k, p in d["pieces"].items():
        kind, seconds = p["kind"], p["seconds"]
        tools = {}
        for m in allowed:
            if kind == "moving":
                if m.KEY != "remotion-clip":
                    continue
            elif m.MAKES != kind or getattr(m, "TOOL", "") == "remotion" and f'{p["shot"]}-moving' in d["pieces"]:
                continue
            if kind == "voice" and getattr(m, "LANG", "") and p["lang"] != m.LANG:
                continue
            tool = dict(key=m.KEY, name=m.NAME, runs=m.RUNS, preferred=previous.get(kind) == m.KEY)
            if m.RUNS == "money":
                if kind == "clip" and d["brief"]["format"] == "1:1":
                    continue
                price = m.cost({"seconds": seconds})
                if price > account["limit"] - account["spent"] + 1e-9:
                    continue
                tool["price"] = price
            elif m.RUNS == "pc":
                cost = times[m.KEY] * scenes.share(m.MAKES, seconds) if m.KEY in scenes.KEYS else draft.cost(kind, seconds, times)
                tool["seconds"] = max(1, round(cost))
            else:
                tool["seconds"] = 120
            tools[ids[m.KEY]] = tool
        # The existing drop area accepts pictures, clips (including titles)
        # and audio files. No third-party website or subscription is presumed.
        file_kind = {"voice": "sound", "music": "sound", "moving": "clip"}.get(kind, kind)
        if file_kind in hand.KINDS.values():
            tools["hand"] = dict(key="hand", name="Your own file", runs="hand", seconds=600)
        def order(i):
            return ("pc", "plan", "hand", "money").index(tools[i]["runs"]), not tools[i].get("preferred")
        out[k] = {i: tools[i] for i in sorted(tools, key=order)}
    return out


class FilmLoop:
    ACTIONS = ("loop-start", "loop-resume", "loop-pause", "loop-tell", "loop-nudge", "loop-done")

    def __init__(self, studio):
        self.s = studio
        self.data = None

    def path(self, ident, run):
        return self.s.folder(ident) / f"loop-{key(run)}.json"

    def load(self, ident, run):
        d = read(self.path(ident, run))
        if d["version"] not in (1, loop.VERSION) or (d["id"], d["run"]) != (ident, run) or not set(d["authors"].values()) <= set(TEAM):
            raise ValueError("This film plan needs a different version of Studio.")
        if d["status"] in ("paused", "stopped", "limit"):
            loop.check_proposals(d)  # Older plans could offer Continue with no writers left.
        return d

    def history(self, ident):
        return [p.stem[5:] for p in sorted(self.s.folder(ident).glob("loop-*.json"),
                    key=lambda p: p.lstat().st_mtime_ns, reverse=True)
                if not p.is_symlink() and re.fullmatch("loop-[a-f0-9]{16}", p.stem)]

    def uploads(self, d):
        out = {}
        for x in self.s.media(self.s.folder(d["id"]), include_loop=True):
            if x.get("loop") == d["run"] and x.get("hand") and x["state"] == "done":
                out.setdefault(x["piece"], x["id"])
        return out

    def upload(self, q, film):
        d = self.load(film["id"], q["loop"])
        p = d["pieces"].get(q.get("piece")) if isinstance(q.get("piece"), str) else None
        if not p or not p.get("bring") or d["status"] != "your turn" or (self.s.folder(film["id"]) / "media").is_symlink():
            raise ValueError("Choose a missing piece of a finished turn.")
        return p

    def get(self, ident, run):
        if run == "estimate":
            return {"estimate": self.estimate(ident)}
        runs = self.history(ident)
        if run == "latest":
            if not runs:
                return {"loop": None, "estimate": self.estimate(ident)}
            run = runs[0]
        d = self.load(ident, run)
        folder = self.s.folder(ident)
        files = list(folder.iterdir())
        if not (folder / "media").is_symlink() and (folder / "media").is_dir():
            files.extend((folder / "media").iterdir())
        size = sum(p.stat().st_size for p in files if not p.is_symlink() and p.is_file())
        gaps = {w["film"]: loop.gaps(d, w) for w in d["watches"]}
        return {"loop": d, "runs": runs, "bytes": size, "uploads": self.uploads(d),
                "gaps": gaps or {"current": loop.gaps(d)},
                "estimate": film_time.estimate(d, self.s.times())}

    def estimate(self, ident):
        film = read(self.s.folder(ident) / "film.json")
        d = loop.new(film, {}, dict(minutes=1, week=1))
        return film_time.estimate(d, self.s.times())

    def save(self):
        d = self.data
        now = time.time()
        if d.get("since") is not None:
            spent = max(0, now - d["since"])
            d["elapsed"] += spent
            times = d.setdefault("spent", {})
            times[self.phase] = times.get(self.phase, 0) + spent
            d["since"] = now
            self.progress()  # so that the furthest point of the bar is on disk too
        write(self.path(d["id"], d["run"]), d)

    def control(self, q):
        s, d = self.s, self.data
        if not d or (key(q.get("id")), key(q.get("round"))) != (d["id"], d["run"]):
            raise ValueError("That film plan is no longer running.")
        if d["status"] != "working" and not (d["status"] in ("paused", "limit") and q["do"] == "stop"):
            raise ValueError("That film plan is no longer running.")
        if q["do"] == "loop-tell":
            if d.get("batch") or d["step"] >= 4:
                raise ValueError("Keep that thought for your turn.")
            loop.tell(d, q)
        elif q["do"] == "stop":
            d.update(status="stopped", reason="You stopped the plan. The work so far is saved.")
            s.active["step"] = "Stopping"
            s.cancel.set()
        else:
            d.update(status="paused", reason="Paused. The work so far is saved.")
            s.active["step"] = "Pausing after this request"
        self.save()
        return {}

    def start(self, film, q=None, restart=None, *, batch=None, direction=None, jobs=None):
        """Called under both Studio locks. plan.json is just the normal restart pointer."""
        s, ident = self.s, film["id"]
        if s.active or not restart and s.kept.exists():
            raise ValueError("One Studio round is already running.")
        if restart:
            job = read(s.kept)
            if (job.get("id"), job.get("round")) != (ident, restart):
                return
            d = self.load(ident, restart)
            if job.get("batch") != d.get("batch"):
                raise ValueError("This film belongs to a different plan.")
        else:
            if q["do"] == "loop-done":
                d = self.load(ident, q.get("round"))
                if d["status"] not in ("your turn", "limit") or not d["watches"]:
                    raise ValueError("Wait for your turn first.")
                if q.get("film"):
                    if key(q["film"]) not in {w["film"] for w in d["watches"]}:
                        raise ValueError("Choose one of this turn’s films.")
                    d["best"] = q["film"]
                d.update(status="done", reason="It is done.")
                write(self.path(ident, d["run"]), d)
                return {"round": d["run"]}
            if q.get("included_only") is not True:
                raise ValueError("Check subscription sign-ins and disable paid overages first.")
            if q["do"] == "loop-start":
                d = loop.new(film, s.same(ident), q)
                if batch:
                    d["batch"] = batch
                    d["brief"]["project direction"] = direction
                    d["focus"] = {a: jobs[ai] for a, ai in d["authors"].items()}
            else:
                d = self.load(ident, q.get("round"))
                fresh = q["do"] == "loop-resume" and d["status"] == "limit" and (d.get("through") or q.get("make") is True)
                d.pop("batch", None)  # a later yes is for this film alone
                if q["do"] == "loop-nudge":
                    if d["status"] not in ("your turn", "done", "limit"):
                        raise ValueError("Choose a finished turn.")
                    message = key(q.get("message"))
                    for run in self.history(ident):
                        existing = self.load(ident, run)
                        if existing["nudges"] and existing["nudges"][-1]["id"] == message:
                            previous = existing["nudges"][-1]
                            if previous["parent"] != d["run"] or previous["text"] != q.get("text"):
                                raise ValueError("That message number is already in use.")
                            return {"round": run}
                    provided = self.uploads(d)
                    d = loop.branch(d, q)
                    d.update(provided=provided, film_version=film["version"])
                elif d["status"] == "ready to make":
                    d.update(version=loop.VERSION, through=True, settled=True, orders=[])
                elif d["status"] not in ("paused", "stopped", "limit"):
                    raise ValueError("That plan cannot be continued.")
                elif q.get("make") is True:
                    d.update(through=True, version=loop.VERSION)
                    d.setdefault("orders", [])
                if d.get("through"):
                    self.carry_usage(d)
                limits = loop.limits(q if fresh or "week" in q or "minutes" in q else d["limits"])
                if fresh:
                    # Older files do not say whether the last request was counted.
                    d.setdefault("unmeasured", list(d["usage"]))
                    d.setdefault("earlier", []).append(dict(elapsed=d["elapsed"], limits=d["limits"],
                                                            usage=d["usage"].copy(), unmeasured=d["unmeasured"].copy()))
                    d.update(base_time=d["elapsed"], base_week={a: x["used"] for a, x in d["usage"].items()},
                             new_reading=True, usage={a: x.copy() for a, x in d["usage"].items()})
                    if d["step"] == 5 and loop.unfinished(d):
                        d["step"] = 4
                d.pop("pace", None)
                d.pop("shorten", None)
                # The debate can move to another writer. For a lost final cut
                # or tool choice, finish from saved work even on an older plan.
                if d["step"] < 4 and d["requests"]:
                    last = d["requests"][-1]
                    if (last["phase"] in ("decide", *loop.TOOLS) and last["state"] == "unknown"
                            and last["by"] in loop.team(d)):
                        d["shorten"] = True
                d.update(limits=limits, status="working", reason="")
                if d["elapsed"] >= film_time.end(d):
                    raise ValueError("Allow more time to continue this film.")
                if any(x["used"] - d.get("base_week", {}).get(a, 0) >= limits["week"] for a, x in d["usage"].items()):
                    raise ValueError("Allow more of the week to continue this film.")
        if (s.folder(ident) / "media").is_symlink():
            raise ValueError("Check the film’s media folder.")
        if film["version"] != d["film_version"]:
            raise ValueError("This brief has changed. Start a new plan for it.")
        s.problem, s.seen = "", (0, {})
        s.cancel.clear()
        active = dict(id=ident, round=d["run"], version=film["version"], title=film["title"],
                      waiting=True, loop=True, step="Waiting for Research")
        if "batch" in d:
            active["batch"] = d["batch"]
        # Two page servers may see the same restart pointer before either
        # has reached turn(). Keep it locked, including while waiting.
        if not restart:
            write(self.path(ident, d["run"]), d)
            write(s.kept, active)
            created = s.kept.lstat()
        owner = None
        try:
            owner = s.kept.open("r")
            try:
                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                owner.close()
                return
            self.data = d
            self.phase = "waiting"
            if d["requests"] and d["requests"][-1]["state"] == "pending":
                loop.finish(d, unknown=True, interrupted=True)
            if restart and d.get("since") is not None and d["status"] == "working":
                wait = max(0, time.time() - d["since"])
                d["elapsed"] += wait
                spent = d.setdefault("spent", {})
                spent["waiting"] = spent.get("waiting", 0) + wait
            if d.get("through"):
                self.recover()
                if "pace" not in d:
                    d["pace"] = film_time.budget(d, s.times())
            if restart and d.get("batch"):
                s.desk.restarting(d)
            d["since"] = time.time()
            self.save()
            if d["status"] != "working":
                owner.close()
                s.kept.unlink(missing_ok=True)
                self.data = None
                if "batch" in d:
                    s.desk.finished(d)
                return
            s.active = active
            s.thread = threading.Thread(target=self.worker, args=(owner,), daemon=True)
            s.thread.start()
        except BaseException:
            if owner:
                owner.close()
            s.active = s.thread = self.data = None
            if not restart and s.kept.is_file():
                current = s.kept.lstat()
                if os.path.samestat(created, current) and created.st_mtime_ns == current.st_mtime_ns:
                    s.kept.unlink()
            raise
        return {"round": d["run"]}

    def left(self):
        d = self.data
        deadline = film_time.end(d)
        if self.phase in ("plan", "pieces") and d.get("pace"):
            deadline = d["pace"][self.phase]
        return deadline - d["elapsed"] - max(0, time.time() - d["since"])

    def minutes(self, maximum):
        self.check()
        return min(maximum, max(.001, self.left() / 60))

    def cancel_order(self):
        # Stop the whole wave at its deadline without cancelling the local cut.
        with self.s.guard:
            return self.s.cancel.is_set() or self.data["status"] == "limit" or self.left() <= 0

    def begin_cut(self):
        self.phase = "cut"
        self.cut_until = time.time() + 90

    def check(self):
        with self.s.guard:
            self.s.check()
            d = self.data
            if d["status"] != "working" and not (self.phase == "cut" and d["status"] == "limit"):
                raise InterruptedError()
            if self.phase == "cut":
                if time.time() >= self.cut_until:
                    d.update(status="limit", reason="Cutting reached 90 seconds. Everything so far is saved.")
                    raise InterruptedError()
                return
            if d["elapsed"] + max(0, time.time() - d["since"]) >= film_time.end(d):
                d.update(status="limit", reason="This film reached its time limit. Everything so far is saved.")
                raise InterruptedError()
            if self.phase == "pieces" and self.left() <= 0:
                d["pace"]["ran_out"] = True
                d.update(status="limit", reason="Time for making pieces ran out. Everything so far is saved.")
                raise InterruptedError()

    def measure(self, final=False):
        """Fetch reserves and weekly percentages together, outside the UI lock.
        Count decreases only. A weekly reset cannot give a film its allowance back."""
        s, d, weeks = self.s, self.data, {}
        letters = [] if final else loop.team(d)
        pending = d.get("unmeasured", [])
        readings = list(dict.fromkeys([*letters, *pending]))
        on = s.desk.team()
        if not final and d.get("batch") and not set(d["authors"].values()) <= set(on):
            with s.guard:
                self.check()
                d.update(status="paused", reason="The team changed. Check who is on before continuing.")
                raise InterruptedError
        s.stage("Checking what is left")
        no = s.budget([d["authors"][a] for a in readings if d["authors"][a] in on], weeks=weeks) or {}
        with s.guard:
            stop = ""
            fresh = d.pop("new_reading", False)
            for a in readings:
                ai = d["authors"][a]
                left = weeks.get(ai)
                valid = type(left) in (int, float) and 0 <= left <= 100
                if valid:
                    usage = d["usage"].setdefault(a, dict(left=left, used=0))
                    drop = 0 if fresh and a not in pending else max(0, usage["left"] - left)
                    usage.update(used=round(usage["used"] + drop, 6), left=left)
                    if a in pending:
                        pending.remove(a)
                        if fresh:
                            # The last request ended at the deadline. Account for it
                            # before starting the allowance just confirmed on Continue.
                            d["earlier"][-1]["usage"][a] = usage.copy()
                            d["earlier"][-1]["unmeasured"] = pending.copy()
                            d["base_week"][a] = usage["used"]
                    if usage["used"] - d.get("base_week", {}).get(a, 0) >= d["limits"]["week"]:
                        stop = f"This film reached its limit for {scenes.NAMES[ai]}'s week. Everything so far is saved."
                if a in letters and (ai in no or not valid or ai not in on):
                    why = "This AI is switched off." if ai not in on else no.get(ai) or "The week's allowance could not be read."
                    if ai in on or d["requests"] or d.get("nudges") or d.get("batch"):
                        stop = stop or why
                    else:
                        loop.exclude(d, a, why)
            if final:
                return
            self.check()
            if stop:
                d.update(status="limit", reason=stop)

    def room(self, seconds):
        """Do not start a job that would run past the limit at its measured speed."""
        self.check()
        d = self.data
        if seconds and seconds > self.left():
            if self.phase == "pieces":
                d["pace"]["ran_out"] = True
            d.update(status="limit", reason="Too little time left at the last measured speed. Everything so far is saved.")
            raise InterruptedError()

    def furthest(self, part, share):
        """A lost answer or a remake adds steps, but the bar never goes back, also after a restart."""
        shown = self.data.setdefault("shown", {})
        shown[part] = max(shown.get(part, 0), share)
        return shown[part]

    def progress(self):
        d = self.data
        if d["step"] >= 4:
            # No estimate for unknown remakes or review. Show the measured time
            # for this kind of piece only while it is being made.
            order = next((o for o in reversed(d.get("orders", [])) if o["state"] in ("sent", "pending")), None)
            if not order or not order.get("estimate"):
                return {}
            n = sum(p["state"] in ("kept", "needs") for p in d["pieces"].values())
            total = len(d["pieces"]) + 1
            return dict(step=n+1, of=total, done=self.furthest("make", n/total),
                        end=round(max(time.time()+1, order["time"] + order["estimate"])))
        finished = [r for r in d["requests"] if r["state"] == "done"]
        if not finished:
            return {}
        writers = loop.team(d)
        n = len(writers)
        done = sum(r["by"] in writers for r in finished)
        gone_by = len(finished) - done  # answers of an AI that is out now: the bar never goes back
        total = max(done + 1, n * 5 + 2) + gone_by
        done += gone_by
        # Include the time spent reading the plans. An open request taking
        # longer than usual pushes the end forward, like a Studio draft.
        elapsed = finished[-1].get("elapsed", d["elapsed"])
        average = (elapsed - d.get("prior_elapsed", 0)) / len(finished)
        gone = d["elapsed"] + max(0, time.time() - d["since"]) - elapsed
        return dict(step=done + 1, of=total, done=self.furthest("plan", round(done / total, 3)),
                    end=round(time.time() + (total - done) * average - min(gone, average * .9)))

    def carry_usage(self, d):
        """Starting from an older cut must not roll back this film's counters."""
        lineage = d["nudges"][0]["parent"] if d["nudges"] else d["run"]
        unknown = []
        for run in self.history(d["id"]):
            later = self.load(d["id"], run)
            if (later["nudges"][0]["parent"] if later["nudges"] else run) == lineage:
                if later["elapsed"] > d["elapsed"]:
                    d.update(usage=later["usage"], elapsed=later["elapsed"], unmeasured=later.get("unmeasured", []))
                # Even a fork from *before* a lost order must not resend it.
                for o in later.get("orders", []):
                    if o["runs"] == "plan" and o["state"] in ("sent", "unknown"):
                        unknown.append([o["maker"], o["shot"], o["text"]])
        d["unknown_orders"] = unknown
        if d.get("routing"):
            d["prior_elapsed"] = d["elapsed"]

    def entries(self):
        return {x["id"]: x for x in self.s.media(self.s.folder(self.data["id"]), include_loop=True)}

    def dispatch(self, ident):
        """Under the Studio guard, immediately before Studio.one calls a plan."""
        self.check()
        o = next((x for x in self.data["orders"] if x["id"] == ident), None)
        if (not o or o["state"] != "pending" or o["runs"] != "plan"
                or MAKERS[o["maker"]].RUNS != "plan"):
            raise ValueError("This order is no longer waiting.")
        if MAKERS[o["maker"]].AI not in self.s.desk.team():
            raise ValueError("This AI is switched off.")
        self.check()
        o["state"] = "sent"
        self.data.setdefault("unmeasured", []).append(o["by"])
        self.save()
        try:
            self.check()  # Saving the order can itself use up the remaining time.
        except InterruptedError:
            o["state"] = "interrupted"
            self.data["unmeasured"].pop()
            raise

    def recover(self):
        d = self.data
        if d.get("joining"):
            if x := self.entries().get(d["joining"]):
                loop.joined(d, x["id"], notes=x["why"], **d.get("joining_details", {}))
            d.pop("joining_details", None)
            del d["joining"]
        for o in d.get("orders", []):
            if o["state"] not in ("pending", "sent"):
                continue
            x = self.entries().get(o["id"])
            if x or o["state"] == "sent":
                self.receive(o, x)
            else:
                o["state"] = "interrupted"  # local work, or never sent

    def receive(self, o, entry):
        d, k = self.data, o["piece"]
        p = d["pieces"][k]
        state = entry["state"] if entry else "unknown"
        if o["state"] == "sent" and state == "stopped":
            state = "unknown"
        o.update(state=state, took=round(max(0, time.time() - o["time"]), 2))
        if state != "done":
            why = ("Outcome unknown. Not sent again." if state == "unknown" else
                   (entry or {}).get("why") or "This piece could not be made.")
            o["why"] = why
            p["blocked"] = True
            if state == "unknown" and o["runs"] == "plan":
                d.setdefault("unknown_orders", []).append([o["maker"], o["shot"], o["text"]])
            loop.missing(d, k, why)
            p.pop("scene", None)
            if (o["makes"] == "scene" or o.get("scene")) and p["kind"] == "picture" and loop.paired(d, k) and not p.get("take"):
                other = f'{p["shot"]}-clip'
                if not d["pieces"][other].get("scene") and other not in d.get("provided", {}):
                    d["pieces"][other]["blocked"] = True
                    loop.missing(d, other, why)
        elif o["makes"] == "scene":
            p["scene"] = o["id"]
        else:
            p.pop("scene", None)
            p.pop("new_picture", None)
            loop.made(d, k, o["id"], o["name"], o["by"], seconds=entry.get("seconds"),
                      scene=o.get("scene"), of=o.get("of"), took=o["took"], tool=o["maker"], sent_text=o["text"],
                      **{f: o[f] for f in ("moment", "paired") if f in o})

    def film(self):
        d = self.data
        return dict(d["brief"], id=d["id"], cut=d["cut"], loop=True)

    def before_piece(self):
        # Even opening a local model can take minutes. Read the plans again
        # after it opens, before submitting the job.
        self.measure()
        with self.s.guard:
            o = self.data["orders"][-1] if self.data["orders"] else {}
            self.room(o.get("estimate") if o.get("state") == "pending" else None)

    def local(self, film, step, order):
        """Use Studio.open for one job. Release the card even for a failed open."""
        s, tool, failed = self.s, draft.tool(step), {}
        if tool in scenes.TOOLS and tool not in scenes.CARD:
            s.line = NoLine()
        else:
            s.queue(self.check)
        try:
            self.measure()  # the wait for the card may have been long
            self.check()
            def left():
                if failed or "words" in order or step[0] != "words" and order["id"] in self.entries():
                    return []
                return [step]
            with temporary.directory(prefix="trio-pc-") as tmp:
                s.open(film, tool, Path(tmp), left, failed, [order])
        finally:
            s.line.leave()

    def needs_scene(self, k):
        d = self.data
        return (d["table"][k]["tool"] in scenes.KEYS and k not in d.get("provided", {})
                and not loop.scene_for(d, k))

    def make(self, k):
        """Only writing can fan out. One saved order per shot and one per writer."""
        d = self.data
        if not self.needs_scene(k):
            with self.s.guard:
                job = self.order(k)
            if job:
                self.run_order(*job)
            return
        writers = loop.team(d)
        old = loop.earlier_scene(d, k)
        chooser = old["by"] if old else d["table"][k]["chooser"]
        writers.sort(key=lambda a: a != chooser)
        jobs, shots = [], set()
        with self.s.guard:
            for other in dict.fromkeys([k, *d["pieces"]]):
                p = d["pieces"][other]
                if (p["shot"] in shots or p["state"] != "todo" or other in d["pace"]["skip"]
                        or not loop.can_remake(d, other) or not self.needs_scene(other)):
                    continue
                # Never write for an unseen opening, nor for both halves of a shot.
                if other != k and (1 in shots or p["shot"] == 1 or p.get("take") or p["kind"] == "clip" and loop.paired(d, other)):
                    continue
                if job := self.order(other, writers[len(jobs)], optional=bool(jobs)):
                    jobs.append(job)
                    shots.add(p["shot"])
                if p["shot"] == 1 or len(jobs) == len(writers):
                    break
        if jobs:
            with cf.ThreadPoolExecutor(max_workers=len(jobs)) as pool:
                tasks = [pool.submit(self.run_order, *job) for job in jobs]
                for task in tasks:
                    task.result()

    def order(self, k, writer=None, optional=False):
        d, s = self.data, self.s
        p, row = d["pieces"][k], d["table"][k]
        if take := d.get("provided", {}).get(k):
            x = self.entries().get(take)
            if (x and x["state"] == "done" and x.get("hand") and x["shot"] == p["shot_id"]
                    and x.get("piece", "").partition("-")[2] == k.partition("-")[2]):
                loop.made(d, k, take, x["name"], seconds=x.get("seconds"))
                return
            return loop.missing(d, k, "Please bring this file again.")
        # Check the real maker again at use time, including on an old plan.
        m = MAKERS.get(row["tool"])
        kind = "clip" if p["kind"] == "moving" else p["kind"]
        if (not m or m.RUNS not in ("pc", "plan") or m.RUNS != row["runs"] or not s.offers(m)
                or m.MAKES != kind or m.RUNS == "pc" and not local_available(s, m)
                or kind == "voice" and m.LANG != p["lang"]):
            return loop.missing(d, k, "The planned tool is unavailable.")
        scene, by = loop.scene_for(d, k), None
        if writer:
            m = next(w for w in scenes.WRITERS if w.NEEDS == m.TOOL and w.AI == d["authors"][writer])
        elif m.KEY in scenes.KEYS:
            by = next((o["by"] for o in d["orders"] if o["id"] == scene), None)
            if not by:
                by = next((v["by"] for piece in d["pieces"].values() for v in piece["versions"]
                           if v.get("scene") == scene), row["chooser"])
        if m.AI:
            by = next((a for a in loop.team(d) if d["authors"][a] == m.AI), None)
            if not by or (m.MAKES != "scene" and not s.call) or not s.offers(m):
                return loop.missing(d, k, "That subscription is unavailable.")
        wording = p["wording"]
        if writer and p["kind"] == "picture" and loop.paired(d, k):
            clip = d["pieces"][f'{p["shot"]}-clip']
            if clip["wording"] != wording:
                wording = clip["wording"] + "\nOpening frame: " + wording
        if p.get("wishes") and p["kind"] in ("clip", "sound", "music"):
            wording += "\nWishes: " + " ".join(x["change"] for x in p["wishes"])
        o = dict(id=secrets.token_hex(8), piece=k, maker=m.KEY, shot=p["shot_id"], makes=m.MAKES,
                 by=by, runs=m.RUNS, name=m.NAME, text=wording, loop=d["run"], time=time.time())
        if writer and (old := loop.earlier_scene(d, k)):
            o.update(was=old["scene"], wish=loop.anonymous(d, wording))
        elif writer and p["shot"] > 1:
            for source in ("clip", "picture", "moving"):
                first = d["pieces"].get("1-" + source)
                if first and first.get("take"):
                    v = loop.version(first, first["take"])
                    if v.get("scene") and d["table"]["1-" + source]["tool"].startswith(m.NEEDS + "-"):
                        o["reference"] = v["scene"]
                        break
        if scene and m.KEY in scenes.KEYS:
            o.update(scene=scene, paired=loop.paired(d, k))
            if kind == "clip" and o["paired"]:
                o["of"] = d["pieces"][f'{p["shot"]}-picture'].get("take")
            if kind == "picture":
                o["moment"] = "First frame, 0 seconds"
        elif m.MAKES == "clip" and m.RUNS == "pc":
            o["of"] = d["pieces"].get(f'{p["shot"]}-picture', {}).get("take")
            if not o["of"]:
                return loop.missing(d, k, "There is no picture to move.")
        film = self.film()
        plan = dict(d["cut"], shots=[dict(x) for x in d["cut"]["shots"]])
        film["cut"] = plan
        if p["shot"]:
            plan["shots"][p["shot"] - 1][m.FROM] = wording
        else:
            plan["music"] = wording
        # Keep maker prompts anonymous too. Local voices need the exact script.
        if m.RUNS == "plan":
            for shot in plan["shots"]:
                for field in ("shot", "voice", "fx"):
                    shot[field] = loop.anonymous(d, shot[field])
            o["text"] = loop.anonymous(d, o["text"])
            same = {w.KEY for w in scenes.WRITERS if w.NEEDS == m.NEEDS} if writer else {m.KEY}
            if any(tool in same and shot == o["shot"] and text == o["text"]
                   for tool, shot, text in d.get("unknown_orders", [])):
                p["blocked"] = True
                return loop.missing(d, k, "An earlier order has an unknown outcome. Not sent again.")
        times = s.times()
        if m.RUNS == "pc":
            estimate = times.get(m.KEY if m.KEY in scenes.KEYS else m.MAKES)
            if estimate:
                estimate *= scenes.share(kind, p["seconds"]) if m.KEY in scenes.KEYS else draft.cost(kind, p["seconds"], {kind: 1})
        else:
            estimate = next((x["took"] for x in reversed(d["orders"])
                             if x["maker"] == m.KEY and x["state"] == "done"), None)
        # A first scene can try with the time left. Don't risk an extra
        # writer on a short wave when we have no timing for that writer.
        if optional and (estimate if estimate is not None else film_time.SCENE) > self.left():
            return
        self.room(estimate)
        order = dict(o, state="pending", estimate=estimate)
        d["orders"].append(order)
        self.save()
        return film, o, order

    def run_order(self, film, o, order):
        s = self.s
        if o["runs"] == "pc":
            self.local(film, (o["makes"], o["shot"], o["maker"]), o)
        else:
            s.one(film, o, "")
        with s.guard:
            self.receive(order, self.entries().get(o["id"]))
            self.save()

    def join(self, partial=False):
        d, s, have = self.data, self.s, self.entries()
        if d["watches"] and d["pace"].get("skip"):
            last = d["watches"][-1]
            if last["takes"] == loop.selected(d) and last["cut"] == d["cut"]:
                with s.guard:
                    self.check()
                    d.update(status="limit", reason="The draft is unchanged. Allow more time for the missing pieces.")
                return
        film = self.film()
        lang = draft.languages(film)[0]
        chosen = []
        for k, p in d["pieces"].items():
            if not (x := have.get(p.get("take"))):
                continue
            # draft.parts normally finds the latest matching take. Pin the
            # exact selections instead, without changing the saved originals.
            v = loop.version(p, x["id"])
            kind = p["kind"]
            if kind == "voice" and p["lang"] != lang:
                continue
            shot = d["cut"]["shots"][p["shot"] - 1]
            direction = d["cut"]["music"] if not p["shot"] else shot[{"voice": "voice", "sound": "fx"}.get(kind, "shot")]
            chosen.append(dict(x, makes=kind, text=direction, words=v.get("evidence", {}).get("words"),
                               of=d["pieces"].get(f'{p["shot"]}-picture', {}).get("take")))
        included = [i for i, shot in enumerate(d["cut"]["shots"], 1)
                    if any(x.get("shot") == shot["id"] for x in chosen)
                    or not partial and f"{i}-picture" not in d["pace"]["skip"]]
        if not included:
            return
        film["cut"] = dict(d["cut"], shots=[d["cut"]["shots"][i-1] for i in included])
        for simple in (False, True):
            omitted = []
            if simple:
                # Use one visual per shot, preferring stills. Keep every original on disk.
                visuals = {}
                for kind in loop.VISUAL:
                    for x in chosen:
                        if x["makes"] == kind:
                            visuals.setdefault(x["shot"], x)
                chosen = list(visuals.values())
                included = [i for i in included if d["cut"]["shots"][i-1]["id"] in visuals]
                omitted = [k for k, take in loop.selected(d).items() if take and not any(x["id"] == take for x in chosen)]
                film.update(silent_draft=True, cut=dict(d["cut"], shots=[d["cut"]["shots"][i-1] for i in included]))
            s.stage("Joining the draft")
            with s.guard:
                self.check()
                d["joining_details"] = dict(included=included, partial=partial, draft=True, omitted=omitted)
                d["joining"] = ident = secrets.token_hex(8)
                self.save()
            try:
                s.finish(film, ident, dict(lang=lang, move=True, selected=chosen), {})
                break
            except ValueError as exc:
                with s.guard:
                    d.pop("joining", None)
                    d.pop("joining_details", None)
                if simple or not any(x["makes"] in loop.VISUAL for x in chosen):
                    with s.guard:
                        if d["status"] in ("working", "limit"):
                            d.update(status="paused", reason=str(exc))
                    return
        with s.guard:
            loop.joined(d, ident, notes=self.entries()[ident]["why"], **d.pop("joining_details"))
            del d["joining"]
            self.save()
            self.phase = "review"

    def analyse(self, entry, visual, sound, whole=False):
        """One set of small stills and one-second RMS levels, never raw logs.
        Save frame IDs separately, outside the data that task() anonymises."""
        s, d, info, stills = self.s, self.data, {}, []
        if "seconds" in entry:
            info["seconds"] = entry["seconds"]
        viewers = [a for a in loop.team(d) if d["authors"][a] in ("claude", "gpt")]
        with temporary.directory(prefix="trio-watch-") as tmp:
            folder = Path(tmp)
            data, mime = s.file(s.folder(d["id"]), entry["id"], False)
            name = "in." + ("mp3" if mime == "audio/mpeg" else entry["kind"])
            (folder / name).write_bytes(data)
            del data
            if visual and viewers:
                # Middle of equal intervals, up to 12 frames per film.
                length = info.get("seconds", 0)
                count = min(12, max(1, round(length))) if whole else 3 if length else 1
                for i in range(count):
                    self.check()
                    at = round((i + .5) * length / count, 3)
                    try:
                        draft.ffmpeg(["-ss", str(at), "-i", name, "-frames:v", "1",
                                      "-vf", "scale=480:480:force_original_aspect_ratio=decrease",
                                      "frame.png"], folder, self.check, 60)
                        frame = (folder / "frame.png").read_bytes()
                        (folder / "frame.png").unlink()
                        media.picture(frame)
                    except InterruptedError:
                        raise
                    except (OSError, ValueError):
                        break
                    ident = secrets.token_hex(8)
                    s.keep(d["id"], ident, "png", frame)
                    stills.append(ident)
                    info.setdefault("frames", []).append(at)
                if stills:
                    info["viewers"] = viewers
            if sound:
                self.check()
                try:
                    draft.ffmpeg(["-i", name, "-vn", "-af",
                                  "aresample=48000,asetnsamples=n=48000:p=0,astats=metadata=1:reset=1,"
                                  "ametadata=print:key=lavfi.astats.Overall.RMS_level:file=levels.txt",
                                  "-f", "null", "-"], folder, self.check, 180)
                    levels = (folder / "levels.txt").read_text(errors="replace")
                    values = re.findall(r"^lavfi.astats.Overall.RMS_level=(-inf|-?\d+(?:\.\d+)?)$", levels, re.M)
                    if values:
                        info["levels"] = [round(float(x), 1) if x != "-inf" else "silent" for x in values[:3700]]
                        info["unit"] = "RMS dBFS each second, starting at zero"
                except InterruptedError:
                    raise
                except (ValueError, OSError):
                    pass
        return info, stills

    def inspect(self, k):
        d, s = self.data, self.s
        p, v = d["pieces"][k], loop.current(d)
        s.stage("Checking the piece")
        speech = {}
        if p["kind"] == "voice" and s.card and s.has("whisper"):
            speech = {"id": v["take"], "shot": p["shot_id"]}
            self.local(self.film(), ("words", p["shot_id"], ""), speech)
        visual = p["kind"] in loop.VISUAL
        info, stills = self.analyse(self.entries()[v["take"]], visual, not visual)
        with s.guard:
            v.update(evidence=loop.evidence(p, info, speech.get("words")), stills=stills)

    def sample(self):
        d, have = self.data, self.entries()
        self.s.stage("Checking the film")
        w = d["watches"][-1]
        entry = have[w["film"]]
        info, stills = self.analyse(entry, True, True, True)
        info.update(language=entry["lang"], words=[], word_checks={}, starts=[])
        at = 0
        for i, shot in enumerate(w["cut"]["shots"], 1):
            if "included" in w and i not in w["included"]:
                continue
            info["starts"].append(round(at, 3))
            k = f'{i}-voice-{entry["lang"]}'
            length = shot["seconds"]
            if take := w["takes"].get(k):
                v = loop.version(d["pieces"][k], take)
                length = max(length, have[take]["seconds"] + .4)
                info["words"].extend([word, round(at+.2+a, 3), round(at+.2+b, 3)]
                                     for word, a, b in v["evidence"].get("words", ()))
                info["word_checks"][k] = v["evidence"].get("word_check", "No transcript")
            at += round(length * draft.FPS) / draft.FPS
        with self.s.guard:
            w.update(evidence=info, stills=stills)

    def frames(self, phase, a):
        d = self.data
        if phase not in ("compare", "watch", "vote"):
            return []
        x = loop.current(d) if phase == "compare" else d["watches"][-1]
        if a not in x["evidence"].get("viewers", []):
            return []
        frames = []
        for ident in x["stills"]:
            path = self.s.folder(d["id"]) / "media" / (key(ident) + ".png")
            if path.parent.is_symlink() or path.is_symlink() or path.stat().st_size > media.MOST["picture"]:
                raise ValueError("A still frame is unavailable.")
            body = path.read_bytes()
            media.picture(body)
            frames.append(body)
        return frames

    def shorten_plan(self):
        d = self.data
        if not loop.finish_planning(d):
            if d["status"] == "working":
                d.update(status="limit", reason="Planning ran out of time before a shot list was ready.")
            raise InterruptedError
        if d["step"] >= 4:
            return
        if not d["table"]:
            # Catalogue order prefers local tools. Never fall back to a paid order.
            for k, tools in catalogue(self.s, d).items():
                pick = next((x for x in tools.values() if x["runs"] in ("pc", "plan")), tools.get("hand"))
                if pick:
                    d["table"][k] = dict(pick, tool=pick["key"], why="Planning ended early. This tool is available.")
        d.update(step=3, settled=True, shortened=True)
        if d.get("through"):
            loop.prepare(d)

    def partial(self):
        """A reserve permits only the local cut. A slow piece can still leave time for review."""
        d = self.data
        with self.s.guard:
            if d["status"] != "limit" or d["step"] != 4 or self.phase == "cut":
                return
            self.recover()
            slow = d["pace"].get("ran_out")
            if d["checking"]:
                v = loop.current(d)
                p = d["pieces"][d["checking"]]
                if slow:
                    v.setdefault("evidence", loop.evidence(p, {}))
                    loop.compare(d, dict(by=None, reason="Time ran out before this check."))
                elif not p.get("take"):
                    p.update(take=v["take"], objection="This piece still needs a check.")
            if not any(loop.selected(d).values()):
                return
            if d["watches"] and d["watches"][-1]["takes"] == loop.selected(d):
                return
            if slow:
                d["pace"].setdefault("skip", {}).update({k: "Left for later." for k, p in d["pieces"].items()
                                                          if p["state"] == "todo"})
            self.save()
            self.begin_cut()
        self.join(partial=True)
        with self.s.guard:
            if slow and d["status"] == "limit" and d["step"] == 5 and self.left() > 0 and not self.s.cancel.is_set():
                d.update(status="working", reason="")
                self.save()
                return True

    def work(self):
        s, d = self.s, self.data
        s.chosen = s.models()
        actions = {"make": self.make, "inspect": self.inspect,
                   "join": lambda _: self.join(), "sample": lambda _: self.sample()}
        while True:
            self.check()
            self.measure()
            with s.guard:
                self.check()
                if (s.folder(d["id"]) / "media").is_symlink():
                    raise ValueError("Check the media folder.")
                routing = d.get("routing")
                if self.phase == "plan" and (d.pop("shorten", False) or
                                             d.get("pace") and self.left() < film_time.plan_request(d)):
                    if routing:
                        loop.route(d)
                    else:
                        self.shorten_plan()
                turn = loop.next_turn(d)
                if routing and d["step"] in (2, 3):
                    d["pace"]["plan"] = film_time.budget(d, s.times())["plan"]
                if d["step"] == 4 and d.get("pace") and film_time.needs_fit(d):
                    self.save()
                    times = s.times()
                    if "skip" not in d["pace"]:
                        d["pace"].update({k: v for k, v in film_time.budget(d, times).items() if k != "plan"})
                    film_time.fit(d, times)
                    turn = loop.next_turn(d)
                if not turn:
                    return
                phase, a = turn
                if phase == "join":
                    self.begin_cut()
                else:
                    self.phase = ("pieces" if phase in ("compare", "inspect", "make")
                                  else "review" if phase in ("sample", "watch", "vote") else "plan")
                self.check()
                if phase in actions:
                    self.save()
                else:
                    options = catalogue(s, d) if phase in loop.TOOLS else None
                    ai = d["authors"][a]
                    frames = self.frames(phase, a)
                    cap = 2 if phase == "compare" and d["pieces"][d["checking"]]["kind"] == "picture" else (
                        3 if phase in loop.LATER or phase in loop.TOOLS else 5)
                    minutes = self.minutes(cap)
                    prompt, field = loop.begin(d, turn, options)
                    d.setdefault("unmeasured", []).append(a)
                    s.active["step"] = f"{scenes.NAMES[ai]} · {loop.STAGES[phase]}"
                    self.save()  # includes the sent message IDs, before the one external call
                    try:
                        self.check()
                    except InterruptedError:
                        d["requests"].pop()  # still under the guard, definitely unsent
                        d["unmeasured"].pop()
                        raise
            if phase in actions:
                actions[phase](a)
                with s.guard:
                    self.save()
                    if phase == "join" and d["status"] != "working":
                        return
                continue
            raw, unknown, limited = None, False, False
            try:
                raw = s.generate(ai, prompt, field, frames, minutes=minutes)
            except Exception as e:  # only an answer that did arrive may be asked for again
                unknown = not getattr(e, "answered", False)
                limited = unknown and (isinstance(e, TimeoutError) or getattr(e, "at_limit", False))
            with s.guard:
                if options and not unknown:
                    now = catalogue(s, d)
                    options = {k: {i: x for i, x in tools.items() if i in options[k]} for k, tools in now.items()}
                clipped = self.phase == "plan" and self.left() <= 1
                if limited and self.phase == "plan" and not clipped and d["status"] == "working":
                    d.update(status="limit", reason="A planning request reached its limit. The work so far is saved.")
                loop.finish(d, raw, options, unknown, out_of_time=clipped, interrupted=s.cancel.is_set())
                d["requests"][-1]["elapsed"] = d["elapsed"] + max(0, time.time() - d["since"])
                self.save()

    def worker(self, owner):
        s, d = self.s, self.data
        try:
            with s.turn("wait", self.check):
                with s.guard:
                    self.check()
                    s.active.update(waiting=False)
                    self.save()
                    self.phase = "plan" if d["step"] < 4 or d.get("routing") else "review" if d["step"] == 5 else "pieces"
                try:
                    self.work()
                except InterruptedError:
                    if self.partial():
                        self.work()
                finally:
                    if d["status"] == "limit" and d.get("unmeasured"):
                        # Read only the outstanding balances, still inside our turn.
                        # A failed reading stays pending and must not hide the draft.
                        try:
                            self.measure(final=True)
                        except Exception:
                            pass
        except (InterruptedError, Closing):
            pass
        except Exception:
            with s.guard:
                d.update(status="paused", reason="Could not continue. Check the plans and the Studio folder.")
        finally:
            with s.guard, s.lock(s.root / ".edit"):
                try:
                    if d["status"] != "working" and d.get("through"):
                        self.recover()
                    self.save()
                    if d["status"] != "working":
                        s.kept.unlink(missing_ok=True)
                except (ValueError, OSError):
                    s.problem = "Could not save this plan. Check the Studio folder and available space."
                finally:
                    owner.close()
                    self.data = s.active = None
                if "batch" in d and not s.kept.exists():
                    try:
                        s.desk.finished(d)
                    except (ValueError, KeyError, OSError):
                        s.problem = "Could not continue the project. The saved films are safe."
