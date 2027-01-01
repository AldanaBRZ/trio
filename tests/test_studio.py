"""Offline Studio tests. No provider, account or real workspace is used."""
import contextlib
import http.client
import io
import json
import urllib.error
import math
import base64
import os
import re
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import threading
import time
import unittest
import urllib.parse
import wave
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import temporary
import media
import draft
import hand
from makers import pc
import studio
import workspaces


def film(title="A film"):
    return dict(title=title, brief="Explain a clock", languages="EN and ES", audience="Students",
                seconds=10, format="9:16", team=list(studio.TEAM), notes="private screening note",
                cut=dict(hook="Time", shots=[dict(seconds=10, shot="Hands", voice="Tik", fx="Tock")],
                         music="Silence", question="What changed?"))


class StudioTest(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(temporary.directory(tests=True))
        self.calls = []
        self.checks = []
        self.traffic = {"working": [], "beside": ""}
        self.service = studio.Studio(self.root / "studio", self.fake, lambda: dict.fromkeys(studio.TEAM, {"model": "demo"}),
                                     lambda _: contextlib.nullcontext(), lambda when, check: contextlib.nullcontext(),
                                     lambda team: self.checks.append(tuple(team)), lambda team: self.traffic)
        self.addCleanup(self.service.close)
        self.p = self.service.do({"do": "create", "film": film()})["film"]
        self.ident = self.p["id"]

    def test_film_status_and_missing_joiner(self):
        s, folder = self.service, self.service.folder(self.ident)
        self.p["cut"]["shots"][0]["id"] = "1" * 16
        studio.write(folder / "film.json", self.p)
        studio.write(folder / "round-1.json", {"status": "stopped", "pitches": {}})
        take = dict(id="1", time=1, shot="1" * 16, makes="picture", state="done", text="old")
        s.note(self.ident, take)
        card, = s.get({})["films"]
        self.assertFalse(card["plans"])
        self.assertIn("Planning stopped", card["state"])
        self.assertIn("0 of 1 picture", card["state"])
        self.assertFalse(s.front()["film"]["pictures"])
        s.note(self.ident, take | {"id": "2", "hand": True})
        self.assertIn("1 of 1 picture", s.get({})["films"][0]["state"])
        with patch.object(studio.shutil, "which", return_value=None):
            self.assertFalse(s.look(self.p, {})["join"])
            with self.assertRaisesRegex(ValueError, "FFmpeg"):
                s.do(dict(do="draft", id=self.ident, version=1))
        self.assertFalse(s.busy())
        self.assertFalse(self.calls)

    def test_remotion_joiner_on_home_preview_and_draft(self):
        s = self.service
        self.p["cut"]["shots"][0]["id"] = "1" * 16
        studio.write(s.folder(self.ident) / "film.json", self.p)
        tool = self.root / "remotion/node_modules/.bin/ffmpeg"
        tool.parent.mkdir(parents=True)
        tool.touch(mode=0o700)
        with patch.dict(os.environ, PATH=str(self.root)), patch.object(s, "places", return_value={"remotion": str(self.root)}), \
                patch.object(s, "start") as start:
            self.assertTrue(next(x["ready"] for x in s.front()["tools"] if x["name"] == "FFmpeg"))
            self.assertTrue(s.look(self.p, {})["join"])
            s.do(dict(do="draft", id=self.ident, version=1))
            start.assert_called_once()

    def test_home_includes_each_finish_and_stopped_plan(self):
        for i in range(13):
            self.service.do({"do": "create", "film": film(f"Film {i}")})
        for i in range(5):
            self.service.note(self.ident, dict(id=str(i), time=1, makes="picture", state="done"))
        studio.write(self.service.folder(self.ident) / "round-1.json", {"status": "stopped"})
        rows = self.service.front()["latest"]
        self.assertEqual(len(rows), 6)
        self.assertTrue(all(x["when"] > 1 for x in rows))
        self.assertIn("Planning stopped.", [x["text"] for x in rows])
        self.assertFalse(self.calls)

    def fake(self, ai, cfg, directory, prompt, field, minutes, poll, rules):
        self.calls.append((ai, field, prompt, directory, rules))
        if field == "shots":
            return film()["cut"]
        choices = json.loads(prompt[len(studio.REVIEW):])["alternatives"]
        return {"reviews": {k: {"score": 8, "why": "Clear premise", "change": "Move the clock"}
                            for k in choices}}

    def start(self):
        return self.service.do(dict(do="pitch", id=self.ident, version=1, included_only=True))["round"]

    def done(self, run):
        self.service.thread.join(4)
        self.assertFalse(self.service.busy())
        return self.service.get(dict(id=self.ident, round=run))

    def test_isolated_projects_and_write_conflict(self):
        q = dict(do="save", film=film("Changed"), id=self.ident, version=1)
        self.assertEqual(self.service.do(q)["film"]["version"], 2)
        with self.assertRaisesRegex(ValueError, "another window"):
            self.service.do(q)
        self.service.do({"do": "create", "film": film("Changed")})
        self.assertEqual(len(self.service.get({})["films"]), 2)
        self.assertEqual([x.name for x in self.root.iterdir()], ["studio"])
        self.assertEqual(self.service.get({"id": self.ident})["film"]["title"], "Changed")
        self.assertFalse(self.calls)

    def test_no_paths_from_requests(self):
        for ident in ["../studies", ".", "", self.ident + "/../", "f" * 17, False, None]:
            with self.assertRaises(ValueError):
                self.service.get({"id": ident})
        with self.assertRaises(ValueError):
            self.service.get({"id": self.ident, "round": "../../secrets"})
        with self.assertRaises(ValueError):
            self.service.do({"do": "work", "id": self.ident})
        for d in [dict(team=["gpt"]), dict(team=["gpt", "gpt"]), dict(seconds=True),
                  dict(format="custom"), dict(cut={"shots": []}), dict(cut={"shots": [None]})]:
            with self.assertRaises(ValueError):
                self.service.do(dict(do="create", film=film() | d))

    def test_plans_are_separate_and_anonymous(self):
        result = self.done(self.start())
        self.assertEqual(result["status"], "reviewed")
        self.assertEqual(len(self.calls), 6)
        self.assertEqual(len({x[3] for x in self.calls}), 6)
        self.assertEqual(self.checks, [studio.TEAM, studio.TEAM])
        for ai, field, prompt, directory, rules in self.calls:
            self.assertFalse(directory.exists())
            self.assertNotIn("private screening note", prompt)
            self.assertEqual(rules, studio.RULES)
            if field == "reviews":
                other = json.loads(prompt[len(studio.REVIEW):])["alternatives"]
                self.assertEqual(set(other), {"A", "B"})
                self.assertNotIn("team", prompt)
                for author in studio.TEAM:
                    self.assertNotIn('"'+author+'"', prompt)
        for a, record in result["pitches"].items():
            self.assertEqual(set(record["reviews"]), set(studio.TEAM) - {a})
        self.assertEqual(self.service.get({"id": self.ident})["film"], self.p)
        self.done(self.start())
        self.assertEqual(len(self.service.get({"id": self.ident})["rounds"]), 2)

    def test_review_cannot_consume_additional_usage(self):
        with self.assertRaises(ValueError):
            self.service.do(dict(do="pitch", id=self.ident, version=1, allow_unknown=True))
        def budget(ais):
            if self.calls:
                raise ValueError("Plan limit")
        self.service.budget = budget
        result = self.done(self.start())
        self.assertEqual(len(self.calls), 3)
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(len(result["pitches"]), 3)
        self.assertIn("Plan limit", result["errors"])

    def test_one_without_enough_left_is_left_out(self):
        self.service.budget = lambda team: {"gpt": "GPT has 12% of its week left."} if "gpt" in team else {}
        result = self.done(self.start())
        self.assertEqual((set(result["pitches"]), result["left_out"]), ({"claude", "gemini"}, {"gpt": "GPT has 12% of its week left."}))
        self.assertEqual({x[0] for x in self.calls}, {"claude", "gemini"})
        self.service.budget = lambda team: {a: "low" for a in ("gpt", "claude") if a in team}
        result = self.done(self.start())
        self.assertEqual((len(self.calls), result["pitches"], result["status"]), (4, {}, "incomplete"))
        # one runs low between writing and reviewing: its pitch stays, the others review
        self.calls.clear()
        self.service.budget = lambda team: {"gpt": "low"} if self.calls else {}
        result = self.done(self.start())
        self.assertEqual((len(result["pitches"]), len(self.calls), result["status"]), (3, 5, "partial"))

    def test_delete_moves_to_the_trash(self):
        with self.assertRaises(ValueError):
            self.service.do({"do": "delete", "id": self.ident, "version": 7})
        out = self.service.do({"do": "delete", "id": self.ident, "version": 1})
        self.assertEqual(self.service.get({})["films"], [])
        self.assertEqual(len(list(Path(out["trash"]).glob(self.ident + "-*/film.json"))), 1)

    def test_projects_hold_films(self):
        s, do = self.service, lambda **q: self.service.do(q)
        self.assertEqual([(p["id"], p["name"], p["films"]) for p in s.get({})["projects"]], [("", "Other films", 1)])
        before = (s.root / self.ident / "film.json").read_text()
        city, sea = do(**{"do": "project-new", "name": " City  clocks "})["id"], do(**{"do": "project-new", "name": "Sea"})["id"]
        two, ten = (do(do="create", film=film(x), project=city)["film"]["id"] for x in ("2 EN Bells", "10 EN Tower"))
        do(**{"do": "film-move", "id": self.ident, "project": sea})
        self.assertEqual((s.root / self.ident / "film.json").read_text(), before)  # unsaved work elsewhere stays good
        d = s.get({})
        self.assertEqual({p["name"]: p["films"] for p in d["projects"]}, {"City clocks": 2, "Sea": 1})
        self.assertLess(d["order"].index(two), d["order"].index(ten))
        self.assertEqual({f["id"]: f["project"] for f in d["films"]}, {two: city, ten: city, self.ident: sea})
        self.assertEqual((s.front()["says"], sorted(r["name"] for r in s.front()["rows"]), s.front()["film"]), ("3 films in 2 projects", ["City clocks", "Sea"], None))
        for q in ({"do": "project-new", "name": "sea"}, {"do": "project-new", "name": " "}, {"do": "project-save", "id": "0" * 16, "name": "x"}, {"do": "film-move", "id": two, "project": "0" * 16},
                  {"do": "project-save", "id": sea, "same": {"format": "4:3"}}, {"do": "project-save", "id": sea, "same": {"about": 5}}):
            with self.assertRaises(ValueError):
                do(**q)
        with self.assertRaises(ValueError):
            do(do="create", film=film(), project="0" * 16)
        self.assertEqual(len(s.get({})["films"]), 3)  # a refused film leaves nothing behind
        do(**{"do": "project-save", "id": sea, "name": "Deep sea"})
        out = do(**{"do": "project-away", "id": city})
        self.assertEqual(({f["id"]: f["project"] for f in s.get({})["films"]}, out), ({two: "", ten: "", self.ident: sea}, {"id": city}))
        kept = json.loads(next((s.root.parent / "studio-trash").glob("project-*.json")).read_text())
        self.assertEqual((kept["name"], sorted(kept["films"])), ("City clocks", sorted([two, ten])))
        (s.root / "projects.json").write_text("{")
        self.assertEqual(len(s.get({})["films"]), 3)
        self.assertIn("Your films are safe", s.get({})["problem"])
        with self.assertRaisesRegex(ValueError, "could not be read"):  # and it is not written over
            do(**{"do": "project-new", "name": "New"})

    def test_the_same_in_every_film_reaches_the_plan(self):
        run = self.done(self.start())
        self.assertEqual(run["status"], "reviewed")
        self.assertFalse([c for c in self.calls if "the same in every film" in c[2]])
        p = self.service.do({"do": "project-new", "name": "Clocks"})["id"]
        self.service.do({"do": "film-move", "id": self.ident, "project": p})
        self.service.do({"do": "project-save", "id": p, "same": {"about": "Paper cut-outs", "music": "One piano"}})
        self.calls.clear()
        self.done(self.start())
        self.assertEqual(len(self.calls), 6)
        for _, field, prompt, *_ in self.calls:
            self.assertIn('"the same in every film of this project": {"about": "Paper cut-outs", "music": "One piano"}', prompt)
            self.assertEqual("is fixed: keep its look" in prompt, field == "shots")
        self.assertNotIn(p, "".join(c[2] for c in self.calls))

    def test_two_writers_can_continue(self):
        def partial(*args, **kwargs):
            if args[0] == "claude":
                raise RuntimeError("private output")
            return self.fake(*args, **kwargs)
        self.service.ask = partial
        result = self.done(self.start())
        self.assertEqual(result["status"], "partial")
        self.assertEqual(set(result["pitches"]), {"gpt", "gemini"})
        self.assertNotIn("private output", json.dumps(result))

    def test_bad_timing_or_score_cannot_be_approved(self):
        with self.assertRaises(ValueError):
            studio.cut(film()["cut"], 9)
        for score in [True, -1, 11, 0.1, "7"]:
            with self.assertRaises(ValueError):
                studio.review({"reviews": {"A": dict(score=score, why="x", change="y")}}, ["A"])
        self.service.ask = lambda *a, **k: {"shots": []}
        self.assertEqual(self.done(self.start())["pitches"], {})
        self.assertEqual(self.service.get({"id": self.ident})["film"], self.p)

    def test_home_tracks_an_older_active_film(self):
        for i in range(12):
            self.service.do({"do": "create", "film": film(f"Example {i}")})
        with patch.object(studio.threading, "Thread"):
            self.service.start(self.p)
            card = self.service.front()
            self.assertEqual(card["film"]["at"], self.ident)
            self.assertEqual(card["film"]["at"], card["bar"]["at"])
            self.assertEqual(card["bar"]["title"], self.p["title"])
            self.service.active = self.service.thread = None

    def test_draft_keeps_its_original_cut_after_restart(self):
        s = self.service
        with patch.object(studio.threading, "Thread") as thread:
            s.start(self.p, draft={"lang": "en", "move": False, "failed": {}, "todo": 1})
            changed = film("Revision")
            changed["cut"]["shots"][0]["shot"] = "New picture"
            s.do(dict(do="save", film=changed, id=self.ident, version=1))
            s.active = s.thread = None
            s.resume()
            self.assertEqual(thread.call_args.kwargs["args"][0], self.p)
            self.assertEqual(s.get({"id": self.ident})["film"]["version"], 2)
            self.assertNotIn("source", s.get({})["active"])
            # An older restart file may not contain the original cut.
            old = studio.read(s.kept)
            old.pop("source")
            studio.write(s.kept, old)
            s.active = s.thread = None
            thread.reset_mock()
            s.resume()
            thread.assert_not_called()
            self.assertIn("original film", s.problem)

    def test_paid_order_marks_both_stop_buttons(self):
        s = self.service
        with patch.object(studio.threading, "Thread"):
            s.start(self.p, make={"orders": [{"maker": "google-music", "paid": 1}]})
            self.assertTrue(s.get({})["active"]["paid"])
            self.assertTrue(s.front()["bar"]["paid"])
            self.assertIn("Paid", s.front()["says"])
            s.active = s.thread = None
        for page in ("studio.html", "home.html"):
            text = (ROOT / page).read_text()
            self.assertNotIn("Your plans and this PC only", text)
            self.assertIn("Google may still charge", text)

    def test_stop_only_targets_the_selected_run(self):
        entered = threading.Event()
        def wait(*args, poll, **kwargs):
            entered.set()
            until = time.monotonic() + 2
            while not poll(False) and time.monotonic() < until:
                time.sleep(.005)
            raise InterruptedError()
        self.service.ask = wait
        run = self.start()
        self.assertTrue(entered.wait(2))
        with self.assertRaises(ValueError):
            self.start()
        with self.assertRaises(ValueError):
            self.service.do(dict(do="stop", id=self.ident, round="stale"))
        self.service.do(dict(do="stop", id=self.ident, round=run))
        self.assertEqual(self.done(run)["status"], "stopped")
        self.assertEqual(self.service.get({"id": self.ident})["film"], self.p)

    def test_registered_pages(self):
        pages = workspaces.pages(ROOT)
        self.assertEqual(list(pages), ["/", "/studies", "/studio"])
        self.assertIn("/studio", pages)
        for url, page in pages.items():
            self.assertEqual(page.count('aria-current="page"'), 1)
            self.assertIn('href="' + url + '"', page)
            for name in ("Home", "Research", "Studio"):
                self.assertIn(">" + name + "</a>", page)
            self.assertNotIn("{{SWITCHER}}", page)
            self.assertNotIn("{{LINKS}}", page)
        self.assertIn('id="surekeep"', pages["/studies"])
        self.assertIn('location.replace("/studies" + location.hash)', pages["/"])
        self.assertIn('id="included"', pages["/studio"])


class Integration(unittest.TestCase):
    """Run on Trio's normal Linux or WSL2 host."""
    def setUp(self):
        import trio
        self.t = trio
        self.root = self.enterContext(temporary.directory(tests=True))
        env = patch.dict(os.environ, TRIO_HOME=str(self.root))
        env.start()
        self.addCleanup(env.stop)

    def test_subscription_commands(self):
        t = self.t
        cfg = {"model": "m", "effort": "high", "fallback": "other"}
        self.assertIn("GEMINI_ACCESS_TOKEN", t.KEYS)
        self.assertIn("ANTHROPIC_AUTH_TOKEN", t.KEYS)
        self.assertIn("OPENAI_API_KEY", t.KEYS)
        cmds = {a: t.command(a, cfg, "reply", planning=True) for a in studio.TEAM}
        self.assertNotIn("--fallback-model", cmds["claude"])
        self.assertIn('forced_login_method="chatgpt"', cmds["gpt"])
        self.assertIn("read-only", cmds["gpt"])
        self.assertIn('"useG1Credits":false', " ".join(cmds["gemini"]))
        self.assertIn("--fallback-model", t.command("claude", cfg, "reply"))
        def stub(ai, cmd, folder, env, minutes, last, poll):
            self.assertFalse(set(t.KEYS) & set(env))
            self.assertTrue((folder / "_trio/TASK.md").read_text().startswith(studio.RULES))
            return {"error": "", "reply": "invalid"}, None
        (self.root / "_trio").mkdir()
        with patch.dict(os.environ, dict.fromkeys(t.KEYS, "test")), patch.object(t, "run_cli", side_effect=stub) as call:
            with self.assertRaises(t.Unavailable):
                t.ask_ai("gpt", cfg, self.root, "Draft", "shots", 3, rules=studio.RULES)
            self.assertEqual(call.call_count, 1)

    def busy(self, name="Slow answers"):
        """A research round that works, as far as the lines can tell."""
        line = self.t.Line("turn", name, "x")
        self.assertTrue(line.take())
        self.addCleanup(line.leave)
        return line

    def limits(self, left):
        rows = lambda a: [{"name": k, "left": left[a].get(k), "resets": time.time() + 9999} for k in ("5-hour", "Week")]
        (self.root / "limits.json").write_text(json.dumps({a: {"tried": time.time(), "at": time.time(), "rows": rows(a)} for a in left}))
        (self.root / "usage.jsonl").write_text(json.dumps({"t": 1, "drops": dict.fromkeys(left, 10), "week": dict.fromkeys(left, 4)}) + "\n")
        (self.root / "plan.json").write_text(json.dumps({"keep": dict.fromkeys(left, 0)}))

    def studio(self, ask=None, budget=lambda team: {}):
        t, asked = self.t, []
        def fake(ai, cfg, folder, prompt, field, minutes, poll, rules):
            asked.append((ai, field))
            return film()["cut"] if field == "shots" else {"reviews": {k: {"score": 5, "why": "x", "change": "y"} for k in json.loads(prompt[len(studio.REVIEW):])["alternatives"]}}
        s = studio.Studio(self.root / "studio", ask or fake, t.studio_models, t.workspace_lock, t.studio_turn, budget,
                          lambda team: {"working": [{"name": "Slow answers", "part": "Round 10", "end": 1}] if t.at_work() else [],
                                        "beside": t.studio_beside(team) if t.at_work() and team else ""})
        s.asked = asked
        self.addCleanup(s.close)
        return s

    def plan(self, s, **more):
        self.film = self.film if hasattr(self, "film") else s.do({"do": "create", "film": film()})["film"]
        return s.do({"do": "pitch", "id": self.film["id"], "version": 1, "included_only": True} | more)["round"]

    def until(self, f, seconds=8):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if x := f():
                return x
            time.sleep(.05)
        self.fail("waited too long")

    def test_waits_for_the_round_and_goes_before_the_next(self):
        t, s, line = self.t, self.studio(), self.busy()
        run = self.plan(s, when="wait")
        self.until(t.studio_goes_first)
        self.assertEqual(s.get({})["active"]["for"][0]["name"], "Slow answers")
        self.assertFalse(s.busy())  # it is no reason to keep an old version
        self.assertIn("goes first", t.held_by_studio(["gpt"]))
        time.sleep(.7)
        self.assertEqual(s.asked, [])
        line.leave()
        s.thread.join(8)
        self.assertEqual((s.get({"id": self.film["id"], "round": run})["status"], len(s.asked)), ("reviewed", 6))
        self.assertFalse(t.studio_goes_first() or t.Line.holder(t.STUDIO) or s.kept.exists())
        self.assertEqual(t.held_by_studio(["gpt"]), "")

    def test_waiting_survives_a_restart(self):
        t, s, line = self.t, self.studio(), self.busy()
        run = self.plan(s, when="wait")
        self.until(t.studio_goes_first)
        s.close()
        self.assertFalse(t.studio_goes_first())
        new = self.studio()
        new.resume()
        self.until(t.studio_goes_first)
        line.leave()
        new.thread.join(8)
        self.assertEqual(new.get({"id": self.film["id"], "round": run})["status"], "reviewed")
        # one that was working when Trio was closed is told as stopped
        new.kept.write_text(json.dumps({"id": self.film["id"], "round": "a" * 16, "version": 1, "waiting": False}))
        third = self.studio()
        third.resume()
        self.assertIn("closed while", third.get({"id": self.film["id"], "round": "a" * 16})["errors"][0])
        self.assertFalse(third.kept.exists())

    def test_looking_at_the_lines_takes_nobodys_place(self):
        """Who looks holds a lock for a moment. A plan that comes just then must still get its place."""
        t, s, done = self.t, self.studio(), threading.Event()
        def look():
            while not done.is_set():
                t.studio_goes_first()
                t.Line.holder(t.STUDIO)
        lookers = [threading.Thread(target=look, daemon=True) for _ in range(4)]
        for x in lookers:
            x.start()
        self.addCleanup(done.set)
        for _ in range(12):  # nothing else runs, so each plan has to start
            run = self.plan(s)
            s.thread.join(8)
            self.assertEqual(s.get({"id": self.film["id"], "round": run})["errors"], [])
        line = self.busy()
        for _ in range(8):
            run = self.plan(s, when="wait")
            time.sleep(.65)
            done.set()
            for x in lookers:
                x.join()
            self.assertTrue(t.studio_goes_first())
            done.clear()
            lookers = [threading.Thread(target=look, daemon=True) for _ in range(4)]
            for x in lookers:
                x.start()
            s.do({"do": "stop", "id": self.film["id"], "round": run})
            s.thread.join(8)
        line.leave()

    def test_stop_waiting(self):
        s, _ = self.studio(), self.busy()
        run = self.plan(s, when="wait")
        self.until(self.t.studio_goes_first)
        s.do({"do": "stop", "id": self.film["id"], "round": run})
        s.thread.join(8)
        self.assertEqual((s.asked, s.get({})["active"], self.t.studio_goes_first()), ([], None, False))

    def test_beside_the_research(self):
        t, s, _ = self.t, self.studio(), self.busy()
        week = {"claude": {"5-hour": 90, "Week": 60}, "gpt": {"Week": 87}, "gemini": {"5-hour": 90, "Week": 90}}
        self.limits(week | {"claude": {"5-hour": 20, "Week": 60}})
        self.assertIn("Claude has 20% of its 5-hour limit left. A film plan beside the research needs about 25%", s.get({"ready": "claude,gpt"})["beside"])
        with self.assertRaisesRegex(ValueError, "beside the research"):
            self.plan(s, when="beside")
        with self.assertRaisesRegex(ValueError, "Choose whether"):
            self.plan(s, when="now")
        self.limits(week)
        run, seen = None, []
        s.budget = lambda team: seen.append((t.at_work(), t.Line.holder(t.STUDIO), t.held_by_studio(["claude"]))) or {}
        run = self.plan(s, when="beside")
        s.thread.join(8)
        self.assertEqual(seen[0], ({"turn": "Slow answers"}, "Trio Studio", ""))  # no study, and there is room for a round
        self.assertEqual(s.get({"id": self.film["id"], "round": run})["status"], "reviewed")
        # with a plan working, a round needs enough for both
        line = t.Line(t.STUDIO, "Trio Studio")
        self.assertTrue(line.take())
        self.limits(week | {"claude": {"5-hour": 30, "Week": 60}})
        self.assertIn("A round beside a film plan needs about 35%", t.held_by_studio(["claude"]))
        self.assertEqual(t.held_by_studio(["gpt"]), "")
        line.leave()

    def test_a_round_that_starts_meanwhile_is_told(self):
        s, _ = self.studio(), self.busy()
        run = self.plan(s)
        s.thread.join(8)
        self.assertIn("just started", s.get({"id": self.film["id"], "round": run})["errors"][0])

    def test_models_and_use(self):
        t = self.t
        for i, m in enumerate(("old", "newest")):
            (self.root / f"s{i}/.trio").mkdir(parents=True)
            (self.root / f"s{i}/.trio/models.json").write_text(json.dumps({"claude": {"model": m, "effort": "high", "at": i + 1}}))
        with patch.object(t, "studies", lambda: [{"path": str(self.root / f"s{i}")} for i in (1, 0)]):
            self.assertEqual(t.studio_models()["claude"]["model"], "newest")
            self.assertEqual(t.studio_models()["gpt"]["model"], t.tomllib.loads(t.CONFIG)["ai"]["gpt"]["model"])
        with patch.object(t, "ask_ai", lambda *a, **k: {"shots": []}):
            t.studio_ask("claude", {}, self.root, "x", "shots", 1)
        self.assertTrue(t.usage()[-1]["studio"])
        self.assertEqual(t.used_by(), {})  # no study is charged for it

    def test_gpt_with_a_week_only_and_credits(self):
        """What Codex reports for one real plan: no 5-hour window, and a large balance."""
        t = self.t
        answer = lambda *a: {"account": {"type": "chatgpt"}}
        def check(left, keep=0, **more):
            (self.root / "plan.json").write_text(json.dumps({"keep": {"gpt": keep}}))
            data = {"rows": [{"name": "5-hour", "left": None}, {"name": "Week", "left": left}], "balance": 12000.0} | more
            with patch.object(t.Limits, "read", lambda o, ai: o.last.update({ai: data})), \
                    patch.object(t, "codex_server", return_value=contextlib.nullcontext(answer)):
                return t.studio_budget(["gpt"])
        self.assertEqual(check(87), {})
        self.assertIn("more than 20%", check(20)["gpt"])
        self.assertIn("more than 40%", check(35, keep=40)["gpt"])
        self.assertIn("could not be read", check(87, failed=True)["gpt"])
        self.assertIn("could not be read", check(None)["gpt"])

    def test_fail_closed_before_work(self):
        t, good = self.t, [{"name": "5-hour", "left": 85}, {"name": "Week", "left": 86}]
        data = {"rows": good}
        with patch.object(t.Limits, "read", lambda o, ai: o.last.update({ai: data})):
            self.assertEqual(t.studio_budget(["gemini"]), {})
            for data in [{}, {"failed": True, "rows": good}, {"rows": []}, {"rows": [good[0], {"name": "Week", "left": 20}]}]:
                self.assertIn("gemini", t.studio_budget(["gemini"]))
            data = {"rows": good}
            with patch.object(t.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '{"authMethod":"api_key"}')):
                self.assertIn("subscription", t.studio_budget(["claude"])["claude"])
            with patch.object(t, "codex_server", return_value=contextlib.nullcontext(lambda *a: {"account": {"type": "apiKey"}})):
                self.assertIn("ChatGPT", t.studio_budget(["gpt"])["gpt"])

    def test_codex_credit_report_distinguishes_zero_from_unknown(self):
        t = self.t
        for credits, expected in [
                (None, None), ({}, None), ({"hasCredits": True}, None),
                ({"hasCredits": True, "balance": "0"}, None),
                ({"hasCredits": False, "unlimited": True}, None),
                ({"hasCredits": True, "balance": "4.5"}, 4.5),
                ({"hasCredits": False, "balance": "0"}, 0),
                ({"hasCredits": False}, 0)]:
            def answer(*args):
                return {"rateLimits": {"credits": credits}}
            with self.subTest(credits=credits), patch.object(t, "codex_server", return_value=contextlib.nullcontext(answer)), \
                    patch.object(t.time, "sleep"):
                self.assertEqual(t.limits_gpt(None)[1], expected)

    def login(self):
        srv, link, _ = self.t.make_server(None, ports=(0,))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (srv.shutdown(), srv.server_close()))
        port = srv.server_port
        def fetch(path, headers=None, obj=None):
            conn = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
            conn.request("GET" if obj is None else "POST", path,
                         None if obj is None else json.dumps(obj),
                         {"Host": f"trio.localhost:{port}"} | (headers or {}))
            response = conn.getresponse()
            body = response.read().decode()
            conn.close()
            return response.status, response.headers, body
        self.assertEqual(fetch("/studio")[0], 403)
        self.assertEqual(fetch("/api/studio")[0], 403)
        self.assertEqual(fetch("/api/studio", obj={"do": "create"})[0], 403)
        link_path = link().split(str(port), 1)[1]
        status, headers, _ = fetch(link_path)
        self.assertEqual(status, 303)
        cookie = {"Cookie": headers["Set-Cookie"].split(";")[0]}
        status, headers, page = fetch("/studio", cookie)
        self.assertEqual(status, 200)
        self.assertIn("media-src blob:", headers["Content-Security-Policy"])
        self.assertNotIn("{{NONCE}}", page)
        key = {"X-Trio-Key": page.split('KEY = "')[1].split('"')[0]}
        self.assertIn(key["X-Trio-Key"], fetch("/", cookie)[2])
        self.assertEqual(fetch("/api/studio", cookie)[0], 403)
        return srv, fetch, key

    def test_home_addresses_with_film_and_study(self):
        srv, fetch, key = self.login()
        srv.house.limits.refresh = lambda *a: None
        srv.house.read_memory = lambda: {}
        srv.house.new("Seeds", "Do seeds sprout sooner?")
        self.assertEqual(fetch("/api/studio", key, {"do": "create", "film": film()})[0], 200)
        for path in ("/home", "/tables", "/front", "/credit"):
            with self.subTest(path=path):
                status, _, body = fetch(path, key)
                self.assertEqual(status, 200, body)
                if path == "/front":
                    data = json.loads(body)
                    self.assertEqual(data["studies"][0]["name"], "Seeds")
                    self.assertEqual(data["studio"]["film"]["name"], "A film")

    def test_same_login_separate_api(self):
        srv, fetch, key = self.login()
        self.assertEqual(fetch("/api/studio", key | {"Host": "invalid"})[0], 403)
        reply = fetch("/api/studio", key, {"do": "create", "film": film()})
        self.assertEqual(reply[0], 200, reply[2])
        self.assertEqual(json.loads(fetch("/api/studio", key)[2])["films"][0]["title"], "A film")
        self.assertEqual(srv.house.listed(), [])
        self.assertEqual(fetch("/api/studio", key, {"do": "new-study"})[0], 400)
        self.assertEqual(fetch("/api/studio", key, {"do": "pitch", "id": "../"})[0], 400)


class Makers(unittest.TestCase):
    """Pictures and sounds, with stand-ins only."""
    LINK = "https://files1.oaiusercontent.com/raw?sig=SECRET-LINK"

    def setUp(self):
        self.tmp, self.sent, self.no, self.gate = self.enterContext(temporary.directory(tests=True)), [], {}, None
        env = patch.dict(os.environ, CODEX_HOME=str(self.tmp / "codex"))
        env.start(); self.addCleanup(env.stop)
        self.wav, self.jpg = self.tone(), b"\xff\xd8\xff\xe0\0\4ab\xff\xc0\0\x0b\x08" + struct.pack(">HH", 756, 1344) + b"\1\1\x11\0" + b"\xff\xd9"
        self.png = b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR" + struct.pack(">II", 1672, 941) + b"\x08\2\0\0\0abcd" + b"\0\0\0\0IEND\xaeB`\x82"
        self.s = self.new()
        self.shot = "a" * 16
        f = film()
        f["cut"]["shots"][0]["id"] = self.shot
        self.film = self.s.do({"do": "create", "film": f})["film"]

    def tone(self, long=1, level=300):
        b = io.BytesIO()
        with wave.open(b, "wb") as w:
            w.setparams((1, 2, 48000, 0, "NONE", ""))
            w.writeframes(b"".join(struct.pack("<h", level if i // 60 % 2 else -level) for i in range(int(48000 * long))))
        return b.getvalue()

    def mp4(self, long=5): return b"\0\0\0\x18ftypisom" + b"\0" * 12 + b"mvhd" + struct.pack(">IIIII", 0, 0, 0, 1000, long * 1000) + b"\0" * 90

    def test_made_by_hand(self):
        s, down, do = self.s, self.tmp / "down", lambda **q: self.s.do(q); down.mkdir(); (down / "private.mp4").write_bytes(self.mp4()); os.utime(down / "private.mp4", (1, 1)); at = {"id": self.film["id"], "shot": self.shot}
        with patch.object(hand, "usual", lambda: "C:\\Users\\x\\Downloads"): w = s.get({"waits": "1"})
        self.assertEqual((w["folder"], w["usual"], w["open"]), ("", "C:\\Users\\x\\Downloads", None))
        with self.assertRaisesRegex(ValueError, "Choose the folder"): do(do="hand", site="flow", **at)
        for bad in ("", "down", "/", str(self.tmp / "no"), str(Path.home()), "/tmp", 5, None):
            with self.assertRaises(ValueError): do(do="hand-folder", folder=bad)
        self.assertEqual(do(do="hand-folder", folder=f' "{down}" ')["folder"], str(down))
        for bad in ({"site": "x"}, {"site": []}, {"site": "music"}, {"site": "flow", "shot": ""}, {"site": "flow", "shot": "b" * 16}):
            with self.assertRaises(ValueError): do(**{"do": "hand", **at, **bad})
        now = time.time(); os.utime(down / "private.mp4", (now - 60, now - 60)); real = hand.time.time
        with patch.object(hand.time, "time", lambda: real() + 5): self.assertEqual(do(do="hand", site="flow", **at)["open"]["files"], [])  # the older file is never offered
        s.wait.since = real() + 2; new = lambda name, data: ((down / name).write_bytes(data), os.utime(down / name, (now + 60, now + 60)))
        for name in ("clip one.mp4", "half.mp4.crdownload", "secret.pdf", "trio-shot-1.png", "song.mp3"): new(name, self.mp4())
        os.symlink("/etc/passwd", down / "link.mp4"); self.assertEqual(s.get({"waits": "1"})["open"]["files"], [])  # it may still grow
        x, = s.get({"waits": "1"})["open"]["files"]; self.assertEqual((x["name"], x["makes"]), ("clip one.mp4", "clip")); self.assertEqual(s.get({"hand": x["key"]}), (self.mp4(), "video/mp4")); self.assertEqual(s.get({"waits": "1"})["open"]["files"][0]["key"], x["key"])
        for bad in ("private.mp4", "../film.json", "0" * 16, None):
            with self.assertRaises(ValueError): s.get({"hand": bad})
        made = do(do="hand-take", file=x["key"], own=True)["made"]; self.assertEqual((made["name"], made["makes"], made["seconds"], made["own"], made["hand"], made["shot"]), ("Flow", "clip", 5.0, False, True, self.shot))
        self.assertTrue((down / "clip one.mp4").exists()); w = s.get({"waits": "1"})["open"]; self.assertEqual((w["files"], w["month"]), ([], 1)); self.assertEqual(s.get({"id": self.film["id"], "media": made["id"], "original": "1"})[0], self.mp4())
        new("two.mp4", b"no video"); s.get({"waits": "1"}); x, = s.get({"waits": "1"})["open"]["files"]
        with self.assertRaisesRegex(ValueError, "not a video"): do(do="hand-take", file=x["key"])
        self.assertEqual(do(do="hand-skip", file=x["key"])["open"]["files"], []); s.wait.since -= hand.OPEN + 9
        with self.assertRaises(ValueError): do(do="hand-take", file=x["key"])
        self.assertIsNone(s.get({"waits": "1"})["open"]); do(do="hand-end")

    def test_made_by_hand_in_a_draft(self):
        s, f = self.s, self.film; q = {"id": f["id"], "shot": self.shot}; have = lambda: s.media(s.folder(f["id"])); part = lambda move: draft.parts(f, have(), "en", move)[0]
        s.put(q | {"name": "a.PNG"}, self.png); self.assertEqual(part(True)["picture"]["name"], "Your file"); f["cut"]["shots"][0]["shot"] = "Another text."; self.assertTrue(part(True)["picture"])  # it stays where the person put it
        with patch.object(draft, "ffmpeg", lambda *a: ""): c = s.put(q | {"name": "c.mp4", "own": "1"}, self.mp4())["made"]
        self.assertTrue(c["own"]); self.assertEqual(part(False)["clip"]["id"], c["id"]); self.assertNotIn("clip", [x[0] for x in draft.steps(f, have(), "en", True) if x[1] == self.shot]); self.assertNotIn("picture", [x[0] for x in draft.steps(f, have()[:1], "en", True) if x[1] == self.shot])
        def ff(args, folder, check, limit=900): (folder / "out.wav").write_bytes(self.tone(12)); return ""
        with patch.object(draft, "ffmpeg", ff), patch.object(media, "even", lambda data: (b"even", "Louder.")): x = s.put(q | {"name": "rain.mp3"}, b"mp3")["made"]; m = s.put(q | {"shot": "", "name": "song.m4a"}, b"m4a")["made"]
        self.assertEqual((x["makes"], x["kind"], x["seconds"], x["even"]), ("sound", "mp3", 12.0, True)); self.assertEqual((m["makes"], m["kind"], m["even"]), ("music", "m4a", False)); self.assertEqual([s.get({"id": f["id"], "media": x["id"], **o}) for o in ({}, {"original": "1"})], [(b"even", "audio/mpeg"), (b"mp3", "audio/mpeg")]); self.assertEqual(draft.music(f | {"cut": f["cut"] | {"music": "New words"}}, have())["id"], m["id"])
        got = []; seen = lambda args, folder, check, limit=900: (got.append((args, (folder / args[args.index("-/filter_complex") + 1]).read_text() if "-/filter_complex" in args else "")), '{"input_i": "-20"}')[1]
        with patch.object(draft, "ffmpeg", seen), temporary.directory(tests=True) as tmp: draft.join(f, have(), "en", False, Path(tmp), lambda e: b"x", lambda: None)
        self.assertRegex(got[0][1], r"\[0:a\]aresample.*\[o0\]"); self.assertRegex(got[-1][1], r"\[0:v\]setpts=1\.0000\*PTS")
        for bad in ({"name": "x.exe"}, {"name": "x"}, {"name": ""}, {"name": "x.mp4", "shot": ""}, {"name": "x.png", "shot": "b" * 16}, {"name": "x.png", "shot": None}, {"name": "x.png", "id": "../x"}, {"name": "x.png"}):
            with self.assertRaises(ValueError): s.put(q | bad, b"nothing")

    BLENDER = """#!/usr/bin/python3
import json, os, socket, struct, sys, time
job = json.load(open("job.json")); code = open("scene.py").read(); seen = {}
def no(name, f):
    try: f(); seen[name] = "worked"
    except Exception: seen[name] = "refused"
no("write", lambda: open("/etc/x", "w")); no("own", lambda: open("/blender/x", "w")); no("beside", lambda: open("/film/../x", "w")); no("net", lambda: socket.create_connection(("1.1.1.1", 53), 2)); no("home", lambda: os.listdir("HOME")); no("films", lambda: os.listdir("FILMS"))
seen["env"] = sorted(os.environ); json.dump(seen, open("/film/now.json", "w"))
if "slow" in code: json.dump({"done": 1, "of": 48}, open("/film/now.json", "w")); time.sleep(30)
if "wrong" in code: json.dump({"error": "KeyError: no such input", "at": ["line 2: wrong"]}, open("/film/wrong.json", "w")); sys.exit(7)
if "link" in code: os.symlink("/etc/passwd", "/film/out.png"); sys.exit()
if "nothing" in code: sys.exit()
png = b"\\x89PNG\\r\\n\\x1a\\n\\0\\0\\0\\rIHDR" + struct.pack(">II", job["width"], job["height"]) + b"\\x08\\2\\0\\0\\0abcd" + json.dumps(seen).encode() + b"\\0\\0\\0\\0IEND\\xaeB`\\x82"
mp4 = b"\\0\\0\\0\\x18ftypisom" + b"\\0" * 12 + b"mvhd" + struct.pack(">IIIII", 0, 0, 0, 24, job["frames"]) + b"\\0" * 90
open("/film/out." + ("mp4" if job["clip"] else "png"), "wb").write(mp4 if job["clip"] else png)
"""

    def blender(self, code="import bpy\n# a red ball"):
        place = self.tmp / "tool"; place.mkdir(exist_ok=True); (place / "blender").write_text(self.BLENDER.replace("HOME", str(Path.home())).replace("FILMS", str(self.tmp / "studio"))); (place / "blender").chmod(0o755)
        self.asked = []; self.code = code
        def ask(ai, cfg, folder, prompt, field, minutes, poll, rules): self.asked.append((ai, prompt, field, rules)); return {"about": "A red  ball rolls.", "code": self.code}
        self.s.ask, self.s.places, self.s.card = ask, lambda: {"blender": str(place)}, lambda: type("Card", (), {"take": lambda s: None, "wanted": lambda s: False, "leave": lambda s: None, "fds": lambda s: ()})()

    def order(self, maker, **q):
        self.s.do({"do": "make", "id": self.film["id"], "version": self.film["version"], "shots": [self.shot], "maker": maker} | q); self.s.thread.join(25); self.assertIsNone(self.s.active)
        return self.s.media(self.s.folder(self.film["id"]))[0]

    def test_scene_for_blender(self):
        keys = lambda: [m["key"] for m in self.s.get({})["makers"] if "scene" in (m["makes"], m["of"])]; self.assertEqual(keys(), [])
        with self.assertRaises(ValueError): self.order("claude-scene")
        self.blender(); self.assertEqual(keys(), ["claude-scene", "gpt-scene", "gemini-scene", "blender-picture", "blender-clip"]); self.assertFalse(self.s.get({})["drafts"])
        for bad in ({}, {"scene": "b" * 16}, {"scene": 5}):
            with self.assertRaises(ValueError): self.order("blender-picture", **bad)
        x = self.order("claude-scene"); self.assertEqual((x["state"], x["makes"], x["about"], x["kind"], x["name"]), ("done", "scene", "A red ball rolls.", "json", "Claude")); self.assertNotIn("code", x)
        (ai, prompt, field, rules), = self.asked; self.assertEqual((ai, field), ("claude", "code")); self.assertIn(self.film["cut"]["shots"][0]["shot"], prompt); self.assertIn("Do not run it", rules); self.assertEqual(json.loads(self.s.get({"id": self.film["id"], "media": x["id"]})[0])["code"], self.code)
        p = self.order("blender-picture", scene=x["id"]); self.assertEqual(p["state"], "done", p); self.assertEqual((p["state"], p["width"], p["scene"], p["makes"]), ("done", 720, x["id"], "picture")); data = self.s.get({"id": self.film["id"], "media": p["id"], "original": "1"})[0]
        seen = json.loads(data[data.index(b"{"):data.rindex(b"}") + 1]); self.assertEqual({k: v for k, v in seen.items() if k != "env"}, dict.fromkeys(("write", "own", "beside", "net", "home", "films"), "refused")); self.assertLessEqual(set(seen["env"]), {"HOME", "LANG", "PATH", "PWD", "LD_LIBRARY_PATH", "LC_CTYPE"})
        c = self.order("blender-clip", scene=x["id"]); self.assertEqual((c["state"], c["seconds"]), ("done", float(min(self.film["cut"]["shots"][0]["seconds"], 10)))); self.assertEqual(set(self.s.times()), {"blender", "blender-picture", "blender-clip"}); self.assertNotIn("picture", self.s.choices())
        part = draft.parts(self.film, self.s.media(self.s.folder(self.film["id"])), "en", True)[0]; self.assertEqual((part["clip"]["id"], part["picture"]["id"]), (c["id"], p["id"]))

    def test_scene_for_remotion(self):
        self.blender(); kit = self.tmp / "kit"; code = 'import {AbsoluteFill} from "remotion";\nexport default function Scene() { return <AbsoluteFill/>; }'
        for f in ("node/bin/node", "remotion/node_modules/remotion/package.json", "chrome/chrome-headless-shell"): (kit / f).parent.mkdir(parents=True); (kit / f).write_text("{}")
        (kit / "node/bin/node").write_text((self.tmp / "tool/blender").read_text().replace("scene.py", "scene.jsx").replace("/blender/x", "/remotion/x")); (kit / "node/bin/node").chmod(0o755); places = self.s.places(); self.s.places = lambda: places | {"remotion": str(kit)}
        line = []; self.s.card = lambda: line.append(1) or type("Card", (), {"take": lambda s: None, "wanted": lambda s: False, "leave": lambda s: None, "fds": lambda s: ()})()
        self.assertEqual({m["tool"] for m in self.s.get({})["makers"] if m["makes"] == "scene"}, {"blender", "remotion"}); self.code = code; x = self.order("gpt-remotion"); self.assertEqual((x["state"], x["tool"]), ("done", "remotion")); self.assertIn("Remotion 4", self.asked[-1][1]); self.assertEqual(self.s.choices()["scene"], "gpt-remotion")
        for wrong in ("blender-clip", "claude-scene"):
            with self.assertRaises(ValueError): self.order(wrong, scene=x["id"], wish="x")
        p = self.order("remotion-picture", scene=x["id"]); self.assertEqual((p["state"], p["width"], p["height"]), ("done", 720, 1280)); data = self.s.get({"id": self.film["id"], "media": p["id"], "original": "1"})[0]
        seen = json.loads(data[data.index(b"{"):data.rindex(b"}") + 1]); self.assertEqual({k: v for k, v in seen.items() if k != "env"}, dict.fromkeys(("write", "own", "beside", "net", "home", "films"), "refused")); self.assertNotIn("LD_LIBRARY_PATH", seen["env"])
        c = self.order("remotion-clip", scene=x["id"]); self.assertEqual((c["state"], line), ("done", [])); self.assertIn("remotion-clip", self.s.times())  # it needs no graphics card, so it waits for none
        self.code = code + "\n// wrong"; y = self.order("gpt-remotion"); p = self.order("remotion-picture", scene=y["id"]); self.assertIn("Remotion could not draw", p["why"]); self.code = code; self.order("gpt-remotion", scene=y["id"]); self.assertIn("what Remotion said", self.asked[-1][1])
        for bad, why in (('import fs from "node:fs";\n' + code, "node:fs"), (code + '\nconst x = require("fs");', "loading"), (code + '\nimport("https://x.example/a.js");', "loading"), ('import "./other.css";\n' + code, "other.css"), ('export {x} from "child_process";\n' + code, "child_process"), ("const Scene = () => null; // nothing", "no scene in it")):
            self.code = bad; z = self.order("claude-remotion"); self.assertEqual(z["state"], "failed", bad); self.assertIn(why, z["why"])

    def test_scene_with_a_fault(self):
        self.blender("wrong = 1\nx = wrong + 1  # long enough"); x = self.order("gpt-scene"); p = self.order("blender-picture", scene=x["id"]); self.assertEqual((p["state"], p["fault"]), ("failed", {"error": "KeyError: no such input", "at": ["line 2: wrong"]})); self.assertIn("has a fault", p["why"])
        self.code = "import bpy\n# a better ball"; y = self.order("gpt-scene", scene=x["id"]); self.assertEqual((y["state"], y["was"]), ("done", x["id"])); self.assertIn("KeyError: no such input", self.asked[-1][1]); self.assertIn("wrong + 1", self.asked[-1][1])
        with self.assertRaisesRegex(ValueError, "what should change"): self.order("gpt-scene", scene=y["id"])
        self.order("gemini-scene", scene=y["id"], wish="Warmer light"); self.assertIn("Warmer light", self.asked[-1][1]); self.assertNotIn("KeyError", self.asked[-1][1])
        for code, why in (("import os\nos.listdir('/')  # no", "does not need \\(os\\)"), ("from subprocess import run\nrun('x')", "subprocess"), ("def x(:\n    pass  # broken text", "writing mistake"), ("short", "not a scene"), (5, "not a scene")):
            self.code = code; z = self.order("claude-scene"); self.assertEqual(z["state"], "failed"); self.assertRegex(z["why"], why)
        for code, why in (("# link to somewhere else", "could not be made"), ("# nothing comes out of it", "without a picture")):
            self.code = code; z = self.order("claude-scene"); z = self.order("blender-picture", scene=z["id"]); self.assertEqual((z["state"], "fault" in z), ("failed", False), z); self.assertIn(why, z["why"])
        self.code = "# slow, so that one can stop it"; z = self.order("claude-scene"); threading.Timer(1.5, lambda: self.s.do({"do": "stop", "id": self.film["id"], "round": self.s.active["round"]})).start(); began = time.time(); z = self.order("blender-clip", scene=z["id"]); self.assertEqual(z["state"], "stopped"); self.assertLess(time.time() - began, 10)
        with patch.object(studio.scenes, "MEMORY", 1000): z = self.order("blender-clip", scene=z["scene"]); self.assertIn("too much memory", z["why"])

    GKEY = "AI" "zaINVENTED-key_for.a.test-0123456789"

    def google(self, limit=5, **answers):
        """Google's stand-in: it answers by the start of the path, and notes what it was asked."""
        g, self.asked = studio.google, []
        file = "files/abc-1"; clip = {"id": "v1_x", "steps": [{"type": "user_input", "content": [{"type": "video", "uri": "no"}]}, {"type": "model_output", "content": [{"type": "video", "uri": g.ROOT + file + ":download?alt=media"}]}]}
        song = {"id": "v1_y", "steps": [{"type": "model_output", "content": [{"type": "text", "text": "x"}, {"type": "audio", "data": base64.b64encode(self.wav).decode()}]}]}
        self.answers = {"GET models": b"{}", "GET " + file: b'{"state": "ACTIVE"}', "GET " + file + ":download?alt=media": self.mp4(4), "DELETE ": b"", "clip": clip, "song": song} | answers

        def send(method, url, key=None, body=None, limit=30, most=0):
            self.asked.append((method, url, key, body)); path = f"{method} {url.removeprefix(g.ROOT)}"
            got = self.answers["song" if body["model"] == g.SONG else "clip"] if body else next(v for k, v in sorted(self.answers.items(), key=lambda x: -len(x[0])) if path.startswith(k))
            got = got.pop(0) if isinstance(got, list) else got
            if isinstance(got, Exception): raise got
            return json.dumps(got).encode() if isinstance(got, dict) else got
        self.s.google.send = send
        self.film["cut"]["music"] = "A quiet pulse"; self.film = self.s.do({"do": "save", "id": self.film["id"], "version": self.film["version"], "film": {k: v for k, v in self.film.items() if k not in ("id", "version", "updated")}})["film"]
        self.s.do({"do": "google", "key": f" {self.GKEY}\n", "limit": limit})

    def error(self, code, name="", to=""): return urllib.error.HTTPError("https://secret/" + self.GKEY, code, "x", {"Location": to}, io.BytesIO(json.dumps({"error": {"code": name, "message": "SECRET-TEXT"}}).encode()))

    def pay(self, maker="google-clip-720p", shot=None):
        shot = self.film["id"] if maker == "google-music" else shot or self.shot
        p = self.s.get({"id": self.film["id"], "price": maker, "shot": shot}); self.s.do({"do": "make", "id": self.film["id"], "version": self.film["version"], "shots": [shot], "maker": maker, "cost": p["cost"]}); self.s.thread.join(20); self.assertIsNone(self.s.active)
        return p, self.s.media(self.s.folder(self.film["id"]))[0]

    def test_google_is_paid_once(self):
        paid = lambda: [m["key"] for m in self.s.get({})["makers"] if m["runs"] == "money"]; self.assertEqual(paid(), [])
        for bad in ({}, {"key": "x"}, {"key": 5, "limit": 5}, {"key": self.GKEY + " a", "limit": 5}, {"limit": 0}, {"limit": True}, {"limit": 501}, {"limit": "5"}, {"limit": float("nan")}):
            with self.assertRaises(ValueError): self.s.do({"do": "google", **bad})
        self.google(); self.assertEqual(paid(), ["google-clip-360p", "google-clip-720p", "google-clip-1080p", "google-music"]); self.assertEqual(self.s.get({})["google"], {"on": True, "known": True, "limit": 5, "spent": 0})
        with self.assertRaisesRegex(ValueError, "price is another"): self.s.do({"do": "make", "id": self.film["id"], "version": self.film["version"], "shots": [self.shot], "maker": "google-clip-720p", "cost": 0.01})
        def turn(when, check): raise ValueError("research works")
        self.s.turn = turn  # a paid use needs no place beside the research
        self.asked.clear(); p, x = self.pay(); long = studio.google.long(self.film["cut"]["shots"][0]); self.assertEqual((p["cost"], p["seconds"], p["picture"]), (math.ceil((long * .0696 + .01) * 100) / 100, long, False))
        self.assertEqual((x["state"], x["paid"], x["own"], x["seconds"]), ("done", p["cost"], True, 4.0)); posts = [b for m, _, _, b in self.asked if m == "POST"]; self.assertEqual(len(posts), 1)
        self.assertEqual(posts[0]["response_format"], {"type": "video", "aspect_ratio": self.film["format"], "resolution": "720p", "duration": f"{long}s", "delivery": "uri"}); self.assertIn(self.film["cut"]["shots"][0]["shot"], posts[0]["input"])
        self.assertEqual([u.removeprefix(studio.google.ROOT) for m, u, _, _ in self.asked if m == "DELETE"], ["files/abc-1", "interactions/v1_x"]); self.assertEqual(self.s.get({})["google"]["spent"], p["cost"])
        p, y = self.pay("google-music"); self.assertEqual((y["state"], y["shot"], y["makes"], p["cost"]), ("done", "", "music", .1)); self.assertEqual(draft.music(self.film, self.s.media(self.s.folder(self.film["id"])))["id"], y["id"])
        everything = b"".join(f.read_bytes() for f in self.tmp.rglob("*") if f.is_file()) + repr(self.s.get({})).encode() + repr(self.s.get({"id": self.film["id"]})).encode(); self.assertNotIn(self.GKEY[:12].encode(), everything); self.assertNotIn(self.GKEY, repr([b for _, _, _, b in self.asked]) + repr([u for _, u, _, _ in self.asked]))
        self.s.do({"do": "google", "remove": True}); self.assertEqual((paid(), self.s.google.key, self.s.get({})["google"]["on"]), ([], "", False))
        with self.assertRaises(ValueError): self.s.do({"do": "make", "id": self.film["id"], "version": self.film["version"], "shots": [self.shot], "maker": "google-clip-720p", "cost": p["cost"]})

    def test_google_when_it_goes_wrong(self):
        self.google(); spent = lambda: self.s.get({})["google"]["spent"]
        for exc, words in ((self.error(402, "payment_required"), "balance at Google is used up"), (self.error(401), "does not accept this key"), (self.error(400, "prohibited_content"), "safety rules, so it cost nothing"), (self.error(429), "too much for now"), (self.error(500, "<b>"), r"could not do this \(500\)"), (urllib.error.URLError(ConnectionRefusedError()), "nothing was sent")):
            self.answers["clip"] = exc; _, x = self.pay(); self.assertEqual((x["state"], x.get("paid"), spent()), ("failed", None, 0)); self.assertRegex(x["why"], words); self.assertNotIn("SECRET", x["why"])
        self.answers["clip"] = TimeoutError(); self.asked.clear(); p, x = self.pay(); self.assertEqual((x["state"], x["paid"], spent()), ("unknown", p["cost"], p["cost"])); self.assertIn("may have cost money", x["why"]); self.assertEqual(sum(m == "POST" for m, *_ in self.asked), 1)
        self.answers["clip"] = {"steps": []}; _, x = self.pay(); self.assertEqual((x["state"], spent()), ("failed", round(2 * p["cost"], 2)))
        for uri in ("https://evil.example/files/abc-1", "files/../x", studio.google.ROOT + "files/abc-1:download?alt=media&x=1", 5, None):
            self.answers["clip"] = {"steps": [{"type": "model_output", "content": [{"type": "video", "uri": uri}]}]}; self.asked.clear(); _, x = self.pay("google-clip-360p"); self.assertIn("not one that Trio may open", x["why"]); self.assertEqual([m for m, *_ in self.asked], ["POST"])
        self.s.do({"do": "google", "limit": 50}); ok = {"steps": [{"type": "model_output", "content": [{"type": "video", "uri": "files/abc-1"}]}]}; self.answers["clip"] = ok; down = "GET files/abc-1:download?alt=media"; self.answers[down] = self.error(302, to="https://storage.googleapis.com/x?sig=1"); self.answers["GET https://storage"] = self.mp4(4)
        self.asked.clear(); _, x = self.pay(); self.assertEqual(x["state"], "done"); self.assertEqual([k for _, u, k, _ in self.asked if "storage" in u], [None])
        self.answers[down] = self.error(302, to="https://googleapis.com.evil.example/x"); self.asked.clear(); _, x = self.pay(); self.assertIn("could not fetch it", x["why"]); self.assertFalse([u for _, u, _, _ in self.asked if "evil" in u]); self.assertFalse([m for m, *_ in self.asked if m == "DELETE"])
        with patch.object(studio.google.time, "sleep"): self.answers[down] = [self.error(503), OSError(), self.mp4(4)]; _, x = self.pay(); self.assertEqual(x["state"], "done")
        now = spent(); self.s.do({"do": "google", "limit": math.ceil(now)}); self.s.google.reserve("rest", round(math.ceil(now) - now, 2), "x"); self.asked.clear(); _, x = self.pay("google-music"); self.assertEqual((x["state"], self.asked, "paid" in x), ("failed", [], False)); self.assertIn("$0.00 of your limit", x["why"])
        with self.assertRaises((ValueError, RuntimeError)): self.s.google.reserve("rest", 0, "x")
        with patch.object(studio.google.Account, "month", return_value=f"{time.localtime().tm_year + 1}-01"): self.assertEqual(spent(), 0)

    def test_google_stopped_and_from_a_picture(self):
        self.google(); gate = threading.Event(); real = self.s.google.send
        self.s.google.send = lambda m, *a, **k: (gate.wait(10) if m == "POST" else None, real(m, *a, **k))[1]
        threading.Timer(1, lambda: self.s.do({"do": "stop", "id": self.film["id"], "round": self.s.active["round"]})).start(); began = time.time(); p, x = self.pay(); gate.set()
        self.assertEqual((x["state"], self.s.get({})["google"]["spent"]), ("stopped", p["cost"])); self.assertIn("counts as paid", x["why"]); self.assertLess(time.time() - began, 6)
        folder = self.s.folder(self.film["id"]); (folder / "media").mkdir(exist_ok=True); (folder / "media" / ("c" * 16 + ".jpg")).write_bytes(self.jpg)
        self.s.note(self.film["id"], {"id": "c" * 16, "shot": self.shot, "maker": "x", "name": "x", "makes": "picture", "text": self.film["cut"]["shots"][0]["shot"], "time": 1, "state": "done", "kind": "jpg", "why": "", "size": 9})
        self.asked.clear(); p, x = self.pay(); self.assertTrue(p["picture"]); put = [b for m, _, _, b in self.asked if m == "POST"][-1]["input"]; self.assertEqual((put[0]["mime_type"], base64.b64decode(put[0]["data"]), put[1]["type"]), ("image/jpeg", self.jpg, "text"))
        part = draft.parts(self.film, self.s.media(folder), "en", True)[0]; self.assertEqual((part["clip"]["id"], part["picture"]["id"]), (x["id"], "c" * 16))

    def test_the_key_is_closed_to_other_programs(self):
        code = "import sys, time; sys.path.insert(0, %r)\nfrom makers import google; from pathlib import Path\na = google.Account(Path(%r)); a.hold(sys.stdin.readline().strip()); print('ready', flush=True); sys.stdin.readline()" % (str(ROOT), str(self.tmp / "g.json"))
        p = subprocess.Popen([sys.executable, "-B", "-c", code], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True); self.addCleanup(p.stdout.close); self.addCleanup(p.wait); self.addCleanup(p.stdin.close)
        p.stdin.write(self.GKEY + "\n"); p.stdin.flush(); self.assertEqual(p.stdout.readline(), "ready\n")
        for name in ("mem", "environ", "maps", "fd"):
            look = "import os,sys; f=sys.argv[1]; print(os.listdir(f) if f.endswith('fd') else open(f,'rb').read(1))"
            r = subprocess.run([sys.executable, "-c", look, f"/proc/{p.pid}/{name}"], capture_output=True, text=True); self.assertIn("PermissionError", r.stderr, name)
        self.assertNotIn(self.GKEY, Path(f"/proc/{p.pid}/cmdline").read_text())
        from makers import google; a = google.Account(self.tmp / "g.json"); a.send = lambda *x, **k: b"{}"
        with patch.object(google, "closed", lambda: False), self.assertRaisesRegex(ValueError, "did not keep"): a.connect(self.GKEY, 5)
        self.assertEqual((a.key, a.state()["on"]), ("", False))

    def test_dropped_file_reaches_the_shot(self):
        with patch.dict(os.environ, TRIO_HOME=str(self.tmp / "home")):
            import trio, urllib.request, urllib.error
            (self.tmp / "home").mkdir(); shutil.copytree(self.tmp / "studio", self.tmp / "home/studio"); server, link = trio.make_server(None, ports=(0,))[:2]; threading.Thread(target=server.serve_forever, daemon=True).start(); self.addCleanup(server.server_close); self.addCleanup(server.shutdown)
            base, host = f"http://127.0.0.1:{server.server_port}", f"{trio.HOST}:{server.server_port}"; ask = lambda path, data=None, **h: urllib.request.urlopen(urllib.request.Request(base + path, data, {"Host": host} | h), timeout=10)
            class Stay(urllib.request.HTTPRedirectHandler): redirect_request = lambda *a: None
            try: urllib.request.build_opener(Stay).open(urllib.request.Request(link().replace(f"http://{host}", base), headers={"Host": host}))
            except urllib.error.HTTPError as e: cookie = e.headers["Set-Cookie"].split(";")[0]
            key = re.search(r'KEY ?= ?"([^"]+)"', ask("/studio", Cookie=cookie).read().decode())[1]; to = "/api/studio/file?" + urllib.parse.urlencode({"id": self.film["id"], "shot": self.shot, "name": "a.png"})
            with self.assertRaises(urllib.error.HTTPError) as no: ask(to, self.png)
            self.assertEqual(no.exception.code, 403); self.assertEqual(json.loads(ask(to, self.png, **{"X-Trio-Key": key}).read())["made"]["width"], 1672)
            with patch.object(studio.Studio, "LARGEST", 10), self.assertRaises((urllib.error.HTTPError, urllib.error.URLError)): ask(to, self.png, **{"X-Trio-Key": key})

    def new(self):
        s = studio.Studio(self.tmp / "studio", None, lambda: dict.fromkeys(studio.TEAM, {"model": "demo"}), lambda _: contextlib.nullcontext(),
                          lambda when, check: contextlib.nullcontext(), lambda team: {a: self.no[a] for a in team if a in self.no}, None, self.call)
        self.addCleanup(s.close)
        return s

    def call(self, ai, folder, prompt, stop, apps):
        self.sent.append((ai, prompt, apps, list(folder.iterdir())))
        if self.gate:
            self.gate(stop)
        if ai == "gemini":
            (folder / "picture.jpg").write_bytes(self.jpg)
            (folder / "note.sh").write_text("ignored")
            return []
        if apps:
            item = {"type": "mcp_tool_call", "tool": "sound.generate_audio", "result": {"content": [
                {"type": "resource_link", "mimeType": "audio/wav", "size": len(self.wav), "_meta": {"openai/downloadUrl": self.LINK}},
                {"type": "resource_link", "mimeType": "application/octet-stream", "size": 9, "_meta": {"openai/downloadUrl": self.LINK}}]}}
            return [{"type": "item.started", "item": item}, {"type": "item.completed", "item": item}]
        thread = "01a2b26c-0000-7000-8000-" + f"{len(self.sent):012d}"
        d = self.tmp / "codex" / "generated_images" / thread
        d.mkdir(parents=True)
        (d / "x.png").write_bytes(self.png)
        return [{"type": "thread.started", "thread_id": thread}]

    def make(self, maker, **more):
        return self.s.do({"do": "make", "id": self.film["id"], "version": 1, "shots": [self.shot], "maker": maker} | more)["round"]

    def got(self, run):
        self.s.thread.join(8)
        d = self.s.get({"id": self.film["id"]})
        self.assertIsNone(self.s.active)
        return next(x for x in d["media"] if x["id"] == run)

    def test_a_picture_and_a_sound_for_a_shot(self):
        for maker, size, kind in (("chatgpt-picture", (1672, 941), "image/png"), ("gemini-picture", (1344, 756), "image/jpeg")):
            run = self.make(maker)
            x = self.got(run)
            self.assertEqual((x["state"], x["width"], x["height"], x["shot"], x["text"]), ("done", *size, self.shot, "Hands"))
            self.assertEqual(self.s.get({"id": self.film["id"], "media": run}), (self.png if "png" in kind else self.jpg, kind))
        with patch("makers.chatgpt_sound.fetch", lambda url, size, most: self.wav), patch("media.even", lambda data: (b"ID3 louder", "Louder by 20 dB")):
            run = self.make("chatgpt-sound")
            x = self.got(run)
        self.assertEqual((x["state"], x["seconds"], x["text"], x["why"]), ("done", 1.0, "Tock", "Louder by 20 dB"))
        self.assertEqual(self.s.get({"id": self.film["id"], "media": run}), (b"ID3 louder", "audio/mpeg"))
        self.assertEqual(self.s.get({"id": self.film["id"], "media": run, "original": "1"}), (self.wav, "audio/wav"))
        self.assertEqual([(a, len(apps), files) for a, _, apps, files in self.sent], [("gpt", 0, []), ("gemini", 0, []), ("gpt", 1, [])])
        for _, prompt, _, _ in self.sent:
            self.assertNotIn("private screening note", prompt)
        kept = b"".join(f.read_bytes() for f in (self.tmp / "studio").rglob("*") if f.is_file()) + json.dumps(self.s.get({"id": self.film["id"]})).encode()
        self.assertNotIn(b"SECRET-LINK", kept)
        self.assertEqual(sorted(f.suffix for f in (self.tmp / "studio" / self.film["id"] / "media").iterdir()), [".jpg", ".mp3", ".png", ".wav"])
        with self.assertRaises(ValueError):
            self.s.get({"id": self.film["id"], "media": "b" * 16})

    def test_an_unknown_outcome_is_not_sent_again(self):
        def lost(stop):
            raise RuntimeError("SECRET-LINK")
        self.gate = lost
        x = self.got(self.make("chatgpt-picture"))
        self.assertEqual((x["state"], len(self.sent)), ("unknown", 1))
        self.assertNotIn("SECRET", json.dumps(x))
        entry = {"id": "c" * 16, "shot": self.shot, "maker": "chatgpt-sound", "name": "ChatGPT", "makes": "sound", "text": "Tock", "time": 1}
        for sent, state in ((True, "unknown"), (False, "stopped")):
            studio.write(self.s.kept, {"id": self.film["id"], "round": "c" * 16, "waiting": not sent, "version": 1, "make": {"orders": [dict(entry, id="d" * 16), entry], "at": 1}, "sent": sent and "c" * 16})
            self.s = self.new()
            self.s.resume()
            self.assertIsNone(self.s.active)
            self.assertFalse(self.s.kept.exists())
            self.assertEqual(self.s.get({"id": self.film["id"]})["media"][0]["state"], state)
        self.assertEqual(len(self.sent), 1)

    def test_what_comes_back_is_checked(self):
        good = self.jpg
        for bad in (b"<html>", b"", b"\x89PNG\r\n\x1a\n", good[:-2], good.replace(struct.pack(">H", 756), b"\0\1"), b"\xff\xd8\xff\xe0\0\0" + b"\xff\xd9"):
            self.jpg = bad
            self.assertEqual(self.got(self.make("gemini-picture"))["state"], "failed", bad)
        secret = self.tmp / "secret.jpg"
        secret.write_bytes(good)
        self.call, real = None, self.call
        self.s.call = lambda ai, folder, *_: (folder / "picture.jpg").symlink_to(secret) or []
        self.assertEqual(self.got(self.make("gemini-picture"))["state"], "failed")
        self.s.call = lambda *a: []
        self.assertEqual(self.got(self.make("chatgpt-sound"))["why"], "ChatGPT ended without a sound.")
        with patch.dict(media.MOST, picture=20):
            self.jpg, self.s.call = good, real
            self.assertIn("larger", self.got(self.make("gemini-picture"))["why"])
        for bad in (b"RIFFxxxxWAVE", b"", self.tone(.1)):
            with self.assertRaises(ValueError):
                media.sound(bad)
        self.assertFalse((self.tmp / "studio" / self.film["id"] / "media").exists() and list((self.tmp / "studio" / self.film["id"] / "media").iterdir()))

    def test_only_from_the_sound_apps_own_host(self):
        from makers import chatgpt_sound as c
        opened = []

        class Answer(io.BytesIO):
            pass

        def opener(*handlers):
            self.assertTrue(c.Stay in handlers)
            return type("O", (), {"open": lambda _, url, timeout: opened.append(url) or Answer(b"12345")})()
        with patch("urllib.request.build_opener", opener):
            for url in ("http://a.oaiusercontent.com/x", "https://oaiusercontent.com/x", "https://a.oaiusercontent.com.evil.org/x", "https://evil.org/a.oaiusercontent.com",
                        "https://u" + "@" + "a.oaiusercontent.com/x", "https://a.oaiusercontent.com:8443/x", "https://evil.org#.oaiusercontent.com", "file:///etc/passwd", None, 5):
                with self.assertRaises(ValueError):
                    c.fetch(url, 5, 99)
            for size in (0, -1, 100, "5", None, True):
                with self.assertRaises(ValueError):
                    c.fetch(self.LINK, size, 99)
            self.assertEqual(opened, [])
            self.assertEqual(c.fetch(self.LINK, 5, 99), b"12345")
            for size in (4, 6):
                with self.assertRaisesRegex(ValueError, "complete"):
                    c.fetch(self.LINK, size, 99)
        self.assertIsNone(c.Stay().redirect_request(None, None, 302, "", {}, "https://b.oaiusercontent.com/x"))
        with patch("urllib.request.build_opener", side_effect=OSError(self.LINK)):
            with self.assertRaises(ValueError) as e:
                c.fetch(self.LINK, 5, 99)
        self.assertNotIn("SECRET", str(e.exception))

    def test_the_person_decides_and_can_stop(self):
        on, go = threading.Event(), threading.Event()

        def wait(stop):
            on.set()
            while not stop() and not go.is_set():
                time.sleep(.01)
            if stop():
                raise RuntimeError
        self.gate = wait
        run = self.make("chatgpt-picture")
        self.assertTrue(on.wait(5))
        with self.assertRaisesRegex(ValueError, "round to finish"):
            self.make("gemini-picture")
        with self.assertRaises(ValueError):
            self.s.do({"do": "delete", "id": self.film["id"], "version": 1})
        f = film("Renamed")
        f["cut"]["shots"][0]["id"] = self.shot
        self.assertEqual(self.s.do({"do": "save", "id": self.film["id"], "version": 1, "film": f})["film"]["version"], 2)
        self.s.do({"do": "stop", "id": self.film["id"], "round": run})
        self.assertEqual(self.got(run)["state"], "stopped")
        self.no = {"gpt": "GPT has 12% of its week left."}
        x = self.got(self.make("chatgpt-sound", version=2))
        self.assertEqual((x["state"], x["why"], len(self.sent)), ("failed", self.no["gpt"], 1))
        for bad in ({"maker": "blender"}, {"maker": None}, {"shots": ["b" * 16]}, {"shots": None}, {"shots": []}, {"shots": [self.shot] * 2}, {"shots": [None]}, {"version": 1}, {"when": "now"}):
            with self.assertRaises(ValueError):
                self.make(**({"maker": "chatgpt-picture", "version": 2} | bad))
        paid = type("Paid", (), dict(KEY="paid", NAME="Paid", MAKES="picture", FROM="shot", RUNS="money", AI=None))
        with patch.dict(studio.MAKERS, paid=paid), self.assertRaisesRegex(ValueError, "yet"):
            self.make("paid", version=2)
        self.assertEqual(len(self.sent), 1)

    def test_several_one_after_the_other(self):
        ids = [c * 16 for c in "abcd"]
        f = film()
        f["cut"]["shots"] = [dict(seconds=2, shot=f"Shot {c}", voice="", fx="") | {"id": c} for c in ids]
        self.film = self.s.do({"do": "create", "film": f})["film"]
        states = lambda: {x["shot"][0]: x["state"] for x in self.s.get({"id": self.film["id"]})["media"]}

        def odd(stop):
            n = len(self.sent)
            self.assertEqual(self.s.active["make"]["at"], n - 1)
            self.assertIn(f"picture {n} of 4", self.s.active["step"])
            if n == 2:
                raise RuntimeError
            self.jpg = b"no picture" if n == 3 else good
        good, self.gate = self.jpg, odd
        self.got(self.make("gemini-picture", shots=ids))
        self.assertEqual((states(), len(self.sent)), (dict(a="done", b="unknown", c="failed", d="done"), 4))
        self.assertEqual(self.s.get({})["choices"], {"picture": "gemini-picture"})
        # the person stops at the second one, or the plan runs low before it
        for how in ("stop", "low"):
            self.film, self.sent = self.s.do({"do": "create", "film": f})["film"], []

            def end(stop):
                if how == "stop" and len(self.sent) == 2:
                    self.s.do({"do": "stop", "id": self.film["id"], "round": self.s.active["round"]})
                    raise RuntimeError
                if how == "low":
                    self.no = {"gemini": "Gemini has 9% of its week left."}
            self.gate, self.jpg = end, good
            self.got(self.make("gemini-picture", shots=ids))
            rest = "stopped" if how == "stop" else "failed"
            self.assertEqual((states(), len(self.sent)), (dict(a="done", b=rest, c=rest, d=rest), 2 if how == "stop" else 1))
            self.assertFalse(self.s.kept.exists())
        self.assertIn("9%", self.s.get({"id": self.film["id"]})["media"][0]["why"])

    # The programs on this computer, with a stand-in for each tool

    FAKE = """#!/usr/bin/env python3
import json, os, sys, time, wave
from pathlib import Path
script, out, place = Path(sys.argv[3]).stem, Path(sys.argv[4]), Path(sys.argv[5])
note = lambda x: open(place / "calls.txt", "a").write(x + chr(10))
note("open " + script)
if (place / "broken").exists(): sys.exit(1)
(out / "ready.json").write_text("{}")
n = 1
while (out / "alive").exists():
    f = out / f"job-{n}.json"
    if not f.exists(): time.sleep(.02); continue
    j = json.loads(f.read_text()); note(json.dumps(j)); ok, more = True, {}
    if (place / "slow").exists():
        while (out / "alive").exists(): time.sleep(.02)
        break
    if "language" in j: more = {"words": [["Hi", 0.1, 0.4], ["there", 0.4, 0.9]]}
    elif "BAD" in j["text"]: ok = False
    else: (out / j["to"]).write_bytes((place / ("x." + j["to"].split(".")[1])).read_bytes())
    (out / "t").write_text(json.dumps({"ok": ok} | more)); (out / "t").replace(out / f"done-{n}.json"); n += 1
note("closed " + script)
"""

    def tools(self, *names):
        self.place = self.tmp / "tool"
        exe = self.place / ".venv/bin/python"
        exe.parent.mkdir(parents=True)
        exe.write_text(self.FAKE)
        exe.chmod(0o755)
        mp4 = b"\0\0\0\x18ftypisom" + bytes(12) + b"\0\0\0\x6cmvhd" + bytes(12) + struct.pack(">II", 1000, 2500) + bytes(80)
        for kind, data in (("png", self.png), ("wav", self.wav), ("mp4", mp4)):
            (self.place / ("x." + kind)).write_bytes(data)
        self.where, self.why, self.want = {n: str(self.place) for n in names or studio.pc.TOOLS}, [], []
        test = self

        class Card:
            def take(self): return test.why[0] if test.why else None
            def wanted(self): return bool(test.want and test.want.pop(0))
            def fds(self): return ()
            def leave(self): test.left = True
        self.s.card, self.s.places = Card, lambda: self.where
        self.enterContext(patch.object(studio.media, "ffmpeg", return_value="ffmpeg"))
        p = patch("draft.join", self.join); p.start(); self.addCleanup(p.stop)
        self.joined = []

    def join(self, film, media, lang, move, folder, load, check):
        self.joined.append([{k: v and v["id"] for k, v in p.items() if k != "shot"} for p in studio.draft.parts(film, media, lang, move)])
        (folder / "film.mp4").write_bytes((self.place / "x.mp4").read_bytes())
        return "film.mp4", ["A note."]

    def calls(self):
        out = [x if x[0] != "{" else json.loads(x) for x in (self.place / "calls.txt").read_text().splitlines()]
        (self.place / "calls.txt").write_text("")
        return out

    def story(self, *texts, music="Piano", languages="English"):
        f = film() | {"languages": languages}
        f["cut"] |= {"music": music, "shots": [dict(seconds=2, shot=t, voice="EN — Hi there\nES — Hola", fx="", id=c * 16) for t, c in zip(texts, "abcdef")]}
        self.film = self.s.do({"do": "create", "film": f})["film"]

    def draft(self, **more):
        run = self.s.do({"do": "draft", "id": self.film["id"], "version": 1, "lang": "en", "move": True} | more)["round"]
        return self.got(run)

    def test_first_page_card_range_and_signs(self):
        self.assertEqual((self.s.front()["says"], self.s.front()["film"]["pictures"], self.s.front()["latest"]), ("1 film", [], []))
        self.tools()
        self.story("One", "Two")
        d = self.s.get({"id": self.film["id"], "draft": "1"})
        self.assertEqual(d["range"], [round(d["seconds"] * 0.9), round(d["seconds"] * 1.4)])
        self.draft()
        card = self.s.front()
        self.assertEqual(len(studio.read(self.s.root / "drafts.json")), 1)
        self.assertEqual(self.s.films(), [])  # far too quick to be true, so the next estimate does not learn from it
        self.assertEqual((card["film"]["shots"], len(card["film"]["pictures"]), card["bar"], card["says"]), (2, 2, None, "2 films"))
        self.assertIn("The draft film is ready.", [x["text"] for x in card["latest"]])
        self.assertEqual([x["text"] for x in card["latest"]].count("Picture ready."), 2)
        self.assertTrue(all(x["ready"] for x in card["tools"] if x["name"] == "Kokoro"))
        self.assertEqual(draft.between(100, [0.8, 1.2]), [76, 132])
        self.assertEqual(pc.pictured("A bus stop in the rain."), "A bus stop in the rain. Without writing: all signs, screens and labels are blank.")
        for asked in ('A sign that says "Late"', "The title on a card", "Un cartel escrito a mano"):
            self.assertEqual(pc.pictured(asked), asked)

    def test_a_draft_film(self):
        self.tools()
        self.story("One", "Two")
        d = self.s.get({"id": self.film["id"], "draft": "1", "move": "1"})
        self.assertEqual((d["make"], d["langs"], d["missing"]), ({"picture": 2, "clip": 2, "voice": 2, "words": 2, "music": 1}, ["en"], []))
        self.assertGreater(d["seconds"], self.s.get({"id": self.film["id"], "draft": "1"})["seconds"])
        x = self.draft()
        self.assertEqual((x["state"], x["makes"], x["seconds"], x["why"]), ("done", "film", 2.5, "A note."))
        calls = self.calls()
        # each tool opens once, and gets only a text and numbers
        self.assertEqual([c for c in calls if isinstance(c, str)], [f"{w} run_{t}" for t in ("comfyui", "chatterbox", "whisper", "acestep") for w in ("open", "closed")])
        jobs = [c for c in calls if isinstance(c, dict)]
        self.assertEqual([j.get("text") for j in jobs], [pc.pictured("One"), pc.pictured("Two")] * 2 + ["Hi there", "Hi there", None, None, "Piano"])
        self.assertTrue(all(isinstance(v, int) or k in ("text", "to", "from", "language") for j in jobs for k, v in j.items()))
        self.assertTrue(all(all(p[k] for k in ("picture", "clip", "voice")) for p in self.joined[0]))
        self.assertEqual(self.sent, [])  # no plan was used
        # again: all is there. With another text only what belongs to it is made
        self.draft()
        self.assertEqual(self.calls(), [])
        f = self.s.get({"id": self.film["id"]})["film"]
        f["cut"]["shots"][0]["shot"] = "New"
        self.s.do({"do": "save", "id": self.film["id"], "version": 1, "film": f})
        self.draft(version=2)
        self.assertEqual([j["text"] for j in self.calls() if isinstance(j, dict)], [pc.pictured("New")] * 2)
        # a picture that ChatGPT made for the present text is newer, so it stays and is moved
        run = self.make("chatgpt-picture", version=2)
        self.got(run)
        self.draft(version=2)
        self.assertEqual([j.get("frames") for j in self.calls() if isinstance(j, dict)], [49])
        self.assertEqual(self.joined[-1][0]["picture"], run)

    def test_a_draft_says_how_far_it_is(self):
        self.tools()
        self.story("One", "Two")
        self.want = [False, True]  # it lets an experiment in between
        said, steps = [], self.s.steps
        def told(*a):
            steps(*a)
            said.append((self.s.active["step"], self.s.get({})["active"]["bar"]))
        with patch.object(self.s, "steps", told):
            began = time.time()
            self.draft(move=False)
        text, bars = [t for t, _ in said if not t.startswith("Opening")], [b for _, b in said]
        at = [b["step"] for t, b in said if not t.startswith("Opening")]
        self.assertEqual({b["of"] for b in bars}, {8})  # two pictures, two voices, two subtitles, music and the joining
        self.assertEqual((sorted(set(at)), at, bars[-1]["step"]), (list(range(1, 9)), sorted(at), 8))
        self.assertIn("Opening Z-Image on this PC for the pictures", [t for t, _ in said])
        self.assertTrue(all(0 <= b["done"] < 1 and began < b["end"] < began + 900 for b in bars))
        film_, film_["cut"]["shots"][0]["id"] = self.s.get({"id": self.film["id"]})["film"], "a" * 16
        self.assertEqual([self.s.says(film_, x) for x in (("picture", "b" * 16, "zimage-picture"), ("voice", "a" * 16, "chatterbox-voice"), ("words", "a" * 16, ""), ("music", "", "acestep-music"))],
                         ["Picture for shot 2, with Z-Image on this PC", "Voice for shot 1, with Chatterbox on this PC", "Subtitles for shot 1, with Whisper on this PC", "Music, with ACE-Step on this PC"])
        self.assertFalse([t for t in text if "ComfyUI" in t])

    def test_a_late_step_moves_the_end(self):
        now = time.time()
        self.s.active = {"bar": {"of": 4, "step": 2, "spent": 30, "at": now - 100, "need": 20, "after": 50}}
        b = self.s.bar()["bar"]
        self.assertAlmostEqual(b["end"], now + 52, delta=2)
        self.assertAlmostEqual(b["done"], 130 / 182, delta=0.01)
        self.s.active["bar"]["at"] = 0  # it waits for an experiment
        self.assertEqual(self.s.bar(), {})
        self.s.active = None

    def test_a_draft_goes_on(self):
        self.tools()
        self.story("One", "BAD", "Three")
        x = self.draft(move=False)
        got = {(m["shot"][:1], m["makes"]): m for m in self.s.get({"id": self.film["id"]})["media"]}
        self.assertEqual((x["state"], got["b", "picture"]["state"], got["c", "picture"]["state"]), ("done", "failed", "done"))
        self.assertIn("could not make this one", x["why"])
        self.calls()
        # an experiment waits: the tool closes after the present thing, and opens again later
        self.story("One", "Two", music="")
        self.want = [False, True]
        self.draft(move=False)
        self.assertEqual([c for c in self.calls() if isinstance(c, str)][:4], ["open run_comfyui", "closed run_comfyui", "open run_chatterbox", "closed run_chatterbox"])
        self.want = [True]
        self.story("One", "Two", music="")
        self.draft(move=False)
        self.assertEqual([c for c in self.calls() if isinstance(c, str)][:4], ["open run_comfyui", "closed run_comfyui"] * 2)
        # one tool does not open, the others go on
        self.where = {k: v for k, v in self.where.items() if k != "chatterbox"}
        self.story("One", music="No music")
        x = self.draft(move=False)
        self.assertEqual((x["state"], x["why"][:7]), ("done", "A note."))
        self.assertIsNone(self.joined[-1][0]["voice"])
        self.assertIn("Chatterbox was not found", x["why"])

    def test_a_draft_waits_stops_and_survives(self):
        self.tools()
        self.story("One", music="")
        self.why = [{"why": "An experiment comes first", "end": 5}]
        start = lambda: self.s.do({"do": "draft", "id": self.film["id"], "version": 1, "lang": "en", "move": False})["round"]
        run = start()
        self.until(lambda: self.s.active.get("why"))
        self.assertEqual(self.s.get({})["active"]["why"]["end"], 5)
        self.assertFalse(self.s.busy())
        self.s.close()  # Trio loads a new version: the draft goes on afterwards
        self.assertTrue(self.s.kept.is_file())
        old, self.s = self.s, self.new()
        self.s.card, self.s.places, self.why = old.card, old.places, []
        self.s.resume()
        run = self.s.active["round"]
        self.assertEqual(self.got(run)["state"], "done")
        self.assertFalse(self.s.kept.exists())
        # the person stops it in the middle of something: the tool ends
        self.calls()
        self.story("One", music="")
        (self.place / "slow").touch()
        run = start()
        self.until(lambda: "text" in (self.place / "calls.txt").read_text())
        self.s.do({"do": "stop", "id": self.film["id"], "round": run})
        self.assertEqual(self.got(run)["state"], "stopped")
        self.until(lambda: "closed" in (self.place / "calls.txt").read_text())
        self.assertTrue(self.left)

    def until(self, fn):
        end = time.time() + 5
        while not fn():
            self.assertLess(time.time(), end)
            time.sleep(0.02)

    def test_one_thing_on_this_computer(self):
        self.tools("comfyui", "kokoro")
        self.story("One")
        names = {m["key"] for m in self.s.get({})["makers"]}
        self.assertTrue({"wan-clip", "kokoro-voice", "chatgpt-picture"} <= names and "chatterbox-voice" not in names)
        for maker, why in (("wan-clip", "picture first"), ("chatterbox-voice", "can't be started")):
            with self.assertRaisesRegex(ValueError, why):
                self.make(maker)
        x = self.got(self.make("kokoro-voice"))
        self.assertEqual((x["state"], x["lang"], self.calls()[1]["text"]), ("done", "es", "Hola"))
        self.got(self.make("zimage-picture"))
        x = self.got(self.make("wan-clip"))
        self.assertEqual((x["state"], x["kind"], x["seconds"]), ("done", "mp4", 2.5))
        self.assertEqual(self.s.get({"id": self.film["id"], "media": x["id"]})[1], "video/mp4")
        # what comes back is checked, not trusted
        (self.place / "x.png").write_bytes(b"no picture")
        x = self.got(self.make("zimage-picture"))
        self.assertEqual((x["state"], x["why"]), ("failed", "What came back is not a picture that Trio can show."))

    def test_texts_for_a_draft(self):
        import draft
        self.assertEqual([studio.pc.spoken("EN — Hi: you\nES — Hola\nmás", x) for x in ("en", "es")], ["Hi: you", "Hola\nmás"])
        self.assertEqual(studio.pc.spoken("En casa. Es tarde", "es"), "En casa. Es tarde")
        self.assertEqual([studio.pc.frames(s) for s in (1, 2, 5, 40)], [25, 49, 121, 121])
        for said, want in (("Spanish (Latin America)", ["es"]), ("English and Spanish", ["en", "es"]), ("", ["en"])):
            self.assertEqual(draft.languages({"languages": said}), want)
        self.assertEqual([draft.quiet(x) for x in ("", "Silence.", "No music", "Silence before the reveal, then piano")], [True, True, True, False])
        rows = draft.lines("A small paper boat drifts across the quiet lake, carrying its own light.", [], 0, 4)
        self.assertEqual(" ".join(t for _, _, t in rows), "A small paper boat drifts across the quiet lake, carrying its own light.")
        self.assertEqual([t for _, _, t in rows], ["A small paper boat drifts across the", "quiet lake, carrying its own light."])
        self.assertEqual([t for _, _, t in draft.lines("A small boat finds its way across the lake. Then it stops.", [], 0, 4)],
                         ["A small boat finds its", "way across the lake.", "Then it stops."])  # no word on its own
        self.assertEqual("".join(t for _, _, t in draft.lines("x" * 90, [], 0, 4)), "x" * 90)
        self.assertTrue(all(a < b and len(t) < 45 for a, b, t in rows) and all(x[1] <= y[0] for x, y in zip(rows, rows[1:])))

    def test_shot_identifiers(self):
        shots = [dict(seconds=1, shot="x", voice="", fx="", id="a" * 16)] * 2
        with self.assertRaises(ValueError):
            studio.cut({"shots": shots})
        with self.assertRaises(ValueError):
            studio.cut({"shots": [shots[0] | {"id": "../x"}]})
        self.assertNotIn("id", studio.cut(film()["cut"] | {"shots": [shots[0] | {"seconds": 10}]}, 10)["shots"][0])

    def test_sounds_are_evened_out(self):
        ff = shutil.which("ffmpeg")
        if ff:
            self.assertTrue(media.even(self.tone(3))[0])
        self.assertEqual(media.even(self.wav, lambda _: None), (None, "Not made louder: ffmpeg was not found."))
        for i, said in (("-50.0", "Louder by 30"), ("-10.0", "Quieter by 10"), ("-68.0", "Louder by 35"), ("-inf", "Almost silent"), ("nan", "Almost silent")):
            seen = []

            def run(cmd, input, **_):
                seen.append(cmd)
                self.assertEqual(input, self.wav)
                return subprocess.CompletedProcess(cmd, 0, b"m" * 900, ('[x]\n{ "input_i" : "%s" }\n' % i).encode())
            self.assertIn(said, media.even(self.wav, lambda _: "ff", run)[1])
        self.assertIsNone(media.even(self.wav, lambda _: "ff", lambda *a, **k: (_ for _ in ()).throw(OSError()))[0])

    def test_one_call_of_the_real_command(self):
        import trio
        bin = self.tmp / "bin"
        bin.mkdir()
        (bin / "codex").write_text(f"#!{sys.executable}\nimport json,os,sys\n"
            "from pathlib import Path\nseen = Path(__file__).parent.parent / 'seen'\n"
            "json.dump([sys.argv[1:], os.getcwd(), [k for k in os.environ if k.endswith('API_KEY')]], open(seen, 'a')); open(seen, 'a').write('\\n')\n"
            "print(json.dumps({'type': 'thread.started', 'thread_id': 't'})); print('no json'); print('3')\n"
            "sys.exit('SECRET-LINK' if seen.with_name('break').exists() else 0)\n")
        (bin / "codex").chmod(0o755)
        seen, work = self.tmp / "seen", self.tmp / "work"
        work.mkdir()
        with patch.dict(os.environ, PATH=f"{bin}:{os.environ['PATH']}", OPENAI_API_KEY="x", TRIO_HOME=str(self.tmp / "home")):
            events = trio.studio_call("gpt", work, "P", lambda: False, ("connector_x",))
            (self.tmp / "break").touch()
            with self.assertRaises(trio.Unavailable) as e:
                trio.studio_call("gpt", work, "P", lambda: False)
        self.assertNotIn("SECRET", str(e.exception))
        self.assertEqual([x["type"] for x in events], ["thread.started"])
        (a, where, keys), (b, _, _) = [json.loads(x) for x in seen.read_text().splitlines()]
        self.assertEqual((where, keys, a[a.index("-s") + 1], a[a.index("--effort") + 1]), (str(work), [], "read-only", "low"))
        self.assertIn('approval_policy="never"', a)
        self.assertEqual([x for x in a if x.startswith("apps.")], ["apps._default.enabled=false", "apps.connector_x.enabled=true"])
        self.assertEqual(b[b.index("--disable") + 1], "apps")
        code = (ROOT / "makers/scenes.py").read_text(); self.assertEqual(re.findall(r"subprocess\.(?:Popen|run|call)\(.{52}", code), ['subprocess.Popen(["prlimit", "--fsize=1000000000", *sealed(self.place']); self.assertNotRegex(code, r"os\.system|popen|exec\(|eval\(|shell=")
        for f in {*(ROOT / "makers").glob("*.py")} - {ROOT / "makers" / "pc.py", ROOT / "makers" / "scenes.py"}:  # a maker starts nothing by itself; pc.py only the scripts in pc/, scenes.py only the sealed Blender
            self.assertNotRegex(f.read_text(), r"subprocess|os\.system|popen|exec\(|eval\(")


if __name__ == "__main__":
    unittest.main()
