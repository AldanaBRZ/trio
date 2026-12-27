"""Studio's optional loop worker. Studio owns the edit lock, cancellation and queue.
The only outbound operation here is its usual restricted text request.
"""
import fcntl
import threading
import time

import draft
import hand
import loop
from makers import MAKERS, scenes
from studio import Closing, TEAM, key, read, write


def catalogue(s, d):
    """Check capabilities, never open a tool. Stable aliases hide plan names from writers."""
    previous, times, account = s.choices(), draft.TIMES | s.times(), s.google.state()
    writers = [d["authors"][a] for a in loop.team(d)]
    allowed = [m for m in MAKERS.values() if m.MAKES != "scene" and s.offers(m) and
               (m.RUNS == "pc" and s.card or m.RUNS == "plan" and s.call and m.AI in writers or m.RUNS == "money")]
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
    ACTIONS = ("loop-start", "loop-resume", "loop-pause", "loop-tell")

    def __init__(self, studio):
        self.s = studio
        self.data = None

    def path(self, ident, run):
        return self.s.folder(ident) / f"loop-{key(run)}.json"

    def load(self, ident, run):
        d = read(self.path(ident, run))
        if (d["version"], d["id"], d["run"]) != (loop.VERSION, ident, run) or not set(d["authors"].values()) <= set(TEAM):
            raise ValueError("This film plan needs a different version of Studio.")
        return d

    def get(self, ident, run):
        if run == "latest":
            files = [p for p in self.s.folder(ident).glob("loop-*.json") if not p.is_symlink()]
            if not files:
                return {"loop": None}
            run = max(files, key=lambda p: p.stat().st_mtime_ns).stem[5:]
        return {"loop": self.load(ident, run)}

    def save(self):
        d = self.data
        now = time.time()
        if d.get("since"):
            d["elapsed"] += max(0, now - d["since"])
            d["since"] = now
        write(self.path(d["id"], d["run"]), d)

    def control(self, q):
        s, d = self.s, self.data
        if not d or (key(q.get("id")), key(q.get("round"))) != (d["id"], d["run"]):
            raise ValueError("That film plan is no longer running.")
        if d["status"] != "working" and not (d["status"] == "paused" and q["do"] == "stop"):
            raise ValueError("That film plan is no longer running.")
        if q["do"] == "loop-tell":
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

    def start(self, film, q=None, restart=None):
        """Called under both Studio locks. plan.json is just the normal restart pointer."""
        s, ident = self.s, film["id"]
        if s.active or not restart and s.kept.exists():
            raise ValueError("One Studio round is already running.")
        if restart:
            job = read(s.kept)
            if (job.get("id"), job.get("round")) != (ident, restart):
                return
            d = self.load(ident, restart)
        else:
            if q.get("included_only") is not True:
                raise ValueError("Check subscription sign-ins and disable paid overages first.")
            if q["do"] == "loop-start":
                d = loop.new(film, s.same(ident), q)
            else:
                d = self.load(ident, q.get("round"))
                if d["status"] not in ("paused", "stopped", "limit"):
                    raise ValueError("That plan cannot be continued.")
                d.update(limits=loop.limits(q), status="working", reason="")
                if d["elapsed"] >= d["limits"]["minutes"] * 60:
                    raise ValueError("Allow more time to continue this film.")
                if any(x["used"] >= d["limits"]["week"] for x in d["usage"].values()):
                    raise ValueError("Allow more of the week to continue this film.")
        if film["version"] != d["film_version"]:
            raise ValueError("This brief has changed. Start a new plan for it.")
        s.problem, s.seen = "", (0, {})
        s.cancel.clear()
        active = dict(id=ident, round=d["run"], version=film["version"], title=film["title"],
                      waiting=True, loop=True, step="Waiting for Research")
        # Two page servers may see the same restart pointer before either
        # has reached turn(). Keep it locked, including while waiting.
        if not restart:
            write(self.path(ident, d["run"]), d)
            write(s.kept, active)
        owner = s.kept.open("r")
        try:
            fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            owner.close()
            return
        self.data = d
        try:
            if d["requests"] and d["requests"][-1]["state"] == "pending":
                loop.finish(d, unknown=True)
            d["since"] = time.time()
            self.save()
            if d["status"] != "working":
                owner.close()
                s.kept.unlink(missing_ok=True)
                self.data = None
                return
            s.active = active
            s.thread = threading.Thread(target=self.worker, args=(owner,), daemon=True)
            s.thread.start()
        except (RuntimeError, OSError):
            owner.close()
            s.active = s.thread = self.data = None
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
        s.stage("Checking what is left")
        no = s.budget([d["authors"][a] for a in letters], weeks=weeks) or {}
        with s.guard:
            self.check()
            for a in letters:
                ai = d["authors"][a]
                left = weeks.get(ai)
                if ai in no or type(left) not in (int, float) or not 0 <= left <= 100:
                    why = no.get(ai) or "The week's allowance could not be read."
                    if d["requests"]:
                        d.update(status="limit", reason=why)
                        return
                    loop.exclude(d, a, why)
                    continue
                usage = d["usage"].setdefault(a, dict(left=left, used=0))
                usage.update(used=round(usage["used"] + max(0, usage["left"] - left), 6), left=left)
                if usage["used"] >= d["limits"]["week"]:
                    d.update(status="limit", reason=f"This film reached its limit for {scenes.NAMES[ai]}'s week. Everything so far is saved.")
                    return

    def progress(self):
        d = self.data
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
        average = finished[-1]["elapsed"] / len(finished)
        gone = d["elapsed"] + max(0, time.time() - d["since"]) - finished[-1]["elapsed"]
        return dict(step=done + 1, of=total, done=round(done / total, 3),
                    end=round(time.time() + (total - done) * average - min(gone, average * .9)))

    def work(self):
        s, d = self.s, self.data
        s.chosen = s.models()
        while True:
            self.check()
            self.measure()
            with s.guard:
                self.check()
                turn = loop.next_turn(d)
                if not turn:
                    return
                phase, a = turn
                options = catalogue(s, d) if phase in loop.TOOLS else None
                ai = d["authors"][a]
                prompt, field = loop.begin(d, turn, options)
                s.active["step"] = f"{scenes.NAMES[ai]} · {loop.STAGES[phase]}"
                self.save()  # includes the sent message IDs, before the one external call
            raw, unknown = None, False
            try:
                raw = s.generate(ai, prompt, field)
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
