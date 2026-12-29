"""Offline checks for the project page, including a real FilmLoop with stand-in tools."""
import json
import re
from html.parser import HTMLParser
import threading
import time
import unittest
from unittest.mock import patch

import test_loop
import test_loop_worker
import studio
import trio
import workspaces


class Projects(unittest.TestCase):
    service = test_loop.Worker.service
    turn = test_loop.Worker.turn
    budget = test_loop.Worker.budget
    unexpected = test_loop.Worker.unexpected

    def setUp(self):
        test_loop.Worker.setUp(self)
        self.pid = self.s.projects()["films"][self.ident]
        self.plan_rows = [dict(number=1, change="Slow down the opening.")]
        self.sent, self.bad = [], set()
        self.msg = dict(do="project-send", id=self.pid, message="a"*16, included_only=True,
                        text="Improve the opening", team=list(studio.TEAM), kind="work", **test_loop.LIMITS)

    def ask(self, ai, cfg, directory, prompt, field, minutes, poll, rules, **extra):
        if self.s.loop and self.s.loop.data:
            return test_loop_worker.Films.ask(self, ai, cfg, directory, prompt, field, minutes, poll, rules, **extra)
        self.assertTrue(self.inside)
        self.assertEqual(rules, studio.RULES)
        self.assertNotIn("private note", prompt)
        ctx = json.loads(prompt.rsplit("\n", 1)[1])
        self.sent.append((ai, field, ctx))
        self.on_ask()
        if ai in self.bad or prompt.startswith("Bring") and "final" in self.bad:
            raise OSError("private failure")
        if field != "plan":
            return {field: test_loop.HOSTILE}
        return dict(plan=dict(headline=test_loop.HOSTILE, why="Leave time for the words.",
                              jobs={a: "Watch timing " + a for a in ctx["team"]}, films=self.plan_rows))

    def get(self):
        return self.s.get({"project": self.pid})

    def send(self, **over):
        self.s.do(self.msg | over)
        self.s.desk.thread.join(10)
        self.assertFalse(self.s.desk.thread.is_alive())
        self.assertFalse(self.s.problem)
        return self.get()["messages"][-1]

    def start(self, m, **over):
        return self.s.do(dict(do="project-start", id=self.pid, message=m["id"],
                              digest=m["digest"], included_only=True) | over)

    def test_reads_zero_one_and_many_without_writing(self):
        self.s = self.service(False)
        other = self.s.do(dict(do="project-new", name="Empty"))["id"]
        self.assertEqual(self.s.get(dict(project=other))["messages"], [])
        self.assertEqual(self.get()["ready"], [])
        for i in range(20):
            self.s.do(dict(do="create", film=test_loop.film() | dict(title=str(i)), project=self.pid))
        files = lambda: {f: f.stat().st_mtime_ns for f in self.s.root.rglob("*")}
        before = files()
        self.assertFalse(self.get()["messages"])
        self.assertEqual(before, files())
        self.send(kind="question", text="What's new?")
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(len(self.sent[0][-1]["films"]), 21)
        self.assertEqual(self.get()["messages"][0]["answer"], test_loop.HOSTILE)
        self.assertEqual(self.s.get(dict(id=self.ident))["film"], self.p)

    def test_discussion_replay_reserve_and_disabled_start(self):
        self.s = self.service(False)
        self.blocked["gemini"] = "Too little left"
        self.bad.add("final")
        with self.assertRaises(ValueError):
            self.s.do(self.msg | dict(included_only=False))
        m = self.send()
        self.assertEqual(m["state"], "plan")
        self.assertEqual([x[1] for x in self.sent], ["plan", "plan", "criticism", "plan"])
        self.assertEqual(len(self.budgets), 5)
        self.assertNotIn("private failure", str(self.get()))
        self.assertEqual(self.send(), m)
        self.assertEqual(len(self.sent), 4)
        with self.assertRaises(ValueError):
            self.s.do(self.msg | dict(text="Different"))
        with self.assertRaisesRegex(ValueError, "switched off"):
            self.start(m)
        self.assertFalse(self.s.kept.exists())
        self.assertFalse(list(self.s.root.glob("*/loop-*")))

    def test_switches_and_shared_rules(self):
        folder = self.root / "sample"
        (folder / ".trio").mkdir(parents=True)
        with patch.object(trio, "studies", lambda: [dict(path=str(folder))]):
            self.s.desk.switched = trio.studio_team
            (folder / ".trio/off-gemini").touch()
            self.assertEqual(self.get()["team"], ["claude", "gpt"])
            with self.assertRaises(ValueError):
                self.s.do(self.msg)
            self.s.do(dict(do="project-save", id=self.pid, same=dict(about="Ink"), base=dict(about="Keep the red kite")))
            m = self.send(team=["claude", "gpt"])
            self.assertEqual(list(m["plan"]["jobs"]), ["claude", "gpt"])
            self.assertTrue(all(ai != "gemini" and ctx["shared"]["about"] == "Ink" for ai, _, ctx in self.sent))
            self.s.do(dict(do="project-save", id=self.pid, same=dict(about=""), base=dict(about="Ink")))
            self.assertFalse(self.s.same(self.ident))
            with self.assertRaises(ValueError):
                self.start(m)

    def test_change_later_and_single_failure(self):
        self.bad.add("gpt")
        m = self.send()
        self.assertEqual(m["plan"]["films"][0]["id"], self.ident)
        self.plan_rows = [dict(number=0, title="New idea", change="Show a wave.", seconds=4)]
        new = self.send(do="project-change", parent=m["id"], text="Make a new one instead.", message="b"*16)
        self.assertIn("change this plan", self.sent[-1][-1])
        self.assertEqual(self.get()["messages"][0]["state"], "changed")
        self.assertEqual(len(self.s.get({})["films"]), 1)
        self.s.do(dict(do="project-later", id=self.pid, message=new["id"]))
        for old in (new, m):
            with self.assertRaises(ValueError):
                self.start(old)
        self.assertFalse(self.s.active)

    def test_no_path_or_action_from_a_reply(self):
        self.plan_rows = [dict(number="../other", change="Try it")]
        self.assertEqual(self.send()["state"], "stopped")
        self.assertFalse(self.s.active)
        self.plan_rows = [dict(number=0, title="../other", seconds=4, change=test_loop.HOSTILE, paid=True, do="make")]
        m = self.send(message="b"*16)
        self.assertNotIn("paid", m["plan"]["films"][0])
        self.assertFalse((self.root / "other").exists())
        self.assertEqual(len(self.s.get({})["films"]), 1)

    def test_restart_no_lost_or_replayed_requests(self):
        self.s = self.service(False)
        def interrupt():
            if len(self.sent) == 2:
                self.s.closed = True
                raise InterruptedError
        self.on_ask = interrupt
        self.assertEqual(self.send()["state"], "talking")
        self.on_ask = lambda: None
        self.s = self.service(False)
        self.s.resume()
        self.s.desk.thread.join(10)
        m, = self.get()["messages"]
        self.assertEqual(m["state"], "plan")
        self.assertEqual(len(self.sent), 5)
        self.assertEqual([a for a, field, _ in self.sent[:3]], list(studio.TEAM))
        self.assertFalse(self.s.kept.exists())

    def test_stop_discussion_is_durable_and_double_send_does_not_repeat(self):
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        self.on_ask = lambda: (entered.set(), release.wait(5))
        self.s.do(self.msg)
        self.assertTrue(entered.wait(5))
        self.s.do(self.msg)
        self.s.do(dict(do="project-stop", id=self.pid, message=self.msg["message"]))
        self.assertEqual(self.get()["messages"][0]["state"], "stopped")
        release.set()
        self.s.desk.thread.join(5)
        self.s = self.service(False)
        self.s.resume()
        self.assertIsNone(self.s.desk.thread)
        self.assertEqual(len(self.sent), 1)

    def test_missing_answer_and_weekly_estimate(self):
        self.bad.add("claude")
        m = self.send(kind="question")
        self.assertEqual(m["state"], "answered")
        self.assertEqual([a for a, _, _ in self.sent], ["claude", "gpt"])
        self.bad.clear()
        self.on_ask = lambda: self.remaining.update({self.sent[-1][0]: self.remaining[self.sent[-1][0]] - .25})
        self.send(message="b"*16)
        self.assertEqual(self.get()["estimates"], {"claude": .25, "gemini": .25})

    def test_approval_is_bound_to_prices_plan_and_all_films(self):
        other = self.s.do(dict(do="create", film=test_loop.film(), project=self.pid))["film"]
        self.plan_rows *= 2
        self.plan_rows[1] = dict(number=2, change="Slow down")
        m = self.send()
        for over in (dict(included_only=1), dict(digest="wrong")):
            with self.assertRaises(ValueError):
                self.start(m, **over)
        with patch.dict(studio.google.RATE, {"720p": 1}):
            with self.assertRaises(ValueError):
                self.start(m)
        path = self.s.desk.path(self.pid)
        changed = studio.read(path)
        changed[0]["plan"]["limits"]["week"] += 1
        studio.write(path, changed)
        with self.assertRaises(ValueError):
            self.start(m)
        studio.write(path, [m])
        self.s.do(dict(do="save", id=other["id"], version=1, film=other))
        with self.assertRaises(ValueError):
            self.start(m)
        self.assertFalse(self.s.active)
        self.assertFalse(list(self.s.root.glob("*/loop-*")))

    def test_new_take_or_move_invalidates_approval(self):
        m = self.send()
        self.s.note(self.ident, dict(id="c"*16, makes="film", state="failed"))
        with self.assertRaises(ValueError):
            self.start(m)
        again = self.send(message="b"*16)
        self.s.do(dict(do="film-move", id=self.ident, project=""))
        with self.assertRaises(ValueError):
            self.start(again)
        self.assertFalse(self.s.active)

    def two(self):
        self.plan_rows.append(dict(number=0, title="Second", seconds=4, change="Add a shadow"))
        self.s.call = None
        self.held = 0
        self.joins = []
        self.after = self.change = lambda *a: None
        self.enterContext(patch.object(studio.draft, "ffmpeg", lambda *a: test_loop_worker.Films.ff(self, *a)))
        return self.send()

    def wait(self):
        end = time.monotonic() + 15
        while self.s.active and time.monotonic() < end:
            self.s.thread.join(.1)
        self.assertFalse(self.s.active)
        self.assertFalse(self.s.problem)
        return self.get()["messages"][0]

    def test_plan_makes_only_approved_versions_in_order(self):
        self.s.google.key = "fake"
        m = self.two()
        self.start(m, films=[], team=["claude"], week=50, paid=True)
        result = self.wait()
        self.assertEqual(result["state"], "finished", result)
        self.assertEqual([r["status"] for r in result["results"]], ["your turn"]*2)
        self.assertEqual(result["results"][0]["id"], self.ident)
        self.assertEqual(self.s.get({"id": self.ident})["film"], self.p)
        self.assertEqual(len(self.joins), 2)
        self.assertEqual(len(self.get()["ready"]), 2)
        self.assertEqual(self.turns, ["wait"]*3)
        for i, r in enumerate(result["results"]):
            d = self.s.loop.load(r["id"], r["round"])
            self.assertEqual(d["limits"], test_loop.LIMITS)
            self.assertEqual(d["brief"]["project direction"], self.plan_rows[i]["change"])
            self.assertFalse(any(o["runs"] == "money" for o in d["orders"]))
            self.assertFalse(set(d["tool_ids"]) & {m.KEY for m in studio.google.MAKERS})
        self.assertTrue(all(ctx["your focus on this project"] == m["plan"]["jobs"][ai] for ai, _, ctx in self.calls))
        with self.assertRaises(ValueError):
            self.start(m)

    def test_new_project_stays_empty_until_start_and_obeys_shared_rules(self):
        self.pid = self.msg["id"] = self.s.do(dict(do="project-new", name="Blank", same=dict(
            about="Silent", audience="Students", format="1:1", languages="English")))["id"]
        self.plan_rows = []
        self.s.desk.switched = lambda: ["claude", "gpt"]
        self.msg["team"] = ["claude", "gpt"]
        m = self.two()
        self.assertNotIn(self.pid, self.s.projects()["films"].values())
        self.start(m)
        r, = self.wait()["results"]
        d = self.s.loop.load(r["id"], r["round"])
        self.assertEqual(set(d["authors"].values()), {"claude", "gpt"})
        self.assertEqual(d["brief"]["format"], "1:1")
        self.assertEqual(d["brief"]["the same in every film of this project"]["about"], "Silent")
        self.assertEqual(self.s.projects()["films"][r["id"]], self.pid)

    def test_limit_halts_plan_without_starting_another_film(self):
        m = self.two()
        self.blocked["claude"] = "At the reserve"
        self.start(m)
        result = self.wait()
        self.assertEqual(result["state"], "interrupted")
        self.assertEqual(result["results"][0]["status"], "limit")
        self.assertEqual(len(self.s.get({})["films"]), 1)
        self.assertFalse(self.calls)

    def test_stop_during_restart_and_no_guess_between_films(self):
        m = self.two()
        # Simulate the process disappearing just after writing the restart pointer.
        with patch.object(threading, "Thread") as thread:
            self.start(m)
            thread.call_args.kwargs["args"][0].close()
        self.s.thread = None
        self.s.active = None
        pending = self.s.desk.history(self.pid)[0]
        pending["state"] = "stopping"
        self.s.desk.store(self.pid, pending)
        self.s = self.service()
        self.s.resume()
        self.assertFalse(self.s.active)
        self.assertFalse(self.s.kept.exists())
        self.assertEqual(self.get()["messages"][0]["state"], "stopped")
        self.assertFalse(self.calls)
        pending["state"] = "running"
        self.s.desk.store(self.pid, pending)
        self.s.resume()
        self.assertEqual(self.get()["messages"][0]["state"], "interrupted")
        self.assertFalse(self.s.active)

    def test_graphics_card_wait_and_whole_stop(self):
        m = self.two()
        waiting = threading.Event()
        class Occupied:
            def take(self):
                waiting.set()
                return {"why": "A study goes first", "end": None}

        self.s.card = Occupied
        self.s.has = lambda tool: tool == "comfyui"
        self.start(m)
        self.assertTrue(waiting.wait(5))
        end = time.monotonic() + 5
        while time.monotonic() < end and not self.s.get({})["active"].get("why"):
            time.sleep(.01)
        active = self.s.get({})["active"]
        self.assertTrue(active["waiting"])
        self.assertEqual(active["why"]["why"], "A study goes first")
        self.s.do(dict(do="project-stop", id=self.pid, message=m["id"]))
        self.assertEqual(self.wait()["state"], "stopped")
        self.assertFalse(self.joins)

    def blocked_start(self):
        m = self.two()
        entered, release = threading.Event(), threading.Event()
        self.addCleanup(release.set)
        def pause(phase, _):
            if len(self.calls) == 1:
                entered.set()
                release.wait(5)
        self.after = pause
        self.start(m)
        self.assertTrue(entered.wait(5))
        with self.assertRaises(ValueError):
            self.start(m)
        return m, release

    def test_stop_one_film_continues(self):
        m, release = self.blocked_start()
        self.s.do(dict(do="stop", id=self.ident, round=self.s.active["round"]))
        release.set()
        result = self.wait()
        self.assertEqual([r["status"] for r in result["results"]], ["stopped", "your turn"])

    def test_change_during_first_film_blocks_second(self):
        m, release = self.blocked_start()
        self.s.do(dict(do="project-save", id=self.pid, same=dict(music="Quiet")))
        release.set()
        result = self.wait()
        self.assertEqual(result["state"], "interrupted")
        self.assertEqual(len(result["results"]), 1)
        self.assertEqual(len(self.s.get({})["films"]), 1)

    def test_stop_whole_plan_and_message_during_work(self):
        m, release = self.blocked_start()
        self.s.do(self.msg | dict(message="b"*16, kind="question"))
        self.s.do(dict(do="project-stop", id=self.pid, message=m["id"]))
        release.set()
        result = self.wait()
        self.s.desk.thread.join(5)
        self.assertEqual(self.get()["messages"][-1]["state"], "answered")
        self.assertEqual(result["state"], "stopped")
        self.assertEqual(len(self.s.get({})["films"]), 1)
        self.assertFalse(self.s.kept.exists())


class Page(unittest.TestCase):
    def test_project_controls_and_closed_films_in_both_modes(self):
        class Elements(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if name := dict(attrs).get("id"):
                    self.ids.setdefault(name, []).append((tag, dict(attrs)))

        script = (test_loop.ROOT / "studio_project.js").read_text()
        self.assertNotRegex(script, r"innerHTML|outerHTML|document.write|\beval\(|\bfetch\(")
        for enabled in (False, True):
            with patch.object(studio, "LOOP", enabled):
                page = workspaces.pages(test_loop.ROOT)["/studio"]
            html = Elements()
            html.ids = {}
            html.feed(page)
            self.assertIn(script, page)
            for name in set(re.findall(r'\$\("([A-Za-z-]+)"\)', script)):
                self.assertEqual(len(html.ids.get(name, [])), 1, name)
            for name in ("allFilms", "samebox", "projectMenu"):
                (tag, attrs), = html.ids[name]
                self.assertEqual(tag, "details")
                self.assertNotIn("open", attrs)
            self.assertIn("What the project knows", page)
            self.assertIn("@media(max-width:850px){.projectGrid{grid-template-columns:minmax(0,1fr)", page)
            self.assertIn("digest:m.digest", page)
            self.assertIn('if(button.disabled || check && !check.checked)return', page)


if __name__ == "__main__":
    unittest.main()
