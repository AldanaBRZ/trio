"""Offline checks for the project page, including a real FilmLoop with stand-in tools."""
import contextlib
import json
import re
from html.parser import HTMLParser
import shutil
import subprocess
import threading
import time
import unittest
from unittest.mock import patch

import test_loop
import test_loop_worker
import studio
import studio_project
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
        self.plan_rows = [dict(number=1, short="The first words stay longer.", change="Slow down the opening.")]
        self.on_ask = lambda *args: None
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
        self.on_ask(ai, field, poll)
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
        self.s.desk.thread.join(60)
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
        self.assertEqual(self.budgets, [list(studio.TEAM), ["gpt"], ["claude"]])
        self.assertNotIn("private failure", str(self.get()))
        self.assertEqual(self.send(), m)
        self.assertEqual(len(self.sent), 4)
        with self.assertRaises(ValueError):
            self.s.do(self.msg | dict(text="Different"))
        with self.assertRaisesRegex(ValueError, "project plans is switched off during testing"):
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

    def test_missing_study_does_not_switch_an_ai_back_on(self):
        study = self.root / "sample"
        (study / ".trio").mkdir(parents=True)
        (study / ".trio/off-gpt").touch()
        with patch.object(trio, "studies", return_value=[dict(path=study), dict(path=self.root / "gone")]):
            self.assertNotIn("gpt", trio.studio_team())

    def test_one_ai_can_answer_but_cannot_plan(self):
        team = ["gpt"]
        self.s.desk.switched = lambda: team
        with self.assertRaisesRegex(ValueError, "two AIs"):
            self.s.do(self.msg | dict(team=team))
        self.assertFalse(self.sent or self.get()["messages"])
        self.assertEqual(self.send(team=team, kind="question")["state"], "answered")
        self.assertEqual(len(self.sent), 1)

    def test_replay_rejects_changed_film_limits(self):
        self.send()
        for field in ("minutes", "week"):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, "already in use"):
                self.s.do(self.msg | {field: self.msg[field]+1})
        self.assertEqual(len(self.sent), 5)

    def test_thread_start_failure_stops_message(self):
        with patch.object(threading.Thread, "start", side_effect=RuntimeError), self.assertRaises(RuntimeError):
            self.s.do(self.msg)
        self.assertIsNone(self.s.desk.current)
        self.assertIsNone(self.s.desk.thread)
        self.assertEqual(self.get()["messages"][0]["state"], "stopped")
        self.s.resume()
        self.assertFalse(self.sent)
        self.assertEqual(self.send(message="b"*16)["state"], "plan")

    def test_change_later_and_single_failure(self):
        self.bad.add("gpt")
        m = self.send()
        self.assertEqual(m["plan"]["films"][0]["id"], self.ident)
        self.plan_rows = [dict(number=0, title="New idea", short="A wave fills the screen.", change="Show a wave.", seconds=4)]
        new = self.send(do="project-change", parent=m["id"], text="Make a new one instead.", message="b"*16)
        self.assertIn("change this plan", self.sent[-1][-1])
        self.assertEqual(self.get()["messages"][0]["state"], "changed")
        self.assertEqual(len(self.s.get({})["films"]), 1)
        self.s.do(dict(do="project-later", id=self.pid, message=new["id"]))
        for old in (new, m):
            with self.assertRaises(ValueError):
                self.start(old)
        self.assertFalse(self.s.active)

    def test_prompts_describe_only_available_material(self):
        shot = self.p["cut"]["shots"][0]
        shot["id"] = "1"*16
        studio.write(self.s.folder(self.ident) / "film.json", self.p)
        picture = dict(id="2"*16, shot=shot["id"], state="done", makes="picture", text="old")
        self.s.note(self.ident, picture)
        self.s.note(self.ident, dict(id="3"*16, makes="film", state="failed"))
        with patch.object(self.s, "generate", wraps=self.s.generate) as generate:
            row, = self.send()["plan"]["films"]
        self.assertTrue(row["first"])
        for call in generate.call_args_list:
            self.assertIn("Build only on the material", call.args[1])
            self.assertIn("title or its own code", call.args[1])
        for _, _, ctx in self.sent:
            f, = ctx["films"]
            self.assertEqual((f["pictures"], f["sounds"], f["available"]), (0, 0, "written shot list only"))
            self.assertEqual((f["picture_directions"], f["sound_directions"]), (1, 1))
        card, = self.s.get({})["films"]
        self.assertTrue(card["written"])
        self.assertIn("0 of 1 picture", card["state"])
        self.s.note(self.ident, picture | dict(text=shot["shot"]))
        self.s.note(self.ident, picture | dict(id="4"*16, makes="sound", hand=True))
        self.send(message="b"*16, kind="question")
        f, = self.sent[-1][2]["films"]
        self.assertEqual((f["pictures"], f["sounds"], f["available"]), (1, 1, "pieces, no watchable film"))
        self.assertFalse(self.s.get({})["films"][0].get("written"))
        self.s.note(self.ident, dict(id="6"*16, makes="film", kind="mp4", state="done", time=1))
        self.assertFalse(self.get()["ready"])
        self.s.keep(self.ident, "5"*16, "mp4", test_loop_worker.MP4)
        self.s.note(self.ident, dict(id="5"*16, makes="film", kind="mp4", state="done", time=1))
        self.send(message="c"*16, kind="question")
        self.assertEqual(self.sent[-1][2]["films"][0]["available"], "watchable draft")

    def test_words_of_a_plan_are_never_rewritten(self):
        """Titles start with numbers themselves, so "film 09 EN" must not turn into the ninth film."""
        words = "Film 09 EN starts sooner. A film 30 people can follow."
        row = dict(number=1, short="See film 1 A.", change=words)
        def numbered(ai, prompt, field, **kwargs):
            self.assertIn("List numbers belong only", prompt)
            return dict(plan=dict(headline="Film 09 EN", why=words, jobs={a: "Film 09 EN" for a in "ABC"}, films=[row])) \
                if field == "plan" else {field: words}
        self.s.generate = numbered
        m = self.send()
        self.assertEqual((m["plan"]["headline"], m["plan"]["why"], m["plan"]["films"][0]["change"]), ("Film 09 EN", words, words))
        self.assertEqual(m["plan"]["films"][0]["title"], self.p["title"])
        self.assertEqual(self.send(kind="question", message="b"*16)["answer"], words)

    def test_restore_changed_plan_keeps_waiting_parent(self):
        parent = self.send()
        def aside(ai, field, poll):
            if field == "criticism":
                self.s.do(dict(do="project-later", id=self.pid, message=parent["id"]))
        self.on_ask = aside
        child = self.send(do="project-change", parent=parent["id"], message="b"*16)
        self.s.do(dict(do="project-later", id=self.pid, message=child["id"]))
        for m in (parent, child):
            self.s.do(dict(do="project-restore", id=self.pid, message=m["id"], digest=m["digest"]))
        self.assertEqual([m["state"] for m in self.get()["messages"]], ["plan", "plan"])
        self.assertFalse(self.s.active or self.calls)

    def test_restore_checks_plan_film_team_and_prices_without_starting(self):
        m = self.send()
        later = dict(do="project-later", id=self.pid, message=m["id"])
        restore = later | dict(do="project-restore", digest=m["digest"])
        self.s.do(later)
        self.assertEqual(self.get()["messages"][0]["plan"], m["plan"])
        with patch.dict(studio.google.RATE, {"720p": 1}), self.assertRaisesRegex(ValueError, "new plan"):
            self.s.do(restore)
        with patch.object(self.s.desk, "switched", lambda: studio.TEAM[:2]), self.assertRaisesRegex(ValueError, "new plan"):
            self.s.do(restore)
        self.s.do(restore)
        self.assertEqual(self.get()["messages"][0]["state"], "plan")
        self.assertFalse(self.s.active or self.calls or self.s.kept.exists())
        with self.assertRaises(ValueError):
            self.start(m, included_only=False)
        self.s.do(later)
        self.s.do(dict(do="save", id=self.ident, version=1, film=self.p))
        with self.assertRaisesRegex(ValueError, "new plan"):
            self.s.do(restore)
        self.assertEqual(self.get()["messages"][0]["state"], "later")
        self.assertEqual(len(self.sent), 5)

    def test_short_plan_and_exact_directions_are_both_approved(self):
        m = self.send()
        row, = m["plan"]["films"]
        for field in ("short", "change"):
            self.assertEqual(row[field], self.plan_rows[0][field])
            self.assertEqual(self.sent[-1][2]["proposals"][0]["films"][0][field], row[field])
            saved = self.s.desk.history(self.pid)[0]
            saved["plan"]["films"][0][field] += "!"
            self.s.desk.store(self.pid, saved)
            with self.assertRaisesRegex(ValueError, "changed"):
                self.start(m)
            self.s.desk.store(self.pid, m)
        self.assertFalse(self.s.active)
        plan = dict(headline="Opening", why="More time. Clearer words.", jobs={"A": "Timing"}, films=self.plan_rows)
        got = lambda **bad: studio_project.proposal(dict(plan=plan | bad), ["A"], [row])
        self.assertEqual(got(jobs={"A": "Pace vs. sound"})["jobs"]["A"], "Pace vs. sound")
        long = "word " * 60
        self.assertLessEqual(len(got(jobs={"A": long})["jobs"]["A"]), 60)
        film = got(films=[row | dict(short=long, change=long)])["films"][0]
        self.assertTrue(len(film["short"]) <= 140 and film["short"].endswith("word…"))
        self.assertEqual(film["change"].split(), long.split())
        for bad in (dict(why=""), dict(jobs={"A": ""}), dict(films=[row | dict(short=" ")])):
            with self.assertRaises(ValueError):
                got(**bad)

    def test_old_plan_without_short_opens_and_can_be_changed(self):
        self.send()
        old = self.s.desk.history(self.pid)[0]
        del old["plan"]["films"][0]["short"]
        old.pop("confirmed", None)
        old["digest"] = studio_project.digest(old["plan"])
        self.s.desk.store(self.pid, old)
        self.assertFalse(self.get()["confirmed"])
        self.assertEqual(self.get()["messages"][0]["plan"], old["plan"])
        new = self.send(do="project-change", parent=old["id"], message="b"*16)
        self.assertEqual(new["state"], "plan")
        previous = self.sent[-1][2]["change this plan"]["films"][0]
        self.assertEqual(previous["change"], self.plan_rows[0]["change"])

    def test_forged_confirmation_and_changed_team(self):
        forged = dict(self.msg, confirmed=True, kind="question")
        del forged["included_only"]
        with self.assertRaisesRegex(ValueError, "subscription"):
            self.s.do(forged)
        self.assertFalse(self.sent)
        self.send(kind="question")
        self.s = self.service()
        self.assertTrue(self.get()["confirmed"])
        other = self.s.do(dict(do="project-new", name="Empty"))["id"]
        with self.assertRaisesRegex(ValueError, "subscription"):
            self.s.do(forged | dict(id=other))
        team = list(studio.TEAM[1:])
        self.s.desk.switched = lambda: team
        self.assertFalse(self.get()["confirmed"])
        with self.assertRaisesRegex(ValueError, "changed"):
            self.s.do(forged | dict(message="b"*16))
        with self.assertRaisesRegex(ValueError, "subscription"):
            self.s.do(forged | dict(message="b"*16, team=team))
        self.assertEqual(len(self.sent), 1)
        self.send(team=team, message="b"*16)
        self.assertTrue(self.get()["confirmed"])
        self.s.desk.switched = None
        self.assertFalse(self.get()["confirmed"])

    def test_confirmation_expires_from_tick_and_never_approves_start(self):
        first = self.send()
        with self.assertRaisesRegex(ValueError, "subscription"):
            self.start(first, included_only=False)
        with patch.object(studio_project, "time") as clock:
            clock.time.return_value = first["time"] + 30*86400 - 1
            self.assertTrue(self.get()["confirmed"])
            changed = self.send(do="project-change", parent=first["id"], message="b"*16, included_only=False)
            self.assertEqual(changed["state"], "plan")
            clock.time.return_value += 1
            self.assertFalse(self.get()["confirmed"])
            with self.assertRaisesRegex(ValueError, "subscription"):
                self.s.do(self.msg | dict(message="c"*16, included_only=False, confirmed=True))
            self.send(message="c"*16, kind="question")
            self.assertTrue(self.get()["confirmed"])
        self.assertFalse(self.s.active)

    def test_question_uses_fresh_week_above_saved_reserve(self):
        team = ["gpt", "gemini"]
        self.s.desk.switched = lambda: team
        self.s.budget = trio.studio_budget
        weeks = dict(gpt=90, gemini=73)

        def read(limits, ai):
            limits.last[ai] = dict(rows=[dict(name="Week", left=weeks[ai]), dict(name="5-hour", left=80)])

        (self.root / "plan.json").write_text(json.dumps({"keep": {"gpt": 60, "gemini": 20}}))
        account = contextlib.nullcontext(lambda *args: {"account": {"type": "chatgpt"}})
        with patch.object(trio, "codex_server", return_value=account), patch.object(trio.Limits, "read", read):
            self.assertFalse(self.get()["estimates"])
            self.send(team=team, kind="question")
            weeks["gemini"] = None
            self.send(team=team, kind="question", message="b"*16)
            weeks["gpt"] = 60
            self.send(team=team, kind="question", message="c"*16)
        self.assertEqual([a for a, _, _ in self.sent], ["gemini", "gpt", "gemini"])

    def test_question_uses_minimum_reserve_too(self):
        team = ["gpt", "gemini"]
        self.s.desk.switched = lambda: team
        self.s.budget = trio.studio_budget
        (self.root / "plan.json").write_text(json.dumps({"keep": {"gpt": 0, "gemini": 30}}))
        def read(limits, ai):
            limits.last[ai] = dict(rows=[dict(name="Week", left=50 if ai == "gpt" else 70)])
        account = contextlib.nullcontext(lambda *args: {"account": {"type": "chatgpt"}})
        with patch.object(trio, "codex_server", return_value=account), patch.object(trio.Limits, "read", read):
            self.send(team=team, kind="question")
        self.assertEqual([a for a, _, _ in self.sent], ["gemini"])

    def test_no_path_or_action_from_a_reply(self):
        self.plan_rows = [dict(number="../other", short="More light.", change="Try it")]
        self.assertEqual(self.send()["state"], "stopped")
        self.assertFalse(self.s.active)
        self.plan_rows = [dict(number=0, title="../other", seconds=4, short="More light.",
                               change=test_loop.HOSTILE, paid=True, do="make")]
        m = self.send(message="b"*16)
        self.assertNotIn("paid", m["plan"]["films"][0])
        self.assertFalse((self.root / "other").exists())
        self.assertEqual(len(self.s.get({})["films"]), 1)

    def test_restart_no_lost_or_replayed_requests(self):
        self.s = self.service(False)
        def interrupt(ai, field, poll):
            if field == "criticism":
                self.s.closed = True
                raise InterruptedError
        self.on_ask = interrupt
        self.assertEqual(self.send()["state"], "talking")
        self.on_ask = lambda *args: None
        self.s = self.service(False)
        self.s.resume()
        self.s.desk.thread.join(60)
        m, = self.get()["messages"]
        self.assertEqual(m["state"], "plan")
        self.assertEqual(len(self.sent), 5)
        self.assertCountEqual([a for a, field, _ in self.sent[:3]], studio.TEAM)
        self.assertFalse(self.s.kept.exists())

    def test_two_proposals_finish_together(self):
        team = list(studio.TEAM[:2])
        self.s.desk.switched = lambda: team
        both = threading.Barrier(2, timeout=5)

        def together(ai, field, poll):
            if len(self.sent) <= 2:
                self.assertEqual(self.budgets, [team])
                self.assertEqual([r["ai"] for r in self.get()["messages"][0]["calls"]], team)
                both.wait()

        self.on_ask = together
        m = self.send(team=team)
        self.assertEqual([r["phase"] for r in m["calls"]], ["proposal", "proposal", "criticism", "plan"])
        self.assertTrue(all(r.get("reply") for r in m["calls"]))
        self.assertEqual(len(self.sent[-1][2]["proposals"]), 2)

    def three_running(self):
        entered = threading.Barrier(4, timeout=5)
        cancelled = []

        def hold(ai, field, poll):
            entered.wait()
            end = time.monotonic() + 60
            while time.monotonic() < end:
                if poll(None):
                    cancelled.append(ai)
                    raise InterruptedError
                time.sleep(.01)
            self.fail("Stop did not reach this request")

        self.on_ask = hold
        self.s.do(self.msg)
        entered.wait()
        self.assertEqual(self.budgets, [list(studio.TEAM)])
        self.assertEqual([c["ai"] for c in self.get()["messages"][0]["calls"]], list(studio.TEAM))
        return cancelled

    def test_stop_while_three_run_and_double_send_does_not_repeat(self):
        cancelled = self.three_running()
        self.s.do(self.msg)
        self.s.do(dict(do="project-stop", id=self.pid, message=self.msg["message"]))
        self.s.desk.thread.join(60)
        self.assertCountEqual(cancelled, studio.TEAM)
        self.assertEqual(self.get()["messages"][0]["state"], "stopped")
        self.s = self.service(False)
        self.s.resume()
        self.assertIsNone(self.s.desk.thread)
        self.assertEqual(len(self.sent), 3)

    def test_restart_while_three_run(self):
        cancelled = self.three_running()
        self.s.close()
        self.assertCountEqual(cancelled, studio.TEAM)
        self.assertEqual(self.get()["messages"][0]["state"], "talking")
        self.on_ask = lambda *args: None
        self.s = self.service(False)
        self.s.resume()
        self.s.desk.thread.join(60)
        m, = self.get()["messages"]
        self.assertEqual(m["state"], "stopped")
        self.assertTrue(all("unknown" in c["error"] for c in m["calls"]))
        self.assertCountEqual([a for a, _, _ in self.sent], studio.TEAM)
        self.assertFalse(self.s.kept.exists())

    def test_close_saves_completed_sibling_after_interrupted_proposal(self):
        entered = threading.Barrier(3, timeout=5)
        def interrupt(ai, field, poll):
            entered.wait()
            self.s.closed = True
            if ai != "gpt":
                raise InterruptedError
        self.on_ask = interrupt
        # All three are done when the worker wakes. It sees a cancellation first.
        def cancelled_first(jobs):
            studio_project.cf.wait(jobs)
            return sorted(jobs, key=lambda future: jobs[future] == "gpt")
        with patch.object(studio_project.cf, "as_completed", cancelled_first):
            m = self.send()
        self.assertEqual([c["ai"] for c in m["calls"] if "reply" in c], ["gpt"])
        self.on_ask = lambda *args: None
        self.s = self.service()
        self.s.resume()
        self.s.desk.thread.join(60)
        self.assertEqual(self.get()["messages"][0]["state"], "plan")
        self.assertEqual(len(self.sent), 5)

    def test_missing_answer_and_weekly_estimate(self):
        self.bad.add("claude")
        m = self.send(kind="question")
        self.assertEqual(m["state"], "answered")
        self.assertEqual([a for a, _, _ in self.sent], ["claude", "gpt"])
        self.bad.clear()
        self.on_ask = lambda ai, *_: self.remaining.update({ai: self.remaining[ai] - .25})
        self.send(message="b"*16)
        self.assertEqual(self.get()["estimates"], {"claude": .25, "gemini": .25})

    def test_approval_is_bound_to_prices_plan_and_all_films(self):
        other = self.s.do(dict(do="create", film=test_loop.film(), project=self.pid))["film"]
        self.plan_rows *= 2
        self.plan_rows[1] = dict(number=2, short="More time to read.", change="Slow down")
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
        self.plan_rows.append(dict(number=0, title="Second", seconds=4, short="A shadow appears.", change="Add a shadow"))
        self.s.call = None
        self.held = 0
        self.joins = []
        self.after = self.change = lambda *a: None
        self.enterContext(patch.object(studio.draft, "ffmpeg", lambda *a: test_loop_worker.Films.ff(self, *a)))
        return self.send()

    def wait(self):
        end = time.monotonic() + 60
        while time.monotonic() < end:
            with self.s.guard:  # a film ends and the next one starts under this lock
                thread = self.s.active and self.s.thread
            if not thread:
                break
            thread.join(.1)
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
        first = result["results"][0]
        self.s.do(self.q | dict(do="loop-done", round=first["round"]))
        self.send(kind="question", message="b"*16)
        self.assertCountEqual([f["available"] for f in self.sent[-1][2]["films"]],
                              ["watchable finished film", "watchable draft"])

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

    def pending_film(self):
        m = self.two()
        # Simulate the process disappearing just after writing the restart pointer.
        with patch.object(threading, "Thread") as thread:
            self.start(m)
            thread.call_args.kwargs["args"][0].close()
        self.s.thread = None
        self.s.active = None
        return self.s.desk.history(self.pid)[0]

    def test_restart_with_making_off_releases_plan(self):
        self.pending_film()
        self.s = self.service(False)
        self.s.resume()
        m, = self.get()["messages"]
        self.assertEqual(m["state"], "interrupted")
        self.assertTrue(m["note"])
        self.assertFalse(self.s.kept.exists() or self.calls)
        self.s.do(dict(do="project-away", id=self.pid))

    def test_busy_discussion_does_not_skip_other_messages(self):
        pending = self.pending_film()
        talk = dict(id="b"*16, text="What changed?", state="talking", calls=[dict(ai="gpt")])
        studio.write(self.s.desk.path(self.pid), [talk, pending])
        self.s = self.service(False)
        with trio.workspace_lock(self.s.root / "discussion.lock"):
            self.s.resume()
            with self.assertRaisesRegex(ValueError, "still answering"):
                self.s.do(self.msg | dict(message="c"*16))
        current, plan = self.s.desk.history(self.pid)
        self.assertEqual(current, talk)
        self.assertEqual(plan["state"], "interrupted")
        self.assertFalse(self.s.problem or self.s.desk.thread)

    def test_abandoned_film_pauses_for_manual_resume(self):
        self.pending_film()
        job = studio.read(self.s.kept)
        self.service(False).resume()
        d = self.s.loop.load(self.ident, job["round"])
        self.assertEqual(d["status"], "paused")
        self.assertTrue(d["reason"])
        self.assertFalse(self.s.kept.exists() or self.calls)
        self.s.do(self.q | dict(do="loop-resume", round=job["round"]))
        self.assertEqual(self.wait()["state"], "interrupted")
        self.assertEqual(len(self.joins), 1)

    def test_restart_after_edit_releases_plan(self):
        self.pending_film()
        studio.write(self.s.folder(self.ident) / "film.json", self.p | dict(version=2))
        self.s = self.service()
        self.s.resume()
        self.assertEqual(self.get()["messages"][0]["state"], "interrupted")
        self.assertFalse(self.s.kept.exists() or self.calls)
        self.s.do(dict(do="save", id=self.ident, version=2, film=self.p))

    def test_restart_continues_the_matching_batch(self):
        self.pending_film()
        job = studio.read(self.s.kept)
        self.s = self.service()
        self.s.call = None
        self.s.resume()
        result = self.wait()
        self.assertEqual(result["state"], "finished")
        self.assertEqual(result["results"][0]["round"], job["round"])
        self.assertEqual(len(result["results"]), 2)

    def test_restart_leaves_another_batch_alone(self):
        self.pending_film()
        other = studio.read(self.s.kept)
        other["batch"]["message"] = "e"*16
        studio.write(self.s.kept, other)
        self.s = self.service(False)
        self.s.resume()
        self.assertEqual(self.get()["messages"][0]["state"], "interrupted")
        self.assertEqual(studio.read(self.s.kept), other)
        self.assertFalse(self.calls)

    def test_restart_leaves_owned_film_with_other_window(self):
        m, release = self.blocked_start()
        job = studio.read(self.s.kept)
        for enabled in (False, True):
            other = self.service(enabled)
            other.resume()
            self.assertFalse(other.active)
            self.assertEqual(studio.read(self.s.kept), job)
            self.assertEqual(self.get()["messages"][0]["state"], "running")
        self.s.do(dict(do="project-stop", id=self.pid, message=m["id"]))
        release.set()
        self.assertEqual(self.wait()["state"], "stopped")

    def test_restart_exception_clears_loop_data(self):
        self.pending_film()
        job = studio.read(self.s.kept)
        self.s = self.service()
        with patch.object(self.s.desk, "restarting", side_effect=ValueError("broken")):
            self.s.resume()
        self.assertIsNone(self.s.loop.data)
        self.assertIsNone(self.s.active)
        self.assertEqual(self.s.loop.load(self.ident, job["round"])["status"], "paused")

    def test_stop_during_restart_and_no_guess_between_films(self):
        pending = self.pending_film()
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
        self.assertTrue(waiting.wait(60))
        end = time.monotonic() + 60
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
                release.wait(60)
        self.after = pause
        self.start(m)
        self.assertTrue(entered.wait(60))
        with self.assertRaises(ValueError):
            self.start(m)
        return m, release

    def test_stop_one_film_continues(self):
        m, release = self.blocked_start()
        self.s.do(dict(do="stop", id=self.ident, round=self.s.active["round"]))
        release.set()
        result = self.wait()
        self.assertEqual([r["status"] for r in result["results"]], ["stopped", "your turn"])

    def test_stop_whole_plan_while_film_stops(self):
        m, release = self.blocked_start()
        self.s.do(dict(do="stop", id=self.ident, round=self.s.active["round"]))
        self.s.do(dict(do="project-stop", id=self.pid, message=m["id"]))
        release.set()
        result = self.wait()
        self.assertEqual(result["state"], "stopped")
        self.assertEqual(len(result["results"]), 1)

    def stop_as_film_ends(self, status):
        m, release = self.blocked_start()
        self.s.loop.data["status"] = status
        self.s.do(dict(do="project-stop", id=self.pid, message=m["id"]))
        release.set()
        result = self.wait()
        self.assertEqual(result["state"], "stopped")
        self.assertEqual([r["status"] for r in result["results"]], [status])
        self.assertEqual(len(self.s.get({})["films"]), 1)

    def test_stop_as_film_reaches_your_turn(self):
        self.stop_as_film_ends("your turn")

    def test_stop_as_film_reaches_limit(self):
        self.stop_as_film_ends("limit")
        self.assertTrue(self.s.cancel.is_set())

    def test_stop_during_team_check_keeps_film_stopped(self):
        m, release = self.blocked_start()
        def switch():
            self.s.desk.switched = None
            self.s.do(dict(do="stop", id=self.ident, round=self.s.active["round"]))
            return []
        self.s.desk.switched = switch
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
        self.s.desk.thread.join(60)
        self.assertEqual(self.get()["messages"][-1]["state"], "answered")
        self.assertEqual(result["state"], "stopped")
        self.assertEqual(len(self.s.get({})["films"]), 1)
        self.assertFalse(self.s.kept.exists())


class Page(unittest.TestCase):
    def run_page(self, checks):
        if not shutil.which("node"):
            self.skipTest("Page checks need Node")
        switch = (test_loop.ROOT / "switcher.html").read_text()
        script = switch[switch.index("function trioPoll("):switch.index("const trioView")] + (test_loop.ROOT / "studio_project.js").read_text()
        setup = """
const assert=require("node:assert/strict"), document={activeElement:null}, elements={};
const make=(tag,textContent="",className="")=>({
  tag,textContent,className,children:[],value:"",offsetTop:435,scrollTop:0,scrollHeight:900,clientHeight:300,
  addEventListener(){},setAttribute(k,v){this[k]=String(v);},classList:{toggle(){}},checkValidity:()=>true,
  focus(){},scrollIntoView(){this.scrolled=true;},
  append(...kids){this.children.push(...kids);},replaceChildren(...kids){this.children=kids;},
  get firstElementChild(){return this.children[0];},get lastElementChild(){return this.children.at(-1);},
  all(){return [this,...this.children.flatMap(x=>x.all())];},contains(x){return this.all().includes(x);},
  querySelectorAll(s){return this.all().filter(x=>s==="details[open]"?x.tag==="details" && x.open:
    s.split(",").some(k=>k===x.tag || x.className.split(" ").some(c=>"."+c===k)));},
  querySelector(s){return this.querySelectorAll(s)[0];}
});
const $=id=>elements[id]??=make(id), button=(label,onclick,cls="mini")=>Object.assign(make("button",label,cls),{onclick});
let here="one";
const view="project", state={}, names={claude:"Claude",gpt:"GPT"}, listed=xs=>xs.join(" and ");
const store=new Map(),sessionStorage={getItem:k=>store.get(k)??null,setItem:(k,v)=>store.set(k,String(v)),removeItem:k=>store.delete(k)};
let serial=0;
const day=()=>"",ident=()=>String(++serial),inProject=()=>[],sent=[],dialogs=[];
const many=(n,w)=>n+" "+w+(n===1?"":"s");
const result={team:["claude","gpt"],estimates:{},ready:[],messages:[],off:"Making films is off."};
let request=async q=>q?sent.push(q):result;
const confirmAction=async(...args)=>dialogs.push(args),refresh=async()=>load();
const log=$("projectHistory"),words=$("projectWords");
$("changing").append(make("strong"));
const film={title:"First",seconds:42,short:"The sky is brighter.",change:"<b>Hold the shot</b>"};
const plan={headline:"More light",why:"Easier to see.",jobs:{claude:"Light",gpt:"Timing"},
  limits:{minutes:30,week:3},films:[film,{...film,title:"Second"}]};
const msg={id:"one",text:"More light",state:"plan",kind:"work",plan,calls:[]};
const load=async()=>{await projectPage.load();assert.ok(!$("projectNotice").textContent,$("projectNotice").textContent);};
const find=text=>log.all().find(x=>x.textContent===text);
"""
        subprocess.run(["node"], input="(async()=>{\n" + setup + script + checks + "\n})()", text=True,
                       check=True, timeout=15)

    def test_project_banner_stays_hidden_during_refresh(self):
        page = (test_loop.ROOT / "studio.html").read_text()
        self.run_page("""
const banner=$("active"), changes=[];
Object.defineProperty(banner,"hidden",{set:value=>changes.push(value)});
const active={id:"film",title:"First",round:"run",step:"Starting",batch:{project:here}};
const d={active,google:{},models:{}};
{
  const request=async()=>d, shelf=()=>{}, list=()=>{}, controls=()=>{};
  let state={}, requestNo=0, saved=null, lastDoing="", lastActive="", lastMake=null, lastDraft="", planner=null;
""" + page[page.index("function place("):page.index("function doingNow(")] +
            page[page.index("async function refresh("):page.index("function canLeave(")] + """
  async function checkBanner(){
    changes.length=0;active.batch.project=here;
    await refresh();
    assert.ok(changes.length && changes.every(Boolean),JSON.stringify(changes));
    active.batch.project="other";
    await refresh();
    assert.equal(changes.at(-1),false);
  }
  await checkBanner();
  const steps=[{},{}],current="brief",busy=false;
  document.querySelector=()=>null;$("pitch").closest=()=>({});$("brief").after=()=>{};
  active.loop=true;
""" + (test_loop.ROOT / "studio_loop.js").read_text() + """
  await checkBanner();
}
""")

    def test_summary_exact_directions_and_film_and_working_time(self):
        self.run_page("""
result.messages=[msg];await load();
const box=log.querySelector("details");
assert.equal(box.firstElementChild.textContent,"Exact directions");
assert.equal(box.open,false);assert.equal(box.querySelectorAll("li").length,2);
assert.ok(find(film.short));assert.ok(!box.contains(find(film.short)));
assert.ok(box.contains(find(film.change)));
assert.equal(log.all().filter(x=>x.textContent.includes("Film: 42 s · Up to 30 min of work")).length,2);
assert.ok(log.all().some(x=>x.textContent.includes("up to 60 min") && x.textContent.includes("may go slightly over")));
assert.ok(find("Start").disabled);
delete film.short;await load();
assert.ok(log.querySelector("details").contains(find(film.change)));
assert.ok(find("Start"));
""")

    def test_waiting_headlines_link_to_plans_and_refresh(self):
        self.run_page("""
const now=$("projectNow");
result.messages=[msg];await load();
assert.equal(now.firstElementChild.textContent,"1 plan waiting for you");
result.messages.push({...msg,id:"two",plan:{...plan,headline:"<b>Next</b>"}});await load();
assert.equal(now.firstElementChild.textContent,"2 plans waiting for you");
const links=now.querySelectorAll("a"), cards=log.querySelectorAll(".offer");
assert.deepEqual(links.map(a=>a.textContent),[plan.headline,"<b>Next</b>"]);
for(const [i,link] of links.entries()){
  assert.equal(link.href,"#"+cards[i].id);elements[cards[i].id]=cards[i];
  link.onclick({preventDefault(){}});assert.ok(cards[i].scrolled);
}
msg.state="later";await load();
assert.equal(now.querySelectorAll("a").length,1);assert.ok(find("Bring back"));
assert.equal(log.querySelector(".offer").querySelectorAll("button").length,1);
await find("Bring back").onclick();assert.equal(sent[0].do,"project-restore");
assert.ok(find("Ask for changes"));assert.ok(find("Set aside"));
""")

    def test_plan_discussion_directions_limits_and_first_film(self):
        self.run_page(r"""
film.change="0–4s A pause. Keep still. 4-6s The title. 6–10s Fade.";
film.first=true;film.id="a";
msg.calls=[{phase:"proposal",ai:"gpt",reply:{...plan,headline:"Earlier"}},
  {phase:"criticism",ai:"claude",reply:"Too long."},{phase:"plan",ai:"gpt",reply:plan}];
result.messages=[msg];await load();
const card=log.querySelector(".offer"), debate=card.querySelectorAll("details")[1];
assert.ok(debate.contains(find("How they decided")));assert.ok(debate.contains(find("Too long.")));
assert.ok(!debate.all().some(x=>x.textContent.includes(plan.headline)));
assert.ok(find("0–4s A pause. Keep still.\n4-6s The title.\n6–10s Fade."));
const text=card.all().map(x=>x.textContent).join(" ");
assert.match(text,/for the first time from its shot list/);
assert.match(text,/Waiting counts\. A step in progress may go slightly over/);assert.match(text,/Waits while Research works/);
assert.doesNotMatch(text,/Old versions stay/);
assert.ok($("sendCost").textContent.includes("Stops at the share you keep"));
""")

    def test_use_for_all_films_only_copies_wishes(self):
        self.run_page("""
result.messages=[{...msg,state:"answered",kind:"question",plan:null}];await load();
assert.ok(!find("Use for all films"));
result.messages=[msg];await load();
const field=$("same-about"),rule=find("Use for all films");
assert.ok(!rule.className.includes("quiet"));
field.oninput=()=>{field.dirty=true;};rule.onclick();
assert.ok(field.dirty);assert.equal(field.value,msg.text);assert.equal(sent.length,0);
""")

    def test_written_status_only_on_project_page(self):
        page = (test_loop.ROOT / "studio.html").read_text()
        self.run_page("""
await load();assert.equal($("watchList").firstElementChild.textContent,"Finished films appear here.");
{
  const f={id:"a",title:"A",format:"9:16",seconds:4,written:true,planning:"New plans",state:"0 of 1 picture"};
  const project=()=>({same:{}}),sameOf=here,sameDirty=()=>true,inProject=()=>[f], state={films:[f]};
  let lastShelf="";
""" + page[page.index("function doingNow("):page.index("const SAMES=")] + """
  shelf();
  const cards=$("pfilms"), label=cards.all().find(x=>x.textContent==="Written, not made yet");
  assert.equal($("sameshort").textContent,"None yet");
  assert.ok(label && !label.className.includes("on"));assert.ok(cards.all().some(x=>x.textContent==="New plans"));
  assert.ok(!cards.all().some(x=>x.textContent.includes("0 of")));
  f.written=false;f.state="1 of 1 picture";shelf();
  assert.ok(cards.all().some(x=>x.textContent===f.state));
}
""")

    def test_unsent_project_message_survives_navigation(self):
        self.run_page("""
result.confirmed=true;projectPage.open();await load();
words.value="Why?";words.oninput();
assert.equal(store.size,1);
here="two";projectPage.open();await load();assert.equal(words.value,"");
here="one";projectPage.open();await load();assert.equal(words.value,"Why?");
await $("projectSend").onclick();assert.equal(sent[0].kind,"question");assert.equal(store.size,0);
words.value="Keep";words.oninput();words.value="";words.oninput();assert.equal(store.size,0);
""")

    def test_auto_choice_manual_override_and_one_ai(self):
        self.run_page("""
projectPage.open();await load();
const ask=$("askQuestion"),planButton=$("suggestPlan");
assert.equal(planButton["aria-pressed"],"true");
words.value="Why?";words.oninput();assert.equal(ask["aria-pressed"],"true");
words.value="Make a film";words.oninput();assert.equal(planButton["aria-pressed"],"true");
result.team=["gpt"];await load();
assert.ok($("projectSend").disabled);assert.match($("sendCost").textContent,/two AIs/);
ask.onclick();words.value="";words.oninput();words.value="Explain the plan";words.oninput();
assert.equal(ask["aria-pressed"],"true");assert.ok(!$("projectSend").disabled);
await $("projectSend").onclick();assert.equal(sent[0].kind,"question");
""")

    def test_changed_limits_get_fresh_message_numbers(self):
        self.run_page("""
result.confirmed=true;await load();words.value="Make a film";words.oninput();
request=async q=>{if(!q)return result;sent.push(q);throw Error("Lost reply");};
const send=$("projectSend");
await send.onclick();await send.onclick();assert.equal(sent[0].message,sent[1].message);
for(const id of ["planWeek","planMinutes"]){
  $(id).value=7;$(id).oninput();await send.onclick();
  assert.notEqual(sent.at(-1).message,sent.at(-2).message);
}
""")

    def test_scroll_to_new_reply_unless_reading_or_typing(self):
        self.run_page("""
const waiting={id:"one",text:"Light",kind:"work",state:"talking",calls:[]};
let top=0;
Object.defineProperty(log,"scrollTop",{get:()=>top,set:x=>{top=Math.min(x,log.scrollHeight-log.clientHeight);}});
Object.defineProperty(log,"scrollHeight",{get:()=>log.querySelector("details")?930:900});
result.messages=[waiting];await load();
assert.equal(log.scrollTop,600);
waiting.calls.push({ai:"gpt",phase:"proposal"});await load();
assert.equal(log.scrollTop,630);
result.messages=[msg];await load();
assert.ok(log.scrollTop>400 && log.scrollTop<=435);
log.scrollTop=80;result.messages.push({...waiting,id:"two"});await load();
assert.equal(log.scrollTop,80);
const answer={...waiting,id:"two",state:"answered",answer:"Light",kind:"question"};
log.scrollTop=630;words.value="Next";result.messages[1]=answer;await load();
assert.equal(log.scrollTop,630);
words.value="";result.messages.push({...answer,id:"three"});await load();
assert.ok(log.scrollTop>400 && log.scrollTop<=435);
log.scrollTop=630;result.team=["gpt"];await load();assert.equal(log.scrollTop,630);
""")

    def test_disabled_start_and_separate_tick(self):
        self.run_page("""
result.messages=[msg];result.confirmed=true;await load();
assert.equal(find("Start").disabled,true);assert.ok(find(result.off));
await find("Start").onclick();assert.equal(sent.length,0);
result.off="";await load();
assert.equal(find("Start").disabled,true);
const check=log.querySelector("input");check.checked=true;check.onchange();
assert.equal(find("Start").disabled,false);
""")

    def test_cost_line_and_one_press_after_confirmation(self):
        self.run_page("""
words.value="Why?";words.oninput();await load();
const cost=$("sendCost");
assert.match(cost.textContent,/One request to one AI/);
assert.doesNotMatch(cost.textContent,/unknown|week/i);
await $("projectSend").onclick();
assert.equal(dialogs.length,1);assert.equal(dialogs[0][3],true);assert.equal(sent[0].included_only,true);
result.confirmed=true;result.estimates={gpt:0.25,claude:1.32};words.value="What?";words.oninput();await load();
assert.match(cost.textContent,/GPT under half a percent/);assert.match(cost.textContent,/Claude about 1.5%/);
await $("projectSend").onclick();
assert.equal(dialogs.length,1);assert.equal(sent.length,2);assert.ok(!sent[1].included_only);
result.confirmed=false;result.team=["gpt"];result.estimates.gpt=1.89;words.value="How?";words.oninput();await load();
assert.match(cost.textContent,/GPT about 2%/);
assert.match(cost.textContent,/One request to GPT/);
await $("projectSend").onclick();assert.equal(dialogs.length,2);
""")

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
            self.assertIn("Rules for all films", page)
            self.assertIn("None yet", page)
            self.assertLess(page.index('id="projectKind"'), page.index('id="projectWords"'))
            self.assertIn("#projectHistory .primary:disabled", page)
            self.assertIn("@media(max-width:850px){.projectGrid{grid-template-columns:minmax(0,1fr)", page)
            self.assertIn("digest:m.digest", page)
            self.assertIn('if(button.disabled || check && !check.checked)return', page)


if __name__ == "__main__":
    unittest.main()
