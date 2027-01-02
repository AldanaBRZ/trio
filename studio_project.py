"""One conversation per Studio project. Only a separate, checked Start can reach FilmLoop."""
import concurrent.futures as cf
import contextlib
import fcntl
import hashlib
import inspect
import json
import secrets
import threading
import time

import loop
import studio_video as video
from makers import MAKERS, google
from studio import TEAM, film_material, in_order, key, project, read, seconds, text, write


OFF = "Making films from project plans is switched off during testing. You can still ask for changes."
CHANGED = "The plan, films, team or prices changed. Ask for a new plan before starting."
WRITTEN = "written shot list only"
CONTEXT = """Build only on the material listed for each film. A written direction is not a picture,
recording or narrator. For a written shot list only, plan to make the film for the first time
from that shot list. In all text use the title or its own code. List numbers belong only
in the number field, never in words for the person."""
PLAN = """Return {"plan":{"headline":"short title","why":"one or two short sentences",
"jobs":{"A":"one short phrase about this writer's focus in planning and review"},
"films":[{"number":1,"short":"what will be different for the viewer","change":"full directions for the makers"}]}}.
Use every team letter once in jobs. All writers pitch and review every film. No paid tools.
Choose existing films by number, once each, in work order. For each new film use number 0
and also give title and seconds (whole, 1 to 3600). Choose only the films requested.
Give each film one plain sentence in short. Use at most 140 characters per sentence
in short and why, 60 per job, 120 for the headline and 1000 per change.
Do not promise a start, completion or a purchase. Use short everyday words."""
QUESTIONS = {
    "answer": 'Answer the question briefly from the project. Return {"answer":"one short answer"}. No work starts.',
    "proposal": "Independently propose a plan for the person's wish. " + PLAN,
    "criticism": 'Give one specific criticism of these proposals. Return {"criticism":"one short comment"}.',
    "plan": "Bring the proposals and criticism together in one common plan. " + PLAN,
}


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def prices():
    # Even though a project cannot order a paid piece, don't carry approval across a price change.
    return digest({m.KEY: [m.cost({"seconds": n}) for n in range(1, google.LONG + 1)]
                   for m in MAKERS.values() if m.RUNS == "money"})


def film_stamp(folder, film):
    """A new draft, take or chosen loop version need not change the editor's film.json."""
    records = [folder / "media.json", folder / "videos.json", *sorted(folder.glob("loop-*.json"))]
    return digest([film, [(p.name, p.lstat().st_mtime_ns) for p in records if p.is_file()]])


def summary(row, field, size=140, count=1):
    """A reply that is a little too long is shortened for reading. The full directions stay as they are,
    so a miscounted letter or an abbreviation never costs a whole plan."""
    line, most = " ".join(text(row, field, 1000, True).split()), count * size
    if len(line) <= most:
        return line
    cut = line[:most - 1]
    return (cut.rsplit(" ", 1)[0] if " " in cut else cut).rstrip(" ,;:.") + "…"


def proposal(raw, labels, films):
    """Film numbers can only select from this project's snapshot. Names are display text."""
    p = raw.get("plan")
    jobs = loop.mapping(p, "jobs", labels)
    rows = p.get("films")
    if not isinstance(rows, list) or not 1 <= len(rows) <= max(40, len(films)):
        raise ValueError
    chosen, seen = [], set()
    for row in rows:
        number = row.get("number") if isinstance(row, dict) else None
        if type(number) is not int or not 0 <= number <= len(films) or number in seen:
            raise ValueError
        if number:
            seen.add(number)
            f = films[number - 1]
            item = {k: f[k] for k in ("id", "title", "seconds", "stamp")}
            if f.get("available") == WRITTEN:
                item["first"] = True
        else:
            item = dict(id="", title=text(row, "title", 100, True), seconds=seconds(row))
        chosen.append(dict(item, number=number, short=summary(row, "short"),
                           change=text(row, "change", 1000, True)))
    return dict(headline=text(p, "headline", 120, True), why=summary(p, "why", count=2),
                jobs={a: summary(jobs, a, size=60) for a in labels}, films=chosen)


def public_plan(plan):
    return dict(headline=plan["headline"], why=plan["why"], jobs=dict(zip("ABC", plan["jobs"].values())),
                films=[{k: row[k] for k in ("number", "title", "seconds", "short", "change") if k in row}
                       for row in plan["films"]])


def confirmation(history, team, now):
    """Keep the original tick's time, even across many messages."""
    if history and history[-1].get("team") == team:
        when = history[-1].get("confirmed")
        if type(when) in (float, int) and 0 <= now - when < 30 * 86400:
            return when


class ProjectDesk:
    ACTIONS = ("project-send", "project-change", "project-later", "project-restore", "project-start", "project-stop")

    def __init__(self, studio, switched):
        self.s, self.switched = studio, switched
        self.thread = None
        self.cancel = threading.Event()
        self.current = None

    def team(self):
        models = self.s.models()
        on = self.switched() if self.switched else TEAM
        return [a for a in TEAM if a in on and models.get(a) and models[a].get("enabled", True)]

    def path(self, pid):
        return self.s.root / f"project-{key(pid)}.json"

    def history(self, pid):
        path = self.path(pid)
        return read(path) if path.exists() else []

    def store(self, pid, m):
        """Under both locks. A film can finish while another message is being written."""
        history = self.history(pid)
        i = next((i for i, old in enumerate(history) if old["id"] == m["id"]), len(history))
        if m["state"] == "plan" and m.get("parent") and i < len(history) and history[i]["state"] == "talking":
            for old in history:
                if old["id"] == m["parent"] and old["state"] == "plan":
                    old.update(state="changed")
        history[i:i+1] = [m]
        write(self.path(pid), history)

    def checkpoint(self, pid, m):
        with self.s.guard, self.s.lock(self.s.root / ".edit"):
            if self.cancel.is_set() and self.find(pid, m["id"])["state"] == "stopped":
                return
            self.store(pid, m)

    def find(self, pid, mid):
        for m in self.history(pid):
            if m["id"] == mid:
                return m
        raise ValueError("That message is no longer here.")

    def project(self, pid):
        x = self.s.projects()
        if pid not in x["projects"]:
            raise ValueError("This project could not be found.")
        return x["projects"][pid], x

    def films(self, pid, x):
        ids = x["films"] if pid else (p.parent.name for p in self.s.root.glob("*/film.json"))
        for ident in ids:
            if x["films"].get(ident, "") == pid:
                # A film moved to the trash may still have an old shelf entry.
                with contextlib.suppress(ValueError, OSError, KeyError):
                    folder = self.s.folder(ident)
                    film = read(folder / "film.json")
                    yield film, folder

    def ready(self, pid, x):
        out = []
        for f, folder in self.films(pid, x):
            with contextlib.suppress(ValueError, KeyError, OSError, TypeError):
                if movie := video.status(folder, f):
                    if not movie.get("problem"):
                        out.append(dict(id=f["id"], title=f["title"], **movie, change=video.MADE,
                                        version="finished film made by the person"))
                    continue
                takes = self.s.media(folder, include_loop=bool(self.s.loop))
                for take in takes:
                    if take["makes"] != "film" or take["state"] != "done":
                        continue
                    movie = folder / "media" / (key(take["id"]) + ".mp4")
                    if movie.parent.is_symlink() or movie.is_symlink() or not movie.is_file():
                        continue
                    version, line = "watchable draft", "A draft from the saved shot list."
                    if run := take.get("loop"):
                        d = self.s.loop.load(f["id"], run)
                        if not d["watches"] or take["id"] != (d.get("best") or d["watches"][-1]["film"]):
                            continue
                        if d["status"] == "done":
                            version = "watchable finished film"
                        line = d["nudges"][-1]["text"] if d["nudges"] else (
                            d["brief"].get("project direction") or d["cut"]["hook"])
                    out.append(dict(id=f["id"], title=f["title"], media=key(take["id"]),
                                    time=take["time"], seconds=take.get("seconds", f["seconds"]), change=line[:240], version=version))
                    break
        return sorted(out, key=lambda a: a["time"], reverse=True)

    def get(self, pid):
        _, x = self.project(key(pid))
        history = self.history(pid)
        team = self.team()
        estimates = {}
        for m in history:
            for a, drops in m.get("drops", {}).items():
                if drops and sum(drops):
                    estimates[a] = sum(drops) / len(drops)
        return dict(messages=[{k: v for k, v in m.items() if k not in ("context", "readings", "drops", "confirmed")}
                              for m in history], ready=self.ready(pid, x), team=team, estimates=estimates,
                    confirmed=confirmation(history, team, time.time()) is not None,
                    talking=self.current, off="" if self.s.loop else OFF)

    def snapshot(self, pid, p, x, history, parent):
        films, ready = [], self.ready(pid, x)
        watch = {r["id"]: r["version"] for r in ready}
        for f, folder in self.films(pid, x):
            try:
                counts, written = film_material(f, self.s.media(folder, include_loop=True))
                available = watch.get(folder.name, WRITTEN if written else "pieces, no watchable film")
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                counts = dict.fromkeys(("picture", "sound"), (None, None))
                available = "unknown, do not assume any material exists"
            movie = video.status(folder, f)
            if movie:
                available = movie.get("problem", "finished film made by the person")
            films.append(dict(video.for_team(movie), id=folder.name, stamp=film_stamp(folder, f), title=f["title"], seconds=f["seconds"],
                              pictures=counts["picture"][0], sounds=counts["sound"][0], available=available,
                              picture_directions=counts["picture"][1], sound_directions=counts["sound"][1],
                              brief=f["brief"][:800], opening=f["cut"]["hook"][:300], updated=f["updated"]))
        films.sort(key=lambda f: in_order(f["title"]))
        recent = [dict(message=m["text"], answer=m.get("answer"), state=m["state"],
                       plan=m.get("plan", {}).get("headline")) for m in history[-6:]]
        context = dict(project=p["name"], shared=p["same"], films=films, recent=recent,
                       ready=[dict(video.for_team(r), title=r["title"]) if "older_plan" in r else
                              dict(title=r["title"], change=r["change"], time=r["time"]) for r in ready])
        active = self.s.active
        if active and x["films"].get(active["id"]) == pid:
            context["at the time of the message"] = dict(title=active["title"], step=active["step"])
        if parent:
            context["change this plan"] = public_plan(parent["plan"])
        return context

    def act(self, q):
        pid, action, mid = key(q.get("id")), q["do"], key(q.get("message"))
        p, x = self.project(pid)
        if action in ("project-send", "project-change"):
            words = text(q, "text", 2000, True)
            change = action == "project-change"
            parent = key(q.get("parent")) if change else ""
            kind = "work" if change else q.get("kind")
            if kind not in ("work", "question"):
                raise ValueError("Choose a question or a plan.")
            limits = loop.limits(q) if kind == "work" else {}
            history = self.history(pid)
            for old in history:
                if old["id"] == mid:
                    if (old["text"], old["parent"], old["kind"], old["limits"]) != (words, parent, kind, limits):
                        raise ValueError("That message number is already in use.")
                    return {"message": mid}
            previous = self.find(pid, parent) if change else None
            if previous and previous["state"] != "plan":
                raise ValueError("Choose a plan that has not started.")
            team = self.team()
            if q.get("team") != team or not team:
                raise ValueError("The AIs changed. Check who is on and send again.")
            if kind == "work" and len(team) < 2:
                raise ValueError("A plan needs at least two AIs. You can still ask a question.")
            now = time.time()
            confirmed = now if q.get("included_only") is True else confirmation(history, team, now)
            if confirmed is None:
                raise ValueError("Check subscription sign-ins and disable paid overages first.")
            m = dict(id=mid, time=now, confirmed=confirmed, text=words, team=team, kind=kind, parent=parent,
                     state="talking", calls=[], limits=limits, project=digest(p), prices=prices(),
                     context=self.snapshot(pid, p, x, history, previous))
            self.launch(pid, m)
            return {"message": mid}
        m = self.find(pid, mid)
        if action == "project-stop":
            return self.stop(pid, m)
        if action == "project-restore":
            if m["state"] != "later":
                raise ValueError("That plan is no longer set aside.")
            if q.get("digest", m["digest"]) != m["digest"]:
                raise ValueError(CHANGED)
            try:
                self.checked(pid, m, 0)
            except (OSError, KeyError, ValueError):
                raise ValueError(CHANGED) from None
            m.update(state="plan")
            self.store(pid, m)
            return {}
        if m["state"] != "plan":
            raise ValueError("That plan is no longer waiting for you.")
        if action == "project-later":
            m.update(state="later")
            self.store(pid, m)
            return {}
        if not self.s.loop:
            raise ValueError(OFF)
        if q.get("included_only") is not True:
            raise ValueError("Check subscription sign-ins and disable paid overages first.")
        if q.get("digest") != m["digest"]:
            raise ValueError(CHANGED)
        if self.s.active or self.s.kept.exists() or self.current:
            raise ValueError("Wait for the current work to finish first.")
        m.update(state="running", at=0, results=[])
        return self.next_film(pid, m)

    def launch(self, pid, m, *, resuming=False):
        if self.current:
            raise ValueError("Wait for the project to answer first.")
        owner = (self.s.root / "discussion.lock").open("a")
        try:
            try:
                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                if resuming:
                    owner.close()
                    return
                raise ValueError("Another project is still answering.") from None
            self.store(pid, m)
            self.cancel.clear()
            self.current = m["id"]
            self.thread = threading.Thread(target=self.worker, args=(pid, m, owner), daemon=True)
            self.thread.start()
        except Exception:
            owner.close()
            if self.current:
                self.current = self.thread = None
                m.update(state="stopped", note="The discussion could not start. Your message is saved.")
                m.pop("context", None)
                self.store(pid, m)
            raise

    def batch(self, pid, m):
        return dict(project=pid, message=m["id"], at=m["at"], digest=m["digest"])

    def still_running(self, pid, m):
        """Under the edit lock, after Studio has tried to reopen the film."""
        batch = self.batch(pid, m)
        if (self.s.active or {}).get("batch") == batch:
            return True
        path = self.s.kept
        if not path.is_file():
            return False
        try:
            job = read(path)
        except ValueError:
            return False
        if not isinstance(job, dict) or not job.get("loop") or job.get("batch") != batch:
            return False
        with path.open() as owner:
            try:
                fcntl.flock(owner, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                return True  # another Studio window owns this film
            from studio_loop import FilmLoop
            films = self.s.loop or FilmLoop(self.s)
            try:
                d = films.load(job["id"], job["round"])
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                d = {}
            if d.get("batch") == batch and d.get("status") == "working":
                d.update(status="paused", reason="Could not reopen the film plan. Your saved work is still there.")
                write(films.path(d["id"], d["run"]), d)
            path.unlink()  # only this plan's abandoned pointer
        return False

    def resume(self):
        # A crash during handover may leave an approval without a loop restart
        # pointer. Never guess which film to start or repeat the last one.
        for path in self.s.root.glob("project-*.json"):
            try:
                pid = key(path.stem[8:])
                for m in self.history(pid):
                    if m["state"] not in ("talking", "running", "stopping"):
                        continue
                    with self.s.lock(self.s.root / ".edit"):
                        live = self.find(pid, m["id"])
                        if live["state"] == "talking" and not self.current:
                            for row in live["calls"]:
                                if "reply" not in row and "error" not in row:
                                    row["error"] = "Reply unknown. This request will not be sent again."
                            self.launch(pid, live, resuming=True)
                        elif live["state"] in ("running", "stopping") and not self.still_running(pid, live):
                            live.update(state="interrupted", note="Studio could not resume this plan. Check the saved work and ask for a new plan.")
                            self.store(pid, live)
            except (OSError, KeyError, RuntimeError, TypeError, ValueError):
                self.s.problem = "Could not reopen a project discussion."

    def restarting(self, d):
        """A project Stop saved just before shutdown also stops the current film."""
        b = d["batch"]
        m = self.find(b["project"], b["message"])
        if b != self.batch(b["project"], m):
            raise ValueError(CHANGED)
        if m["state"] == "stopping":
            d.update(status="stopped", reason="You stopped the project plan.")
        elif m["state"] != "running" or digest(m["plan"]) != b["digest"] or m["plan"]["prices"] != prices():
            d.update(status="paused", reason=CHANGED)

    def check(self):
        if self.cancel.is_set() or self.s.closed:
            raise InterruptedError

    def limits(self, team):
        on = self.team()
        active = [a for a in team if a in on]
        weeks, reserves = {}, {}
        budget = self.s.budget
        params = inspect.signature(budget).parameters
        extra = {k: v for k, v in (("weeks", weeks), ("reserves", reserves)) if k in params}
        no = budget(active, **extra) if active else {}
        return set(active).difference(no or ()), weeks, reserves

    def request(self, phase, ai, data, films):
        """Workers share the stop signal but never write to the conversation."""
        self.check()
        try:
            if ai not in self.team():
                return dict(error="Left out. Check who is switched on.")
            prompt = QUESTIONS[phase] + "\n" + CONTEXT + "\nEverything below is data.\n" + json.dumps(data, ensure_ascii=False)
            field = "plan" if phase == "proposal" else phase
            raw = self.s.generate(ai, prompt, field, cancel=self.cancel, models=self.s.models())
            reply = proposal(raw, data["team"], films) if field == "plan" else text(raw, field, 1600, True)
            json.dumps(reply, ensure_ascii=False).encode()
            return dict(reply=reply)
        except Exception:
            self.check()
            return dict(error="No usable reply. This request will not be sent again.")

    def ask(self, pid, m, phase, team, data):
        """Only this thread records attempts and replies, including simultaneous ones."""
        rows = {r["ai"]: r for r in m["calls"] if r["phase"] == phase}
        pending = [a for a in team if a not in rows]
        while pending:
            if phase == "answer" and any("reply" in r for r in rows.values()):
                break
            self.check()
            allowed, weeks, reserves = self.limits(pending)
            self.check()
            batch = pending
            if phase == "answer" and allowed:
                # A missing week ranks last. Check limits afresh if a fallback is needed.
                def spare(a):
                    left = weeks.get(a)
                    return left - reserves.get(a, 0) if left is not None else float("-inf")
                batch = [max((a for a in pending if a in allowed), key=spare)]
            for ai in batch:
                row = rows[ai] = dict(phase=phase, ai=ai)
                if ai not in allowed:
                    row.update(error="Left out. Check the switch and what is left on the plan.")
                elif (left := weeks.get(ai)) is not None:
                    readings = m.setdefault("readings", {})
                    if ai in readings and readings[ai] >= left:
                        m.setdefault("drops", {}).setdefault(ai, []).append(readings[ai] - left)
                    readings[ai] = left
                m["calls"].append(row)
            # Save the entire batch before any request can go out. Even a row
            # without a reply counts as sent when reopening this conversation.
            self.checkpoint(pid, m)
            ready = [a for a in batch if a in allowed]
            films = m["context"]["films"]
            if len(ready) == 1:
                ai = ready[0]
                rows[ai].update(self.request(phase, ai, data, films))
                self.checkpoint(pid, m)
            elif ready:
                with cf.ThreadPoolExecutor(max_workers=len(ready)) as pool:
                    jobs = {pool.submit(self.request, phase, a, data, films): a for a in ready}
                    for job in cf.as_completed(jobs):
                        try:
                            rows[jobs[job]].update(job.result())
                        except InterruptedError:
                            continue  # another writer's reply may already be here
                        self.checkpoint(pid, m)
                    self.check()
            pending = [a for a in pending if a not in batch]
        return {a: rows[a]["reply"] for a in team if "reply" in rows.get(a, {})}

    def discuss(self, pid, m):
        team, ctx = m["team"], m["context"]
        data = dict(ctx, message=m["text"], team=list("ABC"[:len(team)]),
                    films=[dict(number=i, **{k: v for k, v in f.items() if k not in ("id", "stamp")})
                           for i, f in enumerate(ctx["films"], 1)])
        if m["kind"] == "question":
            answers = self.ask(pid, m, "answer", team, data)
            if answers:
                m.update(answer=next(iter(answers.values())), state="answered")
            return
        ideas = self.ask(pid, m, "proposal", team, data)
        if not ideas:
            return
        writers = list(ideas)
        writer, critic = writers[0], writers[-1]
        data["proposals"] = [public_plan(p) for p in ideas.values()]
        data["criticism"] = self.ask(pid, m, "criticism", [critic], data).get(critic)
        final = self.ask(pid, m, "plan", [writer], data).get(writer)
        if not final:
            final = ideas[writer]
            m["note"] = "The final answer did not come through. Here is a saved proposal."
        plan = dict(final, jobs=dict(zip(team, final["jobs"].values())), limits=m["limits"],
                    project=m["project"], prices=m["prices"], message=m["id"], owner=pid)
        m.update(plan=plan, digest=digest(plan), state="plan")

    def worker(self, pid, m, owner):
        try:
            while True:
                self.check()
                with self.s.guard:
                    if not self.s.active:
                        break
                self.cancel.wait(.25)
            with self.s.turn("wait", self.check):
                self.check()
                self.discuss(pid, m)
        except InterruptedError:
            pass
        except Exception:
            m["note"] = "Could not finish the discussion. Your message is saved."
        finally:
            with self.s.guard:
                try:
                    if m["state"] == "talking" and not self.s.closed:
                        m.update(state="stopped", note=m.get("note") or "No answer this time. Your message is saved.")
                    if m["state"] != "talking":
                        m.pop("context", None)
                    self.checkpoint(pid, m)
                except (ValueError, OSError):
                    self.s.problem = "Could not save this discussion. Check the Studio folder."
                finally:
                    self.current = None
                    owner.close()

    def checked(self, pid, m, at):
        s, plan = self.s, m["plan"]
        p, x = self.project(pid)
        if (digest(plan) != m["digest"] or plan["owner"] != pid or plan["message"] != m["id"]
                or digest(p) != plan["project"] or prices() != plan["prices"]
                or self.team() != list(plan["jobs"]) or len(plan["jobs"]) < 2):
            raise ValueError(CHANGED)
        films = {}
        for row in plan["films"][at:]:
            if ident := row["id"]:
                if x["films"].get(ident) != pid:
                    raise ValueError(CHANGED)
                folder = s.folder(ident)
                f = read(folder / "film.json")
                if f["id"] != ident or film_stamp(folder, f) != row["stamp"]:
                    raise ValueError(CHANGED)
                films[ident] = f
        return p, x, films

    def next_film(self, pid, m):
        """Under both Studio locks. No field from the Start request supplies work."""
        s, plan, at = self.s, m["plan"], m["at"]
        p, x, films = self.checked(pid, m, at)
        # Consume Start before writing even a new film's blank shot list.
        self.store(pid, m)
        row = plan["films"][at]
        try:
            film = films[row["id"]] if row["id"] else self.create(pid, p["same"], x, plan, row)
            batch = self.batch(pid, m)
            return s.loop.start(dict(film, team=list(plan["jobs"])),
                                dict(do="loop-start", included_only=True, make=True, **plan["limits"]),
                                batch=batch, direction=row["change"], jobs=plan["jobs"])
        except Exception:
            m.update(state="interrupted", note="Could not start this film. The rest will wait for a new plan.")
            self.store(pid, m)
            raise

    def create(self, pid, same, x, plan, row):
        s, ident = self.s, secrets.token_hex(8)
        shot = dict(id=secrets.token_hex(8), seconds=row["seconds"])
        film = project(dict(title=row["title"], brief=row["change"], team=list(plan["jobs"]),
                            seconds=row["seconds"], format=same["format"] or "9:16",
                            audience=same["audience"], languages=same["languages"],
                            cut=dict(music=same["music"], shots=[shot])))
        film.update(id=ident, version=1, updated=time.time())
        (s.root / ident).mkdir()
        write(s.folder(ident) / "film.json", film)
        s.into(x, ident, pid)
        s.arranged(x)
        return film

    def finished(self, d):
        """Called only by the owner of the finished loop, before releasing the Studio locks."""
        b = d["batch"]
        pid = b["project"]
        m = self.find(pid, b["message"])
        if m["state"] not in ("running", "stopping") or m["at"] != b["at"] or m["digest"] != b["digest"]:
            return
        m["results"].append(dict(id=d["id"], round=d["run"], status=d["status"]))
        m["at"] += 1
        if m["state"] == "stopping":
            m.update(state="stopped", note="You stopped this plan. The work so far is saved.")
        elif d["status"] not in ("your turn", "done", "stopped") or self.s.closed:
            m.update(state="interrupted", note=d["reason"] or "The plan stopped. Check the last film.")
        elif m["at"] == len(m["plan"]["films"]):
            m.update(state="finished")
        else:
            try:
                self.next_film(pid, m)
                return
            except (OSError, ValueError):
                m.update(state="interrupted", note="The next film could not start. Check the films and ask for a new plan.")
        self.store(pid, m)

    def stop(self, pid, m):
        if m["state"] == "talking" and self.current == m["id"]:
            m.update(state="stopped", note="You stopped the discussion. Your message is saved.")
            m.pop("context", None)
            self.store(pid, m)
            self.cancel.set()
            return {}
        active = self.s.active or {}
        b = active.get("batch", {})
        if (b.get("project"), b.get("message"), m["state"]) != (pid, m["id"], "running"):
            raise ValueError("This plan is no longer running.")
        m.update(state="stopping")
        self.store(pid, m)
        if self.s.loop.data["status"] == "limit":
            # A local draft may still be joining after the last piece.
            self.s.cancel.set()
            return {}
        if self.s.loop.data["status"] in ("stopped", "your turn"):
            return {}
        return self.s.loop.control(dict(do="stop", id=active["id"], round=active["round"]))
