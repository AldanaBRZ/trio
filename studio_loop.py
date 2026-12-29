"""Studio's optional loop worker. Studio owns the edit lock, cancellation and queue.
All generation goes through Studio. Only local analysis uses the draft FFmpeg helper.
"""
import fcntl
import os
from pathlib import Path
import re
import secrets
import temporary
import threading
import time

import draft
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
            if d.get("through") and m.RUNS == "plan" and len(writers) == 2:
                # The other letter must be free to compare the result.
                a = d["decision"].get("proposer", d["decision"]["winner"])
                if a not in loop.team(d):
                    a = loop.team(d)[0]
                if m.AI != d["authors"][a]:
                    continue
            if kind == "moving":
                if m.KEY != "remotion-clip":
                    continue
            elif m.MAKES != kind or getattr(m, "TOOL", "") == "remotion":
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
        runs = self.history(ident)
        if run == "latest":
            if not runs:
                return {"loop": None}
            run = runs[0]
        d = self.load(ident, run)
        folder = self.s.folder(ident)
        files = list(folder.iterdir())
        if not (folder / "media").is_symlink() and (folder / "media").is_dir():
            files.extend((folder / "media").iterdir())
        size = sum(p.stat().st_size for p in files if not p.is_symlink() and p.is_file())
        return {"loop": d, "runs": runs, "bytes": size, "uploads": self.uploads(d)}

    def save(self):
        d = self.data
        now = time.time()
        if d.get("since"):
            d["elapsed"] += max(0, now - d["since"])
            d["since"] = now
            self.progress()  # so that the furthest point of the bar is on disk too
        write(self.path(d["id"], d["run"]), d)

    def control(self, q):
        s, d = self.s, self.data
        if not d or (key(q.get("id")), key(q.get("round"))) != (d["id"], d["run"]):
            raise ValueError("That film plan is no longer running.")
        if d["status"] != "working" and not (d["status"] == "paused" and q["do"] == "stop"):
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
                d.update(limits=loop.limits(q if "week" in q or "minutes" in q else d["limits"]), status="working", reason="")
                if d["elapsed"] >= d["limits"]["minutes"] * 60:
                    raise ValueError("Allow more time to continue this film.")
                if any(x["used"] >= d["limits"]["week"] for x in d["usage"].values()):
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
            if d["requests"] and d["requests"][-1]["state"] == "pending":
                loop.finish(d, unknown=True)
            if restart and d.get("since") and d["status"] == "working":
                d["elapsed"] += max(0, time.time() - d["since"])
            if d.get("through"):
                self.recover()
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

    def check(self):
        with self.s.guard:
            self.s.check()
            d = self.data
            if d["status"] != "working":
                raise InterruptedError()
            if d["elapsed"] + max(0, time.time() - d["since"]) >= d["limits"]["minutes"] * 60:
                d.update(status="limit", reason="This film reached its time limit. Everything so far is saved.")
                raise InterruptedError()

    def measure(self):
        """Fetch reserves and weekly percentages together, outside the UI lock.
        Count decreases only. A weekly reset cannot give a film its allowance back."""
        s, d, weeks = self.s, self.data, {}
        letters = loop.team(d)
        if d.get("batch") and not set(d["authors"].values()) <= set(s.desk.team()):
            with s.guard:
                self.check()
                d.update(status="paused", reason="The team changed. Check who is on before continuing.")
                raise InterruptedError
        s.stage("Checking what is left")
        no = s.budget([d["authors"][a] for a in letters], weeks=weeks) or {}
        with s.guard:
            self.check()
            stop = ""
            for a in letters:
                ai = d["authors"][a]
                left = weeks.get(ai)
                valid = type(left) in (int, float) and 0 <= left <= 100
                if valid:
                    usage = d["usage"].setdefault(a, dict(left=left, used=0))
                    usage.update(used=round(usage["used"] + max(0, usage["left"] - left), 6), left=left)
                    if usage["used"] >= d["limits"]["week"]:
                        stop = f"This film reached its limit for {scenes.NAMES[ai]}'s week. Everything so far is saved."
                if ai in no or not valid:
                    why = no.get(ai) or "The week's allowance could not be read."
                    if d["requests"] or d.get("nudges") or d.get("batch"):
                        stop = stop or why
                    else:
                        loop.exclude(d, a, why)
            if stop:
                d.update(status="limit", reason=stop)

    def room(self, seconds):
        """Do not start a job that would run past the limit at its measured speed."""
        self.check()
        d = self.data
        if seconds and d["elapsed"] + max(0, time.time() - d["since"]) + seconds > d["limits"]["minutes"] * 60:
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
            order = d["orders"][-1] if d.get("orders") else None
            if not order or order["state"] != "pending" or not order.get("estimate"):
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
                    d.update(usage=later["usage"], elapsed=later["elapsed"])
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
        o = self.data["orders"][-1]
        if (o["id"] != ident or o["state"] != "pending" or o["runs"] != "plan"
                or MAKERS[o["maker"]].RUNS != "plan"):
            raise ValueError("This order is no longer waiting.")
        o["state"] = "sent"
        self.save()

    def recover(self):
        d = self.data
        if d.get("joining"):
            if x := self.entries().get(d["joining"]):
                loop.joined(d, x["id"], notes=x["why"])
            del d["joining"]
        if d.get("orders") and (o := d["orders"][-1])["state"] in ("pending", "sent"):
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
        elif o["makes"] == "scene":
            p["scene"] = o["id"]
        else:
            p.pop("scene", None)
            loop.made(d, k, o["id"], o["name"], o["by"], seconds=entry.get("seconds"),
                      scene=o.get("scene"), of=o.get("of"), took=o["took"], tool=o["maker"], sent_text=o["text"])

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

    def make(self, k):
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
        scene = p.get("scene")
        by = row["chooser"] if m.KEY in scenes.KEYS else None
        if m.KEY in scenes.KEYS and not scene:
            # The chooser writes, so another letter can review. The drawing
            # itself is a distinct, restartable, sealed local order.
            m = next(w for w in scenes.WRITERS if w.NEEDS == m.TOOL and w.AI == d["authors"][by])
        if m.AI:
            by = next((a for a in loop.team(d) if d["authors"][a] == m.AI), None)
            if not by or (m.MAKES != "scene" and not s.call) or not s.offers(m):
                return loop.missing(d, k, "That subscription is unavailable.")
        o = dict(id=secrets.token_hex(8), piece=k, maker=m.KEY, shot=p["shot_id"], makes=m.MAKES,
                 by=by, runs=m.RUNS, name=m.NAME, text=p["wording"], loop=d["run"], time=time.time())
        if scene and m.KEY in scenes.KEYS:
            o["scene"] = scene
        elif m.MAKES == "clip" and m.RUNS == "pc":
            o["of"] = d["pieces"].get(f'{p["shot"]}-picture', {}).get("take")
            if not o["of"]:
                return loop.missing(d, k, "There is no picture to move.")
        film = self.film()
        plan = dict(d["cut"], shots=[dict(x) for x in d["cut"]["shots"]])
        film["cut"] = plan
        if p["shot"]:
            plan["shots"][p["shot"] - 1][m.FROM] = p["wording"]
        else:
            plan["music"] = p["wording"]
        # Keep maker prompts anonymous too. Local voices need the exact script.
        if m.RUNS == "plan":
            for shot in plan["shots"]:
                for field in ("shot", "voice", "fx"):
                    shot[field] = loop.anonymous(d, shot[field])
            o["text"] = loop.anonymous(d, o["text"])
            if [m.KEY, o["shot"], o["text"]] in d.get("unknown_orders", []):
                p["blocked"] = True
                return loop.missing(d, k, "An earlier order has an unknown outcome. Not sent again.")
        times = s.times()
        if m.RUNS == "pc":
            estimate = times.get(m.KEY if m.KEY in scenes.KEYS else m.MAKES)
            if estimate:
                estimate *= scenes.share(kind, p["seconds"]) if m.KEY in scenes.KEYS else draft.cost(kind, p["seconds"], {kind: 1})
        else:
            estimate = next((x["took"] for x in reversed(d["orders"]) if x["maker"] == m.KEY and x["state"] == "done"), None)
        with s.guard:
            self.room(estimate)
            order = dict(o, state="pending", estimate=estimate)
            d["orders"].append(order)
            self.save()
        if m.RUNS == "pc":
            self.local(film, (kind, o["shot"], m.KEY), o)
        else:
            s.one(film, o, "")
        with s.guard:
            self.receive(order, self.entries().get(o["id"]))

    def join(self):
        d, s, have = self.data, self.s, self.entries()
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
            chosen.append(dict(x, makes=kind, text=direction, words=v["evidence"].get("words"),
                               of=d["pieces"].get(f'{p["shot"]}-picture', {}).get("take")))
        s.stage("Joining the film")
        with s.guard:
            self.room(s.times().get("join", 0) * len(d["cut"]["shots"]))
            d["joining"] = ident = secrets.token_hex(8)
            self.save()
        try:
            s.finish(film, ident, dict(lang=lang, move=True, selected=chosen), {})
        except ValueError as exc:
            with s.guard:
                d.update(status="paused", reason=str(exc))
            return
        with s.guard:
            loop.joined(d, ident, notes=self.entries()[ident]["why"])
            del d["joining"]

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
            info["starts"].append(round(at, 3))
            k = f'{i}-voice-{entry["lang"]}'
            length = shot["seconds"]
            if take := w["takes"].get(k):
                v = loop.version(d["pieces"][k], take)
                length = max(length, have[take]["seconds"] + .4)
                info["words"].extend([word, round(at+.2+a, 3), round(at+.2+b, 3)]
                                     for word, a, b in v["evidence"].get("words", ()))
                info["word_checks"][k] = v["evidence"]["word_check"]
            at += round(length * draft.FPS) / draft.FPS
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
                turn = loop.next_turn(d)
                if not turn:
                    return
                phase, a = turn
                if phase in actions:
                    self.save()
                else:
                    options = catalogue(s, d) if phase in loop.TOOLS else None
                    ai = d["authors"][a]
                    frames = self.frames(phase, a)
                    last = next((r for r in reversed(d["requests"]) if r["by"] == a and
                                 r["phase"] == phase and r["state"] == "done"), None)
                    self.room(last["finished"] - last["started"] if last else None)
                    prompt, field = loop.begin(d, turn, options)
                    s.active["step"] = f"{scenes.NAMES[ai]} · {loop.STAGES[phase]}"
                    self.save()  # includes the sent message IDs, before the one external call
            if phase in actions:
                actions[phase](a)
                with s.guard:
                    self.save()
                continue
            raw, unknown = None, False
            try:
                raw = s.generate(ai, prompt, field, frames) if frames else s.generate(ai, prompt, field)
            except Exception as e:  # only an answer that did arrive may be asked for again
                unknown = not getattr(e, "answered", False)
            with s.guard:
                if options and not unknown:
                    now = catalogue(s, d)
                    options = {k: {i: x for i, x in tools.items() if i in options[k]} for k, tools in now.items()}
                loop.finish(d, raw, options, unknown)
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
                self.work()
        except (InterruptedError, Closing):
            pass
        except Exception:
            with s.guard:
                d.update(status="paused", reason="Could not continue. Check the plans and the Studio folder.")
        finally:
            with s.guard, s.lock(s.root / ".edit"):
                try:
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
