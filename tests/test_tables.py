"""A read-only home page, on invented studies. No AI programs or experiment scripts."""
import concurrent.futures
import contextlib
from email.message import Message
import fcntl
import io
import itertools
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import lineup, sidework, trio, upnext


class Tables(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(mock.patch.dict(os.environ, TRIO_HOME=str(self.root / "home")))
        self.enterContext(mock.patch.object(sidework, "unknown", return_value=[]))
        self.enterContext(mock.patch.object(trio.Limits, "refresh", side_effect=AssertionError))
        self.home = trio.home()
        self.s = self.make("Seeds")
        self.house = trio.Home(None)

    def make(self, name):
        d = self.root / name
        meta = d / ".trio"
        (meta / "rounds").mkdir(parents=True)
        (meta / "jobs").mkdir()
        (meta / "config.toml").write_text(trio.CONFIG)
        (d / "BRIEF.md").write_text("## Question\nDo seeds germinate sooner?\n## In plain words\nDo seeds sprout sooner?")
        trio.write_json(meta / "state.json", trio.INITIAL)
        trio.write_json(self.home / "studies.json", [*trio.studies(), {"name": name, "path": str(d)}])
        return trio.Study(d)

    def record(self, s, n, tests=(), passed=True, rules=2, **said):
        rec = {"round": n, "rules": rules, "passed": passed, "lead": "gpt", "began": n * 100,
               "audits": [{"gemini": {"verdict": "pass" if passed else "block"}}],
               "proposals": [{"proposal": {"title": "Stale idea", "plan": "Stale plan"}}],
               "summary": {"missing": "Stale next step.", "experiments": list(tests), **said}}
        trio.write_json(s.meta / "rounds" / f"{n:03}.json", rec)
        s.state["round"] = n
        s.save()

    def job(self, s, name="water", role="main"):
        j = {"id": "r1-" + name, "script": f"jobs/{name}.sh", "commit": "abc", "status": "waiting"}
        s.state["jobs"].append(j)
        self.record(s, 1, [{"script": j["script"], "asks": f"Does {name} help?", "time": "10 minutes", "role": role}])
        return j

    def finish(self, s, j, status="finished"):
        j.update(status=status, ended=150, files={})
        for name, data in [("run.json", {"exit": 0}), ("answer.json", {"answer": "The seeds grew faster."})]:
            rel = f"results/{j['id']}/{name}"
            f = s.dir / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            trio.write_json(f, data)
            j["files"][rel] = self.house.for_path(str(s.dir)).digest(f)
        s.save()

    @contextlib.contextmanager
    def hold(self, file, text=""):
        file.parent.mkdir(exist_ok=True, parents=True)
        with file.open("w") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.write(text)
            f.flush()
            yield

    def cli(self, *args):
        return self.command("queue", *args)

    def command(self, *args):
        with mock.patch.object(sys, "argv", ["trio.py", *args]), contextlib.redirect_stdout(io.StringIO()) as out:
            trio.main()
        return out.getvalue().strip()

    def read(self):
        got = self.house.tables()
        self.assertEqual(got["warnings"], [])
        self.assertNotIn(str(self.root), json.dumps(got, allow_nan=False))
        self.assertNotIn("Stale", json.dumps(got))
        return got

    def worker(self, who="card"):
        return next(x for x in self.read()["queue"] if x["who"] == who)

    def row(self):
        return self.read()["studies"][0]

    def test_pause_reason_on_both_lists_and_study(self):
        s = self.s
        page = self.house.for_path(str(s.dir))
        page.limits.refresh = lambda *a: None
        s.pause()
        for record, label in [(None, "Paused"), ({"t": 1}, "Paused"), ({"reason": "fault"}, "Paused · A fault stopped the work"),
                              ({"reason": "limit"}, "Paused · A limit was reached"), ({"reopened": True}, "Paused after reopening")]:
            if record:
                trio.write_json(s.meta / "paused.json", record)
            self.assertEqual(self.row()["pause_label"], label)
            self.assertEqual(page.look(-1)["pause_label"], label)
        s.pause(False)
        self.assertFalse(self.row().get("pause_label"))
        self.assertFalse(page.look(-1)["pause_label"])

    def test_only_explicit_personal_pause_says_by_you(self):
        self.enterContext(mock.patch.object(trio, "readings", return_value={}))
        s = self.s
        page = self.house.for_path(str(s.dir))
        page.do({"do": "pause", "on": True})
        self.assertEqual(self.row()["pause_label"], "Paused by you")
        s.pause(False)
        self.command("pause", str(s.dir))
        self.assertEqual(self.row()["pause_label"], "Paused by you")
        s.pause(False)
        self.record(s, 1, passed=False)
        page.do({"do": "go-on", "round": 1, "how": "pause"})
        self.assertEqual(self.row()["pause_label"], "Paused by you")
        s.pause()
        self.assertEqual(self.row()["pause_label"], "Paused")

    def test_saved_fix_is_not_a_pause_on_either_page(self):
        s = self.s
        self.record(s, 1, passed=False)
        s.go_on("fix")
        page = self.house.for_path(str(s.dir))
        page.limits.refresh = lambda *a: None
        with mock.patch.object(trio, "readings", return_value={}):
            for data in (self.row(), page.look(-1)):
                self.assertFalse(data["paused"])
                self.assertFalse(data.get("pause_label"))

    def test_only_open_decisions_wait_for_you(self):
        self.s.pause()
        upnext.step(trio, self.s, "Read the notes.")
        self.assertNotEqual(self.row()["next"], "waits for the person")
        self.command("planned", "add", "--who", "gpt", "--where", self.s.name, "Read later", "--needs-yes")
        self.assertNotEqual(self.row()["next"], "waits for the person")
        job = self.job(self.s)
        self.assertEqual(self.row()["next"], "waits for the person")
        upnext.add(trio, self.s, job["id"], self.s.approval(job)["request"])
        self.assertEqual(self.row()["next"], "approved")
        self.assertEqual(self.row()["start"]["id"], job["id"])

    def test_watcher_and_manual_start_before_recount(self):
        s = self.s
        job = self.job(s)
        request = s.approval(job)["request"]
        row = ("row", str(s.dir), job["id"], "--request", request)
        page = self.house.for_path(str(s.dir))
        with mock.patch.object(subprocess, "Popen") as run:
            self.command("planned", "add", "--who", "gpt", "--where", s.name, "Count again", "--after", "the test")
            self.command(*row)
            manual = self.row()
            self.assertEqual(manual["next"], "approved")
            self.assertIn("Approved for the graphics card", self.command("jobs", str(s.dir)))
            start = dict(do="approve", saved=True, **manual["start"])
            self.command(*row, "--starts", "once the card is quiet")
            auto = self.row()
            self.assertEqual((auto["next"], auto["detail"]), ("starts by itself", "The approved test starts once the card is quiet."))
            self.assertIn("starts once the card is quiet", self.command("jobs", str(s.dir)))
            self.assertFalse(auto.get("tests") or auto.get("start"))
            self.assertEqual(trio.tables.home(trio, self.house)["studies"][0]["detail"], auto["detail"])
            self.assertNotEqual(auto["how_far"]["steps"][2]["state"], "ready")
            self.assertEqual(self.worker()["then"][0]["state"], "automatic")
            self.assertNotIn("Start in Experiments", page.row(s, [job])[job["id"]])
            self.assertEqual(s.waiting_for(job), "starts once the card is quiet")
            with self.hold(s.meta / "jobs/r1-water.lock"):
                trio.write_json(s.meta / "jobs/r1-water.json", dict(status="running", at=time.time()))
                self.assertEqual((self.row()["next"], self.row()["detail"]), ("test running", "Does water help?"))
            self.assertRaises(ValueError, page.do, start)
            self.command(*row)
            self.assertRaises(ValueError, page.do, start | {"request": "changed"})
            upnext.drop(trio, s, job["id"])
            self.assertRaises(ValueError, page.do, start)
            self.command(*row)
            run.assert_not_called()
            page.do(start)
            self.assertEqual(run.call_args.args[0][-3:], [job["id"], "--request", request])

    def test_resting_and_minor_questions_keep_their_answer_fields(self):
        s = self.s
        self.record(s, 1)
        file = s.meta / "rounds/001.json"
        r = trio.read_json(file)
        r["audits"][0]["gemini"]["minor"] = ["A spelling mistake."]
        trio.write_json(file, r)
        ids = ["c1-K1", "c1-K2", "r1-S1"]
        faults = [dict(id=k, by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1}) for k in ids[:2]]
        trio.write_json(s.meta / "clean.json", {"new": faults, "sorted": {ids[1]: {"weight": "detail"}},
                        "person": {k: {"ask": "Which tray " + k + "?", "t": 1} for k in ids}})
        page = self.house.for_path(str(s.dir))
        page.limits.refresh = lambda *a: None
        self.assertEqual([x["fault"] for x in self.house.look()["needs"]], ids[:1])
        self.assertEqual({q["fault"] for q in page.look(-1)["local_questions"]}, set(ids[1:]))
        upnext.step(trio, s, "Take a break.", rests=True)
        self.assertFalse(self.house.look()["needs"])
        self.assertNotEqual(self.row()["next"], "waits for the person")
        local = page.look(-1)["local_questions"]
        self.assertEqual({q["fault"] for q in local}, set(ids))
        self.assertEqual(self.row()["local_questions"], local)
        self.assertEqual(self.house.look()["tables"]["studies"][0]["local_questions"], local)
        page.do({"do": "answer-fault", "fault": local[0]["fault"], "seen": local[0]["seen"], "text": "Both."})
        self.assertEqual(self.row()["questions"], 2)
        self.assertEqual(self.row()["local_questions"], local[1:])
        self.assertNotEqual(self.row()["next"], "waits for the person")
        s.end("Finished.")
        self.assertEqual(self.read()["faults"]["person"], 0)

    def test_small_remarks_ready_for_repair(self):
        s = self.s
        self.record(s, 1)
        file = s.meta / "rounds/001.json"
        r = trio.read_json(file)
        r["audits"][0]["gemini"]["minor"] = ["One.", "Two.", "Three."]
        trio.write_json(file, r)
        trio.write_json(s.meta / "clean.json", {"pending": {"r1-S1": {}}, "sorted": {"r1-S2": {"weight": "detail"}}})
        page = self.house.for_path(str(s.dir))
        with mock.patch.object(trio.clean, "locked", return_value=True):
            cl = page.cleaning(s)
            self.assertEqual(cl["cost_small"]["n"] - cl["cost"]["n"], 1)
        self.assertEqual(page.cleaning(s)["cost_small"]["n"], 2)

    def test_repair_wait_names_ai_and_minimum(self):
        s = self.s
        s.pause()
        s.set_option("alone", True)
        fault = dict(id="c1-K1", by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1})
        trio.write_json(s.meta / "clean.json", {"new": [fault]})
        trio.save_limits({a: dict(tried=time.time(), failed=False, rows=[dict(name="Week", left=20, resets=None)])
                          for a in trio.AIS})
        with mock.patch.object(trio, "readings", return_value=trio.Limits().rows()):
            wait = trio.idle.next_(trio, [str(s.dir)], None, {}, only=True)
        self.assertIsNone(wait["path"])
        self.assertIn("GPT has 20% of its week left and needs at least 30%", wait["why"])
        self.assertIn("Gemini has 20% of its week left", trio.idle.repair_wait(trio, s, True))

    def test_automatic_retry_waits_for_gpt(self):
        s = self.s
        s.pause()
        path = str(s.dir)
        fault = dict(id="c1-K1", by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1})
        trio.write_json(self.home / "plan.json", {"work": {"on": True, "tidy": True, "order": [path]}})
        for retry, left, ready in [(True, 5, False), (False, 5, True), (True, 80, True)]:
            with self.subTest(retry=retry, left=left):
                pending = {fault["id"]: {"retry": {}} if retry else {}}
                trio.write_json(s.meta / "clean.json", {"new": [fault], "pending": pending})
                trio.save_limits({a: dict(tried=time.time(), failed=False, rows=[
                    dict(name="Week", left=left if a == "gpt" else 80, resets=None)]) for a in trio.AIS})
                with mock.patch.object(trio, "readings", return_value=self.house.limits.rows()):
                    preview = trio.idle.preview(trio, s, self.house.limits, self.house.for_path(path).digest)
                    self.assertEqual(bool(preview.get("ready")), ready)
                    self.assertEqual(trio.idle.next_(trio, [path], None, {})["path"], path if ready else None)

    def test_round_shows_action_finished_steps_and_measured_end(self):
        s, now = self.s, time.time()
        took = {k: [60, 120] for k in ("work", "audit", "fix")}
        with self.hold(s.meta / "lock"), self.hold(self.home / "turn/lock", s.name), \
                mock.patch.object(self.house, "times", return_value=(took, {})):
            def say(text, **extra):
                trio.append(s.meta / "feed.jsonl", {"who": "trio", "t": now, "text": text, **extra})
            say("round 1: proposing")
            say("", part="Round 1", step="critique")
            say("", part="Round 1", step="reply")
            say("gemini: working")
            reply, = self.worker("gemini")["now"]
            self.assertEqual(reply["what"], "Gemini answers the critics · step\u00a03\u00a0of\u00a07")
            self.assertEqual(reply["progress"], dict(done=2, total=7, unit="steps"))
            say("gemini: done")
            title = "Count the sprouts, " * 8 + "then compare the trays"
            say(f'round 1: gpt leads "{title}"')
            self.assertNotIn("sprouts", self.row()["detail"])  # between calls
            say("gpt: working")
            run, = self.worker("gpt")["now"]
            self.assertEqual(run["what"], "GPT builds the next step · step\u00a04\u00a0of\u00a07")
            self.assertEqual(self.row()["detail"], run["what"])
            self.assertEqual(run["from"], now)
            self.assertGreater(run["until"], now)
            self.assertGreater(run["round_end"]["slow"], run["until"])
            self.house.limits.refresh = lambda *a: None
            home = self.house.look()
            self.assertEqual(home["studies"][0]["story"]["ends"], run["round_end"])
            self.assertEqual(run["progress"], dict(done=3, total=7, unit="steps"))
            took.clear()
            took.update(work=[75], audit=[15])
            self.assertAlmostEqual(self.worker("gpt")["now"][0]["until"], now + 90, delta=1)
            say("gpt: done")
            say("", part="Round 1", step="audit")
            say("gemini: working")
            self.assertEqual(self.row()["detail"], "Gemini checks the work · step\u00a05\u00a0of\u00a07")
            page = self.house.for_path(str(s.dir))
            card = page.card(self.house.listed()[0])
            self.assertEqual(card["story"]["ais"]["gemini"]["does"], "checks the work")
            self.assertEqual(page.current(s, page.story, [])["title"], title)

    def test_verdict_starts_a_sentence(self):
        for start in ("Yes", "No", "Can't tell"):
            self.assertEqual(trio.tables.view.plain_answer(start + ". some are dry. others grew."), start + ". Some are dry. Others grew.")
        j = self.job(self.s)
        self.finish(self.s, j)
        trio.write_json(self.s.meta / "clean.json", {"runs": [{"ended": 600, "passes": [{"recounts": [
            {"changes": True, "plain": "the count changed."}]}]}]})
        self.assertEqual(self.row()["sentence"], "The count changed.")

    def test_short_question_and_whole_first_sentence(self):
        text = "Will " + "more " * 36 + "light help?"
        (self.s.dir / "BRIEF.md").write_text("## Question\n" + text + " Why?")
        self.assertEqual(self.row()["question"], text)
        self.command("ask", self.s.name, "Does shade matter?")
        self.assertEqual(self.row()["question"], "Does shade matter?")
        self.assertEqual(self.house.listed()[0]["ask"], self.row()["question"])

    def far_job(self, role, status="finished", answer="No. Both trays grew.", **purpose):
        s = self.s
        n = s.state["round"] + 1
        j = dict(id=f"r{n}-sprouts", script=f"jobs/sprouts{n}.sh", commit="abc", status=status)
        s.state["jobs"].append(j)
        self.record(s, n, [dict(script=j["script"], role=role, **purpose)])
        if status != "waiting":
            self.finish(s, j, status)
            j["ended"] = n * 100 + 50
            self.result_file(j, "answer.json", dict(answer=answer))
        return j

    def far(self):
        return self.row()["how_far"]

    def test_how_far_fresh_manual_and_auto(self):
        s = self.s
        (s.dir / "BRIEF.md").write_text(trio.BRIEF)
        self.assertEqual(self.far()["done"], 0)
        (s.dir / "BRIEF.md").write_text("## Question\nDo seeds grow?\n## Order of work\n1. Write")
        trio.write_json(s.dir / "stages.json", [dict(step=1, name="Write", status="done", evidence="A note")])
        trio.write_json(s.dir / "PAPER.json", {"claims": [{"state": "shown"}]})
        self.record(s, 1, answer="Yes. First look, final test, two models and paper done.")
        before = s.state_file.read_bytes()
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError):
            self.assertEqual(self.far()["done"], 1)
            show = self.command("how-far", s.name)
            self.assertEqual(len(show.splitlines()), 7)
            self.assertIn("The brief", show)
            for i, state in enumerate(("now", "done", "again", "ready", "later"), 2):
                self.command("how-far", s.name, str(i), state, "<b>One tray</b>", "--by", "Helper")
            far = self.far()
            self.assertEqual([x["state"] for x in far["steps"]], ["done", "now", "done", "again", "ready", "later"])
            self.assertEqual(far["done"], 1)
            self.assertRegex(far["steps"][1]["set"], r"Helper.*\d\d:\d\d.*<b>One tray</b>")
            self.command("how-far", str(s.dir), "2", "done")
            self.assertEqual(self.far()["done"], 3)
            self.command("how-far", s.name, "3", "auto")
            self.assertEqual(self.far()["done"], 2)
            self.assertNotIn("set", self.far()["steps"][2])
        self.assertEqual(s.state_file.read_bytes(), before)
        self.assertFalse(upnext.read(trio))
        f = s.meta / "how-far.json"
        f.write_text("{")
        with self.assertRaises(SystemExit):
            self.command("how-far", s.name, "2", "auto")
        self.assertEqual(f.read_text(), "{")

    def test_how_far_needs_a_yes_for_this_step_only(self):
        s = self.s
        self.far_job("check", "waiting", step=3, asks="Is the main test ready?")
        self.assertNotIn("ready", [x["state"] for x in self.far()["steps"]])
        j = self.far_job("pilot", "waiting", step=5)
        page = self.house.for_path(str(s.dir))
        page.limits.refresh = lambda *a: None
        with mock.patch.object(trio.Study, "git", return_value=""):
            self.assertEqual(page.look(-1)["research"]["how_far"], self.far())
        self.assertEqual(self.far()["steps"][1]["state"], "ready")
        self.assertIn("2 First look · ready", self.command("how-far", s.name))
        upnext.add(trio, s, j["id"], s.approval(j)["request"])
        self.assertNotIn("ready", [x["state"] for x in self.far()["steps"]])
        upnext.drop(trio, s, j["id"])
        (s.meta / "config.toml").write_text(trio.CONFIG.replace('run = "ask"', 'run = "auto"'))
        self.assertNotIn("ready", [x["state"] for x in self.far()["steps"]])
        s.decline(j["id"])
        self.assertNotIn("ready", [x["state"] for x in self.far()["steps"]])

    def test_how_far_first_look_needs_an_answer(self):
        j = self.far_job("pilot")
        for answer, state in [("No. Neither tray sprouted.", "again"), ("Nothing to compare.", "again"),
                              ("Can't tell. Too few seeds.", "again"), ("They said yes or no.", "now"),
                              (None, "now"), ("Yes. One tray sprouted sooner.", "done")]:
            with self.subTest(answer=answer):
                self.result_file(j, "answer.json", dict(answer=answer))
                far = self.far()
                look = far["steps"][1]
                self.assertEqual(look["state"], state)
                self.assertEqual(far["done"], 2 if state == "done" else 1)
                if state == "now":
                    self.assertEqual(look["label"], "Finished, no answer recorded")
                if state == "again":
                    self.assertTrue(look["why"])
        del j["files"][f"results/{j['id']}/answer.json"]
        self.s.save()
        self.assertEqual(self.far()["steps"][1]["state"], "now")

    def test_how_far_main_result_can_settle_the_first_look(self):
        def pin(source, look):
            with self.subTest(source=source):
                self.command("main-result", self.s.name, "Yes", "One tray grew.", "--from", source, "--checked", "Ada")
                self.assertEqual([x["state"] for x in self.far()["steps"][1:3]], [look, "later"])
        pin("BRIEF.md", "later")
        failed = self.far_job("pilot", "failed")
        pin(f"results/{failed['id']}/answer.json", "again")
        pin(self.far_job("pilot", answer="No.")["id"], "again")
        (self.s.meta / "main-result.json").unlink()
        self.far_job("main", answer="No.")
        self.assertEqual(self.far()["done"], 3)

    def test_how_far_earlier_yes_survives_an_unclear_look(self):
        first = self.far_job("check", answer="Yes.")
        f = self.s.meta / "rounds/001.json"
        trio.write_json(f, trio.read_json(f) | dict(rule="first"))
        self.far_job("pilot", "unclear")
        self.assertEqual(self.far()["done"], 2)
        self.far_job("pilot", answer="Can't tell.")
        self.assertEqual(self.far()["done"], 2)
        count = dict(experiment=first["id"], changes=True)
        clean = self.s.meta / "clean.json"
        trio.write_json(clean, {"runs": [{"ended": 900, "passes": [{"recounts": [count]}]}]})
        self.assertEqual(self.far()["done"], 1)
        clean.unlink()
        first["status"] = "declined"
        self.s.save()
        self.assertEqual(self.far()["done"], 1)

    def test_how_far_manual_look_only_reopens_for_new_evidence(self):
        self.far_job("pilot", "unclear")
        self.command("how-far", self.s.name, "2", "done")
        self.assertEqual(self.far()["done"], 2)
        self.far_job("pilot", "waiting")
        self.far_job("pilot", "failed")
        self.far_job("check", "unclear")
        self.assertEqual(self.far()["done"], 2)
        self.far_job("pilot", answer="Yes.")
        self.assertEqual(self.far()["done"], 2)
        no = self.far_job("pilot", answer="No.")
        self.assertEqual(self.far()["steps"][1]["state"], "again")
        self.command("how-far", self.s.name, "2", "done")
        self.assertEqual(self.far()["done"], 2)
        self.result_file(no, "answer.json", dict(answer="No. Neither tray grew."))
        self.assertEqual(self.far()["steps"][1]["state"], "again")

    def test_how_far_manual_look_keeps_track_of_the_original_yes(self):
        first = self.far_job("pilot", answer="Yes.")
        self.far_job("pilot", "unclear")
        self.far_job("main")
        self.command("how-far", self.s.name, "2", "done")
        self.assertEqual(self.far()["done"], 3)
        self.far_job("pilot", answer="Yes.")
        self.assertEqual(self.far()["done"], 3)
        (self.s.dir / next(iter(first["files"]))).unlink()
        self.assertEqual(self.far()["steps"][1]["state"], "again")

    def test_how_far_manual_main_and_check_remember_old_problems(self):
        self.far_job("main", "failed")
        self.command("how-far", self.s.name, "3", "done")
        self.assertEqual(self.far()["steps"][2]["state"], "done")
        main = self.far_job("main")
        self.assertEqual(self.far()["steps"][2]["state"], "done")
        self.far_job("check", "unclear", second_model_for=main["id"])
        self.command("how-far", self.s.name, "4", "done")
        self.far_job("check", recount_of=main["id"])
        self.assertEqual(self.far()["steps"][3]["state"], "done")
        self.far_job("check", "unclear", second_model_for=main["id"])
        self.assertEqual(self.far()["steps"][3]["state"], "again")
        self.command("main-result", self.s.name, "Can't tell", "Too few seeds.", "--from", main["id"])
        self.command("how-far", self.s.name, "3", "done")
        self.assertEqual(self.far()["steps"][2]["state"], "again")

    def test_how_far_two_checks_belong_to_the_main_test(self):
        first = self.far_job("pilot", answer="Yes.")
        main = self.far_job("main")
        self.assertEqual(self.far()["done"], 3)
        f = self.s.meta / "clean.json"
        def count(job, changes=False):
            x = dict(experiment=job["id"], counted=True, changes=changes)
            trio.write_json(f, {"runs": [{"ended": 900, "passes": [{"recounts": [x]}]}]})
        count(main)
        self.assertIn("second model", self.far()["steps"][3]["label"])
        count(first)
        second = self.far_job("check", second_model_for=main["id"])
        self.assertIn("recount", self.far()["steps"][3]["label"])
        count(main)
        self.assertEqual(self.far()["done"], 4)
        self.assertEqual(self.far()["steps"][3]["label"], "Yes, both")
        self.command("how-far", self.s.name, "4", "done")
        second["status"] = "declined"
        self.s.save()
        self.assertEqual(self.far()["steps"][3]["state"], "again")
        self.command("how-far", self.s.name, "3", "done")
        count(main, True)
        self.assertEqual(self.far()["done"], 2)
        self.assertEqual(self.far()["steps"][2]["state"], "again")

    def test_how_far_unclear_pilot_and_unlabelled_result(self):
        self.far_job("pilot", "unclear")
        self.assertEqual([x["state"] for x in self.far()["steps"][1:3]], ["again", "later"])
        self.far_job("pilot", answer="Yes.")
        unknown = self.far_job("")
        self.assertEqual(self.far()["done"], 2)
        self.command("how-far", self.s.name, "3", "done")
        self.far_job("")
        self.assertEqual(self.far()["done"], 3)
        (self.s.dir / next(iter(unknown["files"]))).unlink()
        self.assertEqual(self.far()["steps"][2]["state"], "again")

    def test_how_far_changed_withdrawn_or_unclear_beats_done(self):
        s = self.s
        self.far_job("pilot", answer="Yes.")
        main = self.far_job("main")
        rel = self.result_file(main, "answer.json", dict(answer="Nobody said yes or no."))
        self.record(s, 3, answer="Yes. It worked.", answer_test=main["id"])
        self.assertEqual(self.far()["done"], 2)
        def pin(answer):
            self.command("main-result", s.name, answer, "The count.", "--from", main["id"])
        pin("Yes")
        self.command("how-far", s.name, "3", "done")
        self.assertEqual(self.far()["done"], 3)
        pin("Can't tell")
        self.assertEqual(self.far()["steps"][2]["state"], "again")
        (s.meta / "main-result.json").unlink()
        self.assertIn("withdrawn", self.far()["steps"][2]["why"])
        pin("Yes")
        (s.dir / rel).write_text("{}")
        self.assertEqual(self.far()["done"], 2)
        self.assertEqual(self.far()["steps"][2]["state"], "again")
        self.result_file(main, "answer.json", dict(answer="No."))
        self.command("how-far", s.name, "3", "auto")
        (s.meta / "main-result.json").unlink()
        self.result_file(main, "progress.json", dict(parts=[dict(done=1, total=3)]))
        self.assertEqual(self.far()["done"], 2)

    def test_how_far_fixed_plan_fresh_material_and_paper(self):
        s = self.s
        self.far_job("pilot")
        main = self.far_job("main")
        self.far_job("check", recount_of=main["id"])
        self.far_job("check", second_model_for=main["id"])
        test = self.far_job("main", final_for=main["id"])
        (s.dir / "PLAN.md").write_text("Use fresh trays.")
        self.assertEqual(self.far()["done"], 4)
        # Reuse the paper checker. Only its strict result can supply the record.
        claim = dict(text="Both trays grew.", state="shown", evidence=[dict(test=test["id"], says="Both grew.")])
        text = json.dumps(dict(question="Do they grow?", why="For the garden.", claims=[claim], gaps=[dict(id="G1")]))
        files = {"PLAN.md": "Use fresh trays.", "PAPER.json": text}
        with mock.patch.object(trio.clean, "code_of", return_value=files), \
                mock.patch.object(s, "git", side_effect=lambda *a: {"ls-tree": "PAPER.json\nPLAN.md", "show": text, "diff": ""}[a[0]]), \
                mock.patch.object(trio.paper, "short_of", return_value="") as check:
            review = lambda: trio.precheck.review(trio, s, "base", "kept", {}, rules={"rules": 2})
            proof = review()["proof"]
            check.assert_called_once_with(trio, s, test["id"], True)
            check.return_value = "The test reused material."
            self.assertNotIn("proof", review())
        self.record(s, 6)
        f = s.meta / "rounds/006.json"
        (s.dir / "PAPER.json").write_text(text)
        trio.write_json(f, trio.read_json(f) | dict(commit="kept", precheck=[dict(ref="kept", proof=proof)]))
        self.assertEqual(self.far()["done"], 5)
        (s.dir / "PAPER.md").write_text("Both trays grew at the same rate.")
        self.assertEqual(self.far()["done"], 6)
        upnext.step(trio, s, "Leave it here.", rests=True)
        self.assertTrue(self.row()["resting"])
        self.assertEqual(self.far()["done"], 6)
        trio.write_json(s.meta / "ended.json", dict(date="2026-01-01", reason="Enough.", full=True, answered=True))
        self.assertTrue(self.row()["ended"])
        self.assertEqual(self.far()["done"], 6)
        (s.dir / "PLAN.md").write_text("Changed.")
        self.assertEqual(self.far()["done"], 4)
        self.assertEqual(self.far()["steps"][4]["state"], "again")

    def test_how_far_bounded_reads_no_git(self):
        for i in range(10):
            self.far_job("pilot" if i % 2 else "main")
        page = self.house.for_path(str(self.s.dir))
        s = trio.CardStudy(self.s.dir)
        rounds = page.rounds(s)
        roles, changed = s.roles(rounds), s.changed_results(page.digest)
        with mock.patch.object(trio.Study, "git", side_effect=AssertionError), \
                mock.patch.object(trio.howfar, "small", wraps=trio.howfar.small) as read, \
                mock.patch.object(trio.Study, "test_result", side_effect=AssertionError):
            auto = trio.howfar.automatic(trio, s, "## Question\nGrow?", roles, changed,
                                          dict(basis="test", answer="none"), rounds, set())
            far = trio.howfar.display(*auto, {})
            self.assertEqual(far["done"], 3)
            self.assertLessEqual(read.call_count, 4)

    def test_main_result_follows_its_own_source(self):
        s = self.s
        j = self.job(s)
        pin = lambda source, text: self.command("main-result", s.name, "Yes, clearly.", text, "--from", source, "--open", "Check the second tray.")
        with self.assertRaises(SystemExit):
            pin(j["id"], "Dry soil.")
        self.finish(s, j)
        pin(j["id"], "Dry soil.")
        self.record(s, 2, did="Counted the trays.")
        row = self.row()
        self.assertEqual((row["answer"], row["sentence"], row["source"]), ("Yes, clearly.", "Dry soil.", j["id"]))
        self.assertEqual(row["check"], "Still open: Check the second tray.")
        file = s.meta / "rounds/002.json"
        r = trio.read_json(file)
        r["summary"]["answer_test"] = j["id"]
        r["audits"][0]["gemini"]["checked"] = ["Counted again."]
        trio.write_json(file, r)
        self.assertIn("Gemini checked", self.row()["check"])
        (s.dir / "outside").symlink_to(self.home / "studies.json")
        for source, text in [("BRIEF.md", "x"*161), ("missing.txt", "No."), ("../home/studies.json", "No."), ("outside", "No.")]:
            with self.assertRaises(SystemExit):
                pin(source, text)
        (s.dir / "results" / j["id"] / "answer.json").write_text("{}")
        self.assertEqual(self.row()["sentence"], "This result has changed.")
        pin("BRIEF.md", "New evidence.")
        self.assertEqual(self.row()["sentence"], "New evidence.")
        (s.dir / "BRIEF.md").write_text("A different question.")
        self.assertEqual(self.row()["sentence"], "This result has changed.")

    def test_checked_main_result_answers_new_and_old_endings(self):
        s = self.s
        main = self.far_job("main")
        self.command("main-result", s.name, "No", "Both trays grew.", "--from", main["id"], "--checked", "Ada")
        self.assertIn("Answered", self.command("end", str(s.dir), "Done"))
        file = s.meta / "ended.json"
        ending = trio.read_json(file)
        self.assertTrue(ending["answered"])
        trio.write_json(file, ending | {"answered": False})
        self.assertEqual(trio.read_ending(file)["status"], "Answered")
        self.assertFalse(trio.read_json(file)["answered"])
        main["ended"] += 1
        self.record(s, 2, answer="No. Both trays grew.", answer_test=main["id"])
        self.assertFalse(s.answered(s.roles()))  # A round cannot replace an invalid pin.
        self.assertEqual(trio.read_ending(file)["status"], "Ended without a clear answer")

    def test_recount_after_ending_and_before_reopening(self):
        s = self.s
        (s.dir / "CLAIMS.md").write_text("Still open.")
        self.far_job("pilot")
        main = self.far_job("main")
        self.record(s, 3, answer="Yes. Clay helped.", answer_test=main["id"])
        self.command("how-far", s.name, "3", "done")
        self.assertIn("Answered", self.command("end", str(s.dir), "Done"))
        self.recount(main, 400)
        path = s.meta / "clean.json"
        data = trio.read_json(path)
        del data["runs"][0]["passes"][0]["recounts"][0]["experiment"]
        trio.write_json(path, data)
        self.assertIn(trio.tables.NOTICE, self.command("how-far", s.name))
        self.assertIn("Ended without a clear answer", self.command("status", str(s.dir)))
        self.recount(main, 500)
        self.assertIn("Counted again and changed", self.command("how-far", s.name))
        s.reopen()
        self.record(s, 6, answer="No. Both trays tied.", answer_test=main["id"])
        self.assertTrue(s.answered(s.roles()))
        past, = (s.meta / "endings").glob("*.json")
        self.assertEqual(trio.read_ending(past)["status"], "Ended without a clear answer")

    def test_saved_answer_needs_its_own_checked_main_test(self):
        s = self.s
        main = self.far_job("main")["id"]
        pilot = self.far_job("pilot")["id"]
        unclear = self.far_job("main", "unclear")["id"]
        self.record(s, 4, answer="Yes. Earlier answer.", answer_test=main)
        self.assertTrue(s.answered(s.roles()))
        for source, answer, checked in [(main, "Can't tell", "Ada"), (main, "Yes", ""), (pilot, "Yes", "Ada"),
                                        (unclear, "Yes", "Ada"), ("BRIEF.md", "Yes", "Ada")]:
            self.command("main-result", s.name, answer, "One tray grew.", "--from", source,
                         "--checked", checked, "--open", "Repeat.")
            self.assertFalse(s.answered(s.roles()), (source, answer, checked))

    def test_main_answer_and_check_on_both_pages(self):
        s = self.s
        j = self.job(s)
        self.finish(s, j, "unclear")
        text = "Too few seeds grew."
        self.result_file(j, "answer.json", {"answer": "Can't tell. " + text})
        page = self.house.for_path(str(s.dir))
        current = lambda: page.current(s, page.view.Story(), [])["known"]
        self.assertEqual(current()["answer"], "Can't tell. " + text)
        self.record(s, 2, findings=[dict(text=text, basis="A count"), dict(text="The soil was dry.", basis="Notes")])
        check = "Counted again by GPT and Gemini"
        self.command("main-result", s.name, "Can't tell", text, "--from", j["id"], "--checked", check, "--open", "Only one tray.")
        row, known = self.row(), current()
        self.assertEqual(known["answer"], row["answer"] + ". " + row["sentence"])
        self.assertEqual(known["source"], j["id"])
        self.assertEqual(known["why"], row["check"])
        self.assertEqual(row["check"], check + " · Still open: Only one tray.")
        self.assertEqual([x["text"] for x in known["findings"]], ["The soil was dry."])
        self.result_file(j, "answer.json", {"answer": "Other words."})
        self.assertEqual(current()["answer"], "This result has changed.")
        self.assertNotIn(check, str(current()))

    def test_main_result_keeps_only_the_first_sentence_large(self):
        s = self.s
        job = self.job(s)
        self.finish(s, job)
        page = self.house.for_path(str(s.dir))
        first = "Growth was 1.5 cm."
        for rest in ("Three trays grew. One did not.", ""):
            text = (first + " " + rest).strip()
            self.command("main-result", s.name, "Yes, clearly.", text, "--from", job["id"])
            info = page.current(s, page.view.Story(), [])
            self.assertEqual(info["known"]["answer"], "Yes, clearly. " + first)
            self.assertEqual(info["known"].get("more", ""), rest)
            self.assertEqual(info["behind"], "1 test done.")
            self.assertEqual(self.row()["sentence"], text)

    def test_planned_times_and_by_itself_are_display_only(self):
        args = ("planned", "add", "--who", "gpt", "--where", self.s.name)
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError):
            self.command(*args, "Read notes", "--when", "2030-01-02T10:00")
            self.assertEqual(self.row()["next"], "planned")
            upnext.step(trio, self.s, "Read the count.")
            self.command(*args, "Count seeds", "--when", "2030-01-01T23:00", "--by-itself")
            self.assertEqual((self.row()["next"], self.row()["detail"]), ("starts by itself", "Count seeds"))
            self.assertEqual([(x["state"], x["wait"]) for x in self.worker("gpt")["then"]],
                             [("planned", ""), ("automatic", "")])
            self.assertFalse(upnext.read(trio))

    def test_plans_are_notes_and_leave_on_start_or_drop(self):
        add = ("planned", "add", "--where", "studio")
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError):
            key = self.command(*add, "--who", "studio,gpt", "Compare two cuts", "--when", "from 23:00",
                               "--minutes", "12", "--needs-yes")
            other = self.command(*add, "--who", "card", "Count", "--after", "a break", "--when", "tomorrow")
            self.assertEqual(self.worker()["then"][0]["follows"], "a break")
            self.assertEqual({x["id"] for x in json.loads(self.command("planned", "list"))}, {key, other})
            self.command("planned", "drop", other)
            self.assertFalse(upnext.read(trio))
            entries = lineup.read(trio)
            entries[0]["added"] -= 3 * 86400
            trio.write_json(self.home / "queue.json", entries)
            for w in ("gpt", "studio"):
                note, = self.worker(w)["ask"]
                self.assertEqual(note["since"], entries[0]["added"])
                self.assertTrue(note["from"] and note["duration"])
                self.assertFalse(note["wait"])
        self.command("beside", "--planned", key, "studio", "Compare two cuts", "--who", "gpt,studio",
                     "--minutes", "12", "--", sys.executable, "-c", "pass")
        self.assertEqual(json.loads(self.command("planned", "list")), [])
        self.assertFalse(self.worker("gpt")["ask"] or self.worker("gpt")["then"])

    def test_automatic_cleaning_in_then(self):
        self.s.pause()
        fault = dict(id="c1-K1", by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1})
        trio.write_json(self.s.meta / "clean.json", {"new": [fault]})
        trio.write_json(self.home / "plan.json", {"work": {"on": True, "tidy": True}, "keep": {"gpt": 60}})
        self.assertEqual(self.row()["next"], "nothing planned")
        def limits(left):
            trio.save_limits({a: dict(tried=time.time(), failed=False, rows=[dict(name="Week", left=v, resets=None)])
                              for a, v in (("gemini", 80), ("gpt", left))})
        limits(60)
        self.assertFalse(any(w["then"] for w in self.read()["queue"]))
        limits(61)
        self.assertEqual(self.worker("trio")["then"][0]["what"], "Clean up known faults")
        self.assertEqual(self.row()["next"], "starts by itself")
        self.s.pause(False)
        trio.write_json(self.home / "night.json", dict(on=True, since=time.time(), until=time.time()+3600,
                        studies=[], clean=[str(self.s.dir)]))
        self.assertEqual(self.row()["next"], "starts by itself")
        limits(59)
        self.assertEqual(self.row()["next"], "nothing planned")
        self.assertFalse(any(w["then"] for w in self.read()["queue"]))

    def test_only_the_next_paused_cleanup_is_in_the_queue(self):
        first, second = self.make("Shoots"), self.s
        fault = dict(id="c1-K1", by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1})
        for s in (first, second):
            s.pause()
            s.switch("claude", False)
            trio.write_json(s.meta / "clean.json", {"new": [fault]})
        trio.write_json(self.home / "plan.json", {"work": {"on": True, "tidy": True, "order": [str(first.dir)]}})
        trio.save_limits({a: dict(tried=time.time(), failed=False, rows=[dict(name="Week", left=v, resets=None)])
                          for a, v in (("gemini", 80), ("gpt", 60))})
        self.enterContext(mock.patch.object(trio, "readings", side_effect=AssertionError))
        clean, = self.worker("trio")["then"]
        self.assertEqual((clean["name"], clean["wait"]), (first.name, "Gemini repairs, GPT checks."))
        first.state["rest"]["gemini"] = time.time() + 300
        first.save()
        clean, = self.worker("trio")["then"]
        self.assertEqual(clean["name"], second.name)
        second.switch("gemini", False)
        self.assertFalse(any(w["then"] for w in self.read()["queue"]))
        second.set_option("alone", True)
        trio.write_json(self.home / "plan.json", {"work": {"on": True}})
        clean, = self.worker("trio")["then"]
        self.assertIn("GPT prepares", clean["wait"])
        trio.write_json(second.meta / "clean.json", {"new": [fault], "pending": {fault["id"]: {}}})
        second.switch("gemini", True)
        clean, = self.worker("trio")["then"]
        self.assertIn("Gemini checks", clean["wait"])

    def test_card_sample_stays_off_page_thread_and_hides_paths(self):
        self.enterContext(mock.patch.object(trio, "free_memory", return_value=2))
        program = self.root.name + ".exe"
        outputs = [mock.Mock(stdout="345, 37, 512"), mock.Mock(stdout=f"folder\\{program}\n/else/{program}\n")]
        with mock.patch.object(subprocess, "run", side_effect=outputs):
            text = trio.memory_report()["use"]
        self.assertIn("37%", text)
        self.assertEqual(text.count(program), 1)
        self.assertNotIn("folder", text)
        self.assertNotIn("/", text)
        for load in (0, 7, 14, 15, 37):
            with mock.patch.object(subprocess, "run", side_effect=[mock.Mock(stdout=f"10, {load}, 500"), mock.Mock(stdout="N/A")]):
                label = "Quiet" if load < 15 else "Used by another program"
                self.assertEqual(trio.memory_report()["use"], f"{label}, {load}% busy.")
        with mock.patch.object(subprocess, "run", side_effect=OSError):
            self.assertEqual(trio.memory_report()["use"], "Can't be read now")
        with mock.patch.object(trio.threading, "Thread") as thread, mock.patch.object(
                trio, "memory_report", return_value={"pc": 8, "card": 4, "use": text}) as probe, mock.patch.object(
                time, "monotonic", side_effect=[0, 1, 29, 30, 61]):
            self.assertEqual(self.house.read_memory(), {})
            self.assertEqual(self.house.read_memory(), {})
            probe.assert_not_called()
            thread.call_args.kwargs["target"]()
            self.assertEqual(self.house.read_memory(), {"pc": 8, "card": 4, "use": text})
            thread.assert_called_once()
            self.assertEqual(self.house.read_memory()["use"], text)
            self.assertEqual(self.house.read_memory()["use"], text)  # second sample is still being read
            self.assertEqual(thread.call_count, 2)
            probe.assert_called_once()

    def test_future_renewal_is_display_only(self):
        now = time.time()
        for i, resets in enumerate([now + 3600, None, None]):
            trio.save_limits({"gpt": dict(tried=now+i, failed=False, rows=[dict(name="Week", left=23, resets=resets)])})
        saved = trio.read_json(self.home / "limits.json")
        self.assertIsNone(saved["gpt"]["rows"][0]["resets"])
        look = dict(plan=self.house.plan(), limits={"gpt": dict(now=saved["gpt"], reading=False)}, studies=[], work=dict(cost=[]))
        left = lambda: trio.front.left(look, {}, {"gpt": "GPT"}, saved=saved)[0]
        self.assertEqual(left()["rows"][0]["resets"], now + 3600)
        with mock.patch.object(time, "time", return_value=now + 3900):
            self.assertIsNone(left()["rows"][0]["resets"])
        look["limits"]["gpt"]["now"] = {"failed": True, "rows": []}
        self.assertEqual(left()["previous"][0]["read"], now + 2)
        trio.save_limits({"gpt": dict(tried=now+3, failed=False, rows=[dict(name="Week", left=93, resets=None)])})
        self.assertNotIn("renewal", trio.read_json(self.home / "limits.json")["gpt"]["rows"][0])

    def result_file(self, j, name, data, suffix=""):
        rel = f"results/{j['id']}{suffix}/{name}"
        path = self.s.dir / rel
        path.parent.mkdir(exist_ok=True, parents=True)
        trio.write_json(path, data)
        j["files"][rel] = self.house.for_path(str(self.s.dir)).digest(path)
        self.s.save()
        return rel

    def test_logbook_uses_test_name_and_recorded_end(self):
        s = self.s
        j = self.job(s)
        self.finish(s, j)
        self.result_file(j, "answer.json", dict(answer="**Verdict: three grew.**"))
        trio.append(s.meta / "logbook.jsonl", dict(kind="Test", id=j["id"], at=time.time(), state="Finished",
                                                  asks="This test", result="**Verdict: three grew.**"))
        page = self.house.for_path(str(s.dir))
        row = page.logbook(s)[0]
        self.assertEqual((row["asks"], row["at"]), ("Does water help?", 150))
        self.assertIn("three grew", row["result"].lower())
        self.assertNotIn("**", row["result"])
        j.pop("ended")
        self.record(s, 1)
        row = page.logbook(s)[0]
        self.assertEqual((row["asks"], row["at"]), (j["id"], 0))
        self.result_file(j, "run.json", dict(exit=0, started="1970-01-01T00:02:00+00:00", seconds=50))
        self.assertEqual(page.logbook(s)[0]["at"], 170)

    def test_failure_with_a_reason_is_not_an_inconclusive_answer(self):
        s = self.s
        j = self.job(s)
        self.finish(s, j, "failed")
        self.result_file(j, "run.json", dict(exit=1))
        page = self.house.for_path(str(s.dir))
        for saved in [dict(answer="Can't tell. The model took too long to load."),
                      dict(answer="Stopped.", reason="The model took too long to load.")]:
            self.result_file(j, "answer.json", saved)
            result = page.ended(s)[0]
            self.assertEqual(result["label"], "Stopped by an error")
            self.assertIn("took too long", result["answer"] + result["explanation"])
            self.assertNotIn("cause not known", result["explanation"])
            self.assertNotIn("Can't tell", result["answer"])
        self.result_file(j, "answer.json", {})
        rel = f"results/{j['id']}/summary.md"
        (s.dir / rel).write_text("**Verdict: Stopped because the model took too long to load.**")
        j["files"][rel] = page.digest(s.dir / rel)
        self.assertNotIn("cause not known", page.ended(s)[0]["explanation"])

    def test_finished_reading_replaces_requests_even_in_old_logbook(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        j = self.job(s)
        self.finish(s, j)
        page = self.house.for_path(str(s.dir))
        wait = "Two AIs still have to read the replies."
        self.result_file(j, "answer.json", {"answer": "Can't tell yet.", "why": wait})
        words = dict(question="Did water help?", answer="cannot say", why=wait, next=wait,
                     bars=[dict(label="trays", count=1, of=2)])
        (s.meta / "words").mkdir()
        trio.write_json(s.meta / "words/r1-water.json", dict(words=words, by="gpt", check="gemini"))
        self.assertEqual(page.ended(s)[0]["label"], "Not read yet")
        self.assertNotIn("Can't tell", page.ended(s)[0]["answer"])
        log = s.meta / "logbook.jsonl"
        trio.append(log, dict(kind="Test", id=j["id"], state="Finished", result=wait, means=wait, next=wait, at=151))
        old = log.read_bytes()
        j["reading"] = "done"
        j["ended"] = time.time()
        r = trio.readers.compare({"question": "Did water help?", "answers": ["yes", "no"]},
                                 {"gpt": {"a": "yes"}, "gemini": {"a": "yes"}}, [], 0, trio.NAMES, {}, 2)
        self.result_file(j, "reading.json", r, trio.BY_AIS)
        research = page.research()
        self.assertEqual(research["results"][0]["label"], "Finished")
        for shown in (research["results"][0], research["logbook"][0], page.ended(s)[0],
                      page.current(s, page.view.Story(), [])["known"], self.row(), self.read()["history"]):
            self.assertNotIn("still have to", json.dumps(shown))
            self.assertIn("Read by AIs", json.dumps(shown))
        self.assertEqual(log.read_bytes(), old)
        self.result_file(j, "answer.json", {"answer": "Can't tell. yet"})
        self.assertEqual(page.ended(s)[0]["answer"], trio.readers.sentence(r))
        for before in ("Two replies can be read, and two AIs still have to do so.",
                       "No reply was judged. The readers read them next.",
                       "The answer came before two AIs read the replies. Their readings have not been counted."):
            self.result_file(j, "answer.json", {"answer": "Can't tell yet", "why": before})
            self.assertEqual(page.ended(s)[0]["answer"], trio.readers.sentence(r))
        with mock.patch.object(sys, "argv", ["trio.py", "jobs", str(s.dir)]), contextlib.redirect_stdout(io.StringIO()) as out:
            trio.main()
        self.assertIn("Read by AIs", out.getvalue())
        self.assertNotIn("still have to", out.getvalue())
        self.record(s, 2, answer=wait, answer_test=j["id"], missing=wait,
                    findings=[dict(text=wait, basis="results/r1-water/answer.json")])
        known = page.current(s, page.view.Story(), [])["known"]
        self.assertNotIn(wait, json.dumps(known))
        self.assertIn("Read by AIs", self.row()["sentence"])
        self.record(s, 3, missing=wait, answer_test="r3-soil")
        self.assertIn("still have to", page.current(s, page.view.Story(), [])["known"]["missing"])

    def test_main_result_keeps_its_place_after_a_pilot_and_articles(self):
        s = self.s
        main = self.job(s)
        self.finish(s, main)
        pilot = dict(id="r2-soil", script="jobs/soil.sh", status="waiting", commit="abc")
        s.state["jobs"].append(pilot)
        self.finish(s, pilot)
        pilot["ended"] = 250
        self.result_file(pilot, "answer.json", {"answer": "The trays are ready."})
        self.record(s, 2, [dict(script=pilot["script"], role="pilot", asks="Are the trays ready?")])
        page = self.house.for_path(str(s.dir))
        for later in (False, True):
            if later:
                self.record(s, 3, findings=[dict(text=f"Report {n} on seeds.", basis="https://example.org/article") for n in range(3)])
            known = page.current(s, page.view.Story(), [])["known"]
            self.assertEqual(known["answer"], "The seeds grew faster.")
            self.assertEqual(known["source"], main["id"])
            self.assertNotIn(known["answer"], str(known["findings"]))
            self.assertEqual(self.row()["sentence"], known["answer"])
        (s.dir / "results/r1-water/answer.json").write_text("{}")
        self.assertNotIn("grew faster", json.dumps(page.current(s, page.view.Story(), [])))

    def test_outcomes_keep_the_script_answer_and_never_guess_a_memory_stop(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        j = self.job(s)
        self.finish(s, j)
        page = self.house.for_path(str(s.dir))
        for state, code, answer, label in [
            ("unclear", 3, "Can't tell yet", "Can't tell"),
            ("finished", 0, "A person still needs to read the replies.", "Not read yet"),
            ("failed", 3, "Too few seeds.", "Not finished"),
            ("failed", 1, "The count was two.", "Stopped by an error"),
            ("failed", -9, "The count was two.", "Not finished"),
            ("failed", 137, "The count was two.", "Not finished"),
            ("failed", "stopped by Trio: the approved time was over", "Too few seeds.", "Not finished"),
        ]:
            j["status"] = state
            self.result_file(j, "answer.json", dict(answer=answer))
            self.result_file(j, "run.json", dict(exit=code))
            self.result_file(j, "output.log", "MemoryError: out of memory")
            got = page.research()["results"][0]
            self.assertEqual(got["label"], label)
            self.assertEqual(got["answer"], page.view.plain_answer(answer))
            self.assertTrue(got["explanation"])
            self.assertEqual(page.logbook(s)[0]["state"], label)
            if code in (-9, 137, 1):
                self.assertIn("cause not known", got["explanation"])
                self.assertIn("Its output mentions full memory.", got["explanation"])
                self.assertNotIn("ran out", got["explanation"])
            elif isinstance(code, str):
                self.assertIn("Trio stopped", got["explanation"])

    def test_deciding_part_and_missing_parts_named_without_promoting_evidence(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        j = self.job(s)
        self.finish(s, j, "failed")
        self.result_file(j, "run.json", dict(exit=3))
        self.result_file(j, "progress.json", dict(parts=[dict(name="Main count", done=3, total=3),
                                                       dict(name="Extra trays", done=0, total=2)]))
        page = self.house.for_path(str(s.dir))
        row = page.research()["results"][0]
        self.assertEqual(row["label"], "Answer recorded")
        self.assertTrue(row["answered"])
        self.assertIn("Finished Main count.", row["explanation"])
        self.assertIn("Still missing Extra trays.", row["explanation"])
        self.assertFalse(s.completed(j))
        self.assertEqual(page.logbook(s)[0]["state"], "Answer recorded")
        self.result_file(j, "answer.json", {})
        row = page.ended(s)[0]
        self.assertFalse(row["answered"])
        self.assertEqual(row["label"], "Not finished")

    def test_later_main_test_points_from_paper_map_and_test(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        old = self.job(s, role="pilot")
        self.finish(s, old, "unclear")
        chart = self.result_file(old, "chart.json", {"series": [{"name": "First", "points": [{"x": 1, "y": 2}]}]})
        new = dict(id="r2-more", script="jobs/more.sh", commit="abc", status="waiting")
        s.state["jobs"].append(new)
        self.record(s, 2, [dict(script=new["script"], asks="Does water help?", role="main")])
        self.finish(s, new)
        new["ended"] = 250
        s.save()
        page = self.house.for_path(str(s.dir))
        trio.write_json(s.dir / trio.paper.PAPER, {"charts": [{"file": chart}], "claims": [{"text": "No answer yet.", "state": "idea",
                        "evidence": [{"test": old["id"], "says": "Can't tell."}]}]})
        original = ("### Initial test\n- **Confidence:** Low\n- **Evidence:** results/r1-water/answer.json\n"
                    "### Both tests\n- **Evidence:** results/r1-water/answer.json and results/r2-more/answer.json")
        (s.dir / "CLAIMS.md").write_text(original)
        data = page.research()
        for item in (data["claims"][0], data["paper"]["page"]["claims"][0], data["paper"]["page"]["charts"][0], data["results"][1],
                     next(x for x in data["logbook"] if x["id"] == old["id"])):
            self.assertEqual(item["update"]["test"], new["id"])
        self.assertNotIn("update", data["claims"][1])
        self.assertEqual(data["claims"][0]["confidence"], "Low")
        self.assertEqual((s.dir / "CLAIMS.md").read_text(), original)
        self.record(s, 2, [dict(script=new["script"], asks="Does light help?", role="main")])
        self.assertNotIn("update", page.research()["claims"][0])
        self.record(s, 2, [dict(script=new["script"], asks="Does water help?", role="main")])
        (s.dir / "results/r2-more/answer.json").write_text("{}")
        self.assertNotIn("update", page.research()["results"][1])

    def test_round_updates_require_results_or_changed_answers(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        page = self.house.for_path(str(s.dir))
        job = self.job(s)
        self.assertFalse(page.research()["round_updates"])  # only a request
        job.update(status="finished", ended=150, files={})
        s.save()
        self.assertFalse(page.research()["round_updates"])  # no output
        self.finish(s, job)
        self.record(s, 2, answer="Yes.", answer_test=job["id"])
        self.record(s, 3, answer="Yes.", answer_test=job["id"], did="Repaired the count.")
        self.record(s, 4, passed=False, answer="No.", answer_test=job["id"])
        self.record(s, 5, answer="No.", answer_test="missing")
        self.record(s, 6, answer="No.", answer_test=job["id"])
        for n in range(7, 58):
            self.record(s, n, did="Prepared the next test.")
        for n in (2, 6):
            os.utime(s.meta / "rounds" / f"{n:03}.json", (100*n, 100*n))
        data = page.research()
        self.assertEqual(len(data["rounds"]), 50)
        self.assertEqual(data["round_updates"], {1: 150, 2: 200, 6: 600})
        self.assertEqual(page.research(older=True)["round_updates"], data["round_updates"])
        (s.dir / "results" / job["id"] / "answer.json").write_text("{}")
        self.assertFalse(page.research()["round_updates"])

    def test_only_passed_answers_link_tests_with_different_wording(self):
        page, old, new = self.two_results(same=False)
        for passed in (False, True):
            self.record(self.s, 3, passed=passed, answer="All grew.", answer_test=new["id"])
            earlier = page.research()["results"][1]
            self.assertEqual(earlier.get("update", {}).get("test"), new["id"] if passed else None)

    def two_results(self, same=True):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        old = self.job(s, role="pilot" if same else "main")
        self.finish(s, old)
        new = dict(id="r2-more", script="jobs/more.sh", commit="abc", status="waiting")
        s.state["jobs"].append(new)
        asks = "Does water help?" if same else "Did they grow faster?"
        self.record(s, 2, [dict(script=new["script"], asks=asks, role="main")],
                    **({} if same else dict(answer="Yes. They grew.", answer_test=old["id"])))
        self.finish(s, new)
        new["ended"] = 250
        s.save()
        return self.house.for_path(str(s.dir)), old, new

    def recount(self, job, ended):
        count = dict(experiment=job["id"], counted=True, changes=True, plain="The new count leaves a tie.")
        step = dict(fixed=[], gone=[], added=[], recounts=[count], back="")
        trio.write_json(self.s.meta / "clean.json", {"runs": [dict(t=180, ended=ended, start=0, passes=[step])]})
        return count["plain"]

    def test_answer_in_every_view(self):
        """A pin competes with a different round answer. Only a checked main can settle the ending."""
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        # Each cell gives the displayed answer and step 3. A pilot cannot complete step 3.
        # Columns are intact and incomplete (for any of the reasons below).
        cases = {
            ("round", "main"): ("round", "retry"),
            ("round", "pilot"): ("none", "none"),
            ("round", ""): ("none", "none"),
            ("pin", "main"): ("pin", "pin-retry"),
            ("pin", "pilot"): ("pin-pilot", "pin-pilot"),
            ("pin", ""): ("pin", "pin-retry"),
        }
        issues = ["intact", "failed", "pending", "no output", "partial count"]
        counts = ["none", "named", "only possible test", "ambiguous"]
        verdicts = ["Yes", "No", "Can't tell"]
        trials = [(*case, None) for case in itertools.product(cases, verdicts, issues, counts)]
        trials += [((origin, "main"), "Yes", "intact", "none", rules)
                   for origin, rules in [("round", 1), ("round", 2), ("pin", 2)]]
        for i, ((origin, role), verdict, issue, count, old_rules) in enumerate(trials):
            with self.subTest(origin=origin, role=role, verdict=verdict, issue=issue, count=count, old_rules=old_rules):
                s = self.s = self.make(f"Garden{i}")
                trio.write_json(self.home / "studies.json", trio.studies()[-1:])
                if count == "ambiguous":
                    self.far_job("pilot")
                job = self.far_job("" if old_rules else role, answer="Yes. Sprouts appeared.")
                key = job["id"]
                if old_rules:
                    trio.write_json(s.meta / "roles.json", {"jobs": {key: {"role": role}}})
                if issue == "no output":
                    del job["files"][f"results/{key}/answer.json"]
                    (s.dir / "results" / key / "answer.json").unlink()
                elif issue == "partial count":
                    self.result_file(job, "progress.json", dict(parts=[dict(done=5, total=10)]))
                elif issue == "failed":
                    job.update(reading="failed")
                elif issue == "pending":
                    job.update(approved_reading=dict(file="replies.jsonl", question="Did it grow?", answers=["yes", "no"], most=5))
                pin = origin == "pin"
                said = verdict + ". Clay helped."
                if old_rules == 1:
                    self.record(s, 2, rules=1, answer=said)
                else:
                    self.record(s, s.state["round"] + 1, answer="Yes. Earlier answer." if pin else said, answer_test=key)
                if pin:
                    self.command("main-result", s.name, verdict, "Clay helped.", "--from", key, "--checked", "Ada")
                if count != "none":
                    self.recount(job, 500)
                    if count != "named":
                        path = s.meta / "clean.json"
                        data = trio.read_json(path)
                        del data["runs"][0]["passes"][0]["recounts"][0]["experiment"]
                        trio.write_json(path, data)

                cell = cases[origin, role][issue != "intact"]
                shown = cell not in ("retry", "none")
                changed = shown and count in ("named", "only possible test")
                notice = " " + trio.tables.NOTICE if shown and count == "ambiguous" else ""
                expected = "Counted again and changed. The new count leaves a tie." if changed else said + notice if shown else ""
                step = ("again" if changed or shown and verdict == "Can't tell" or cell.endswith("retry") else
                        "later" if cell in ("none", "pin-pilot") else "done")
                answered = role == "main" and issue == "intact" and count == "none" and verdict != "Can't tell"
                status = "Answered" if answered else "Ended without a clear answer" if role == "main" else "Ended early"
                page = self.house.for_path(str(s.dir))
                study = page.current(s, page.story, [])
                known = study["known"]
                research, home = self.row(), trio.tables.home(trio, self.house)["studies"][0]
                for row in home, research:
                    text = "" if row["answer"] == "none" else row["answer"].capitalize() + ". " + row["sentence"]
                    self.assertEqual(text, expected)
                for row in home, research, study:
                    progress = row["how_far"]["steps"][2]
                    self.assertEqual(progress["state"], step)
                    self.assertEqual("Counted again" in progress["label"], changed)
                    self.assertEqual(trio.tables.NOTICE in progress["label"], bool(notice))
                    if pin and verdict == "Yes" and role != "pilot" and count == "none":
                        self.assertEqual(row["how_far"]["steps"][1]["state"], "done" if step == "done" else "later")
                if notice and step == "done":
                    progress = self.command("how-far", s.name, "3", "done", "Checked it myself")
                    self.assertIn("How far: 3 of 6 done", progress)
                    self.assertIn("3 Main test · done · Yes · " + trio.tables.NOTICE, progress)
                self.assertEqual(" ".join(filter(None, (known["answer"], known.get("more")))), expected)
                self.assertEqual(known.get("answer_test"), key if shown else None)
                self.assertEqual(s.answered(s.roles()), answered)
                s.end("Done.")
                file = s.meta / "ended.json"
                ending = trio.read_json(file)
                self.assertEqual(ending["answered"], answered)
                self.assertEqual(page.study_copy()["answer"], expected)
                trio.write_json(file, ending | {"answered": not answered})
                self.assertEqual(trio.read_ending(file)["status"], status)

    def test_recount_without_an_answer_only_corrects_its_own_line(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        cited = "results/r1-sprouts/answer.json"
        cases = [("pilot", "full", ""), ("pilot", "full", cited), ("", "full", ""), ("", "full", cited), ("main", "full", cited),
                 ("main", "small", ""), ("main", "first", ""), ("pilot", "full", "https://example.org")]
        for i, (role, rule, basis) in enumerate(cases):
            with self.subTest(role=role, rule=rule, basis=basis):
                s = self.s = self.make(f"Seeds{i}")
                trio.write_json(self.home / "studies.json", trio.studies()[-1:])
                j = self.far_job(role, answer="Three of four.")
                path = s.meta / "rounds/001.json"
                trio.write_json(path, trio.read_json(path) | {"rule": rule})
                literature = basis.startswith("https")
                if basis:
                    self.record(s, 2, findings=[dict(text="Rain helps." if literature else "Three of four.", basis=basis)])
                page = self.house.for_path(str(s.dir))
                self.assertFalse(page.current(s, page.story, [])["known"]["answer"])
                new = self.recount(j, 300)
                expected = "Rain helps." if literature else "No answer yet." if rule != "full" else new
                for r in self.row(), trio.tables.home(trio, self.house)["studies"][0]:
                    self.assertEqual((r["answer"], r["sentence"]), ("none", expected))
                    self.assertNotIn("recount", r["how_far"]["steps"][2]["label"])
                known = page.current(s, page.story, [])["known"]
                self.assertFalse(known["answer"])
                self.assertNotIn("Three of four", str(known))
                if rule == "full":
                    self.assertEqual(known["findings"][0]["text"], expected)
                s.end("Done.")
                copy = page.study_copy()
                self.assertFalse(copy["answer"])
                self.assertEqual(copy["tests"][0]["answer"], new)

    def test_only_a_possible_main_can_flag_an_ambiguous_round(self):
        pilot = self.far_job("pilot")
        main = self.far_job("main")
        other = self.far_job("main")
        self.record(self.s, 4, rules=1, answer="Yes. Clay helped.")
        self.far_job("check", recount_of=other["id"])
        self.far_job("check", second_model_for=other["id"])
        page = self.house.for_path(str(self.s.dir))
        for job, end, notice in [(pilot, 500, False), (main, 350, False), (main, 500, True),
                                 (other, 375, False), (other, 700, True)]:
            self.recount(job, end)
            row = self.row()
            suffix = " " + trio.tables.NOTICE if notice else ""
            self.assertEqual(row["sentence"], "Clay helped." + suffix)
            self.assertEqual(page.current(self.s, page.story, [])["known"]["answer"], "Yes. Clay helped." + suffix)
            self.assertEqual("recount" in row["how_far"]["steps"][2]["label"], notice)
            self.assertEqual(row["how_far"]["steps"][3]["state"], "again" if job is other and notice else "done")
        path = self.s.meta / "clean.json"
        data = trio.read_json(path)
        del data["runs"][0]["passes"][0]["recounts"][0]["experiment"]
        trio.write_json(path, data)
        self.assertIn(trio.tables.NOTICE, self.row()["sentence"])

    def test_later_finding_keeps_its_wording(self):
        j = self.far_job("pilot")
        self.recount(j, 180)
        self.record(self.s, 2, findings=[dict(text="Both trays tied.", basis="results/r1-sprouts/answer.json")])
        page = self.house.for_path(str(self.s.dir))
        self.assertEqual(page.current(self.s, page.story, [])["known"]["findings"][0]["text"], "Both trays tied.")
        main = self.far_job("main")
        self.record(self.s, 4, answer="Yes. Clay helped.", answer_test=main["id"])
        new = self.recount(main, 450)
        self.record(self.s, 5, findings=[dict(text="Both trays tied.", basis=f"results/{main['id']}/answer.json")])
        known = page.current(self.s, page.story, [])["known"]
        self.assertIn(new, known["answer"])
        self.assertEqual(known["findings"][0]["text"], "Both trays tied.")

    def test_incomplete_main_cannot_support_a_legacy_answer(self):
        main = self.far_job("main")
        other = self.far_job("main")
        self.result_file(other, "progress.json", dict(parts=[dict(done=1, total=2)]))
        self.record(self.s, 3, answer="Yes. Clay helped.")
        path = self.s.meta / "rounds/003.json"
        trio.write_json(path, trio.read_json(path) | {"rules": 1})
        self.recount(other, 400)
        self.assertEqual(self.row()["sentence"], "Clay helped.")
        new = self.recount(main, 400)
        self.assertEqual(self.row()["sentence"], new)

    def test_later_unchanged_recount_wins(self):
        main = self.far_job("main", answer="Yes. Rain helped.")
        self.recount(main, 400)
        path = self.s.meta / "clean.json"
        data = trio.read_json(path)
        count = dict(experiment=main["id"], changes=False, counted=True)
        data["runs"].append(dict(ended=500, passes=[dict(recounts=[count])]))
        trio.write_json(path, data)
        self.assertEqual(self.row()["sentence"], "Yes. Rain helped.")

    def check_recount(self, expected, state, stale):
        s = self.s
        page = self.house.for_path(str(s.dir))
        known = page.current(s, page.story, [])["known"]
        for row in (self.row(), trio.tables.home(trio, self.house)["studies"][0]):
            self.assertIn(expected, row["sentence"])
            self.assertEqual(row["how_far"]["steps"][2]["state"], state)
            self.assertEqual(bool(row.get("answer_recounted")), state == "again")
            if state == "again":
                self.assertEqual(row["answer"], "Counted again and changed")
                self.assertIn("Counted again and changed", row["how_far"]["steps"][2]["label"])
        self.assertIn(expected, known["answer"] + " " + known.get("more", ""))
        self.assertNotIn(stale, json.dumps(known))
        s.end("Done.")
        copy = page.study_copy()
        self.assertIn(expected, copy["answer"])
        if state == "again":
            for answer in known["answer"], copy["answer"]:
                self.assertTrue(answer.startswith("Counted again and changed."), answer)
        self.assertNotIn(stale, json.dumps(copy))
        s.reopen()
        s.pause(False)

    def test_recount_main_and_pilot_findings(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        pilot = self.far_job("pilot", answer="Three of four.")
        main = self.far_job("main", answer="Yes. Eight of ten.")
        self.record(s, 3, answer="Yes. Water helped.", answer_test=main["id"])
        first = dict(text="Eight of ten.", basis=f"results/{main['id']}/answer.json")
        other = dict(text="Three of four.", basis=f"results/{pilot['id']}/answer.json")
        self.record(s, 4, findings=[first, other])
        self.recount(pilot, 500)
        page = self.house.for_path(str(s.dir))
        known = page.current(s, page.story, [])["known"]
        self.assertNotIn("Three of four", json.dumps(known))
        self.assertEqual(self.far()["steps"][2]["state"], "done")
        self.assertNotEqual(self.row()["answer"], "can't tell")
        self.assertNotIn("Three of four", json.dumps(page.ended(s)))
        self.record(s, 5, findings=[other])
        self.check_recount("Water helped", "done", "Three of four")
        self.recount(main, 600)
        self.check_recount("leaves a tie", "again", "Eight of ten")

    def test_recount_accepted_and_passed_with_other_main_finding(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        sand = self.far_job("main", answer="Yes. Sand helped.")
        clay = self.far_job("main", answer="Yes. Clay helped.")
        self.record(s, 3, answer="Yes. Sand helped.", answer_test=sand["id"])
        for passed in (False, True):
            self.record(s, 4, passed=passed, answer="Yes. Clay helped.", answer_test=clay["id"])
            if not passed:
                path = s.meta / "rounds/004.json"
                trio.write_json(path, trio.read_json(path) | {"accepted": {"at": 410}})
            else:
                self.record(s, 5, findings=[dict(text="Sand helped.", basis="results/r1-sprouts/answer.json")])
            self.recount(sand, 600)
            self.check_recount("Clay helped", "done", "Sand helped")
            self.recount(clay, 600)
            self.check_recount("leaves a tie", "again", "Clay helped")

    def test_recount_reading_finding_and_copies(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        main = self.far_job("main", answer="Yes. Eight of ten.")
        path = self.result_file(main, "reading.json", {}, "-read-by-ais")
        self.record(s, 2, answer="Yes. Eight of ten.", answer_test=main["id"])
        self.record(s, 3, findings=[dict(text="Eight of ten.", basis=path)])
        self.result_file(main, "progress.json", dict(parts=[dict(done=10, total=10)]))
        self.recount(main, 400)
        self.check_recount("leaves a tie", "again", "Eight of ten")
        page = self.house.for_path(str(s.dir))
        copy = trio.byhand.result_copy(trio, s, page.research(), main["id"])
        self.assertIn("leaves a tie", copy["answer"])
        self.assertEqual((copy["count"], copy["bars"], copy["charts"]), (None, [], []))
        self.assertIn("counted again", copy["status"].lower())

    def test_recount_unlabelled_and_ambiguous(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        main = self.far_job("main", answer="Yes. Eight of ten.")
        self.recount(main, 500)
        path = self.s.meta / "clean.json"
        data = trio.read_json(path)
        del data["runs"][0]["passes"][0]["recounts"][0]["experiment"]
        trio.write_json(path, data)
        self.check_recount("leaves a tie", "again", "Eight of ten")
        self.far_job("main", answer="Yes. Sand helped.")
        self.assertIn("Sand helped", self.row()["sentence"])
        self.assertIn("recount", self.row()["sentence"].lower())
        self.assertEqual(self.far()["steps"][2]["state"], "done")

    def test_recount_pinned_file_and_unclear_source(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        main = self.far_job("main", answer="Yes. Eight of ten.")
        self.recount(main, 500)
        self.command("main-result", self.s.name, "Yes", "Eight of ten.", "--from", "results/r1-sprouts/answer.json",
                     "--checked", "Eight of ten.")
        self.check_recount("leaves a tie", "again", "Eight of ten")
        (self.s.meta / "clean.json").unlink()
        self.command("main-result", self.s.name, "Yes", "The soil helped.", "--from", "BRIEF.md")
        before = self.far()["steps"][2]["state"]
        self.recount(main, 500)
        self.check_recount("The soil helped", before, "Eight of ten")
        self.assertNotIn("recount", self.row()["sentence"])  # one main, and the pinned source is a different file

    def test_recount_pilot_finding_beside_main_result(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        pilot = self.far_job("pilot", answer="Three of four.")
        self.far_job("main", answer="Yes. Water helped.")
        self.record(self.s, 3, findings=[dict(text="Three of four.", basis=f"results/{pilot['id']}/answer.json")])
        self.recount(pilot, 400)
        self.check_recount("Water helped", "done", "Three of four")

    def test_recounted_main_cannot_overturn_a_pilot(self):
        page, old, new = self.two_results()
        (self.s.meta / "words").mkdir()
        for job, answer in ((old, "yes"), (new, "no")):
            words = dict(question="Did water help?", answer=answer, why="We counted sprouts.", next="Repeat it.",
                         bars=[dict(label="trays", count=1, of=2)])
            trio.write_json(self.s.meta / "words" / (job["id"] + ".json"), dict(words=words, by="gpt", check="gemini"))
        self.record(self.s, 3, answer="No. It did not.", answer_test=new["id"])
        self.assertIn("opposite", page.research()["results"][1]["update"]["text"])
        self.recount(new, 350)
        current, pilot = page.research()["results"]
        self.assertTrue(current["update"]["recount"])
        self.assertNotIn("update", pilot)

    def test_links_follow_only_the_current_answer(self):
        page, old, new = self.two_results(same=False)
        for n, (answer, test, link) in enumerate([
                ("Can't tell yet.", new, False), ("No. They grew slower.", new, True),
                ("Yes. They grew.", old, False)], 3):
            with self.subTest(answer=answer):
                self.record(self.s, n, answer=answer, answer_test=test["id"])
                self.assertEqual(page.research()["results"][1].get("update", {}).get("test"), new["id"] if link else None)

    def test_same_question_alone_does_not_replace_a_result(self):
        page, old, new = self.two_results()
        self.record(self.s, 3, answer="Cannot tell yet.", answer_test=new["id"])
        self.assertNotIn("update", page.research()["results"][1])
        self.record(self.s, 4, answer="Yes. They grew.", answer_test=new["id"])
        self.command("main-result", self.s.name, "No", "They grew slowly.", "--from", "BRIEF.md")
        self.assertNotIn("update", page.research()["results"][1])
        self.command("main-result", self.s.name, "Yes", "They grew quickly.", "--from", "results/r2-more/answer.json")
        self.assertEqual(page.research()["results"][1]["update"]["test"], new["id"])

    def test_no_link_when_study_still_shows_earlier_round_answer(self):
        page, old, new = self.two_results(same=False)
        self.record(self.s, 2, [dict(script=new["script"], asks="Does water help?", role="main")],
                    answer="Yes. They grew.", answer_test=old["id"])
        self.record(self.s, 3, findings=[dict(text="The rain stopped.", basis="Other observations.")])
        self.assertEqual(page.current(self.s, page.story, [])["known"]["answer"], "Yes. They grew.")
        self.assertNotIn("update", page.research()["results"][1])

    def test_current_main_follows_an_older_recount(self):
        page, old, new = self.two_results()
        correction = self.recount(old, 200)
        pilot = page.research()["results"][1]
        self.assertEqual(pilot["recount"], correction)
        self.assertEqual(pilot["update"]["test"], new["id"])
        self.assertNotIn("opposite", pilot["update"]["text"])

    def test_count_before_test_finished_cannot_replace_it(self):
        page, old, new = self.two_results()
        self.recount(new, 200)
        main, pilot = page.research()["results"]
        self.assertNotIn("recount", main)
        self.assertNotIn("update", main)
        self.assertEqual(pilot["update"]["test"], new["id"])

    def test_unfinished_recount_does_not_change_the_copy(self):
        page, old, new = self.two_results()
        self.result_file(new, "answer.json", {"answer": "The sprouts grew faster."})
        self.record(self.s, 3, answer="Yes. Water helped.", answer_test=new["id"])
        self.recount(new, 0)
        self.assertNotEqual(self.far()["steps"][2]["state"], "again")
        self.s.end("Finished.")
        copy = page.study_copy()
        self.assertEqual(copy["answer"], "Yes. Water helped.")
        self.assertEqual(copy["tests"][0]["answer"], "The sprouts grew faster.")
        self.assertNotIn("recount", page.research()["results"][0])

    def test_replace_with_finished_test_only_by_explicit_id(self):
        s = self.s
        old = self.job(s)
        other = old | dict(id="r1-other")
        new = old | dict(id="r2-water")
        s.state["jobs"].extend([other, new])
        self.record(s, 2, [dict(script=new["script"], asks="Does water help?")])
        upnext.history(s, new["id"]).touch()
        self.finish(s, new)
        # A later result for the very same script changes nothing on its own.
        self.assertEqual(trio.Study(s.dir).waiting(), [old, other])
        self.assertIn("replaced by " + new["id"], self.command("replace", str(s.dir), old["id"], new["id"]))
        self.assertEqual(trio.Study(s.dir).state["jobs"],
                         [old | dict(status="replaced", replaced_by=new["id"]), other, new])
        self.assertFalse(upnext.read(trio))
        (s.dir / "results" / new["id"] / "answer.json").write_text("{}")
        self.assertRaises(ValueError, s.replace_job, other["id"], new["id"])
        self.assertEqual(trio.Study(s.dir).waiting(), [other])

    def test_results_or_past_approval_protect_a_waiting_test(self):
        s = self.s
        old = self.job(s)
        new = old | dict(id="r2-water")
        s.state["jobs"].append(new)
        self.record(s, 2, [dict(script=new["script"], asks="Does water help?")])
        self.finish(s, new)
        for marker in ("files", "ended", "approval"):
            with self.subTest(marker=marker):
                if marker == "approval":
                    upnext.history(s, old["id"]).touch()
                else:
                    old[marker] = new[marker]
                s.save()
                fresh = trio.Study(s.dir)
                self.assertRaises(ValueError, fresh.replace_job, old["id"], new["id"])
                entry = dict(script=new["script"], replaces=[old["id"]])
                self.assertEqual(fresh.replacements([entry], 3, strict=False), {})
                self.assertEqual(trio.Study(s.dir).state["jobs"], [old, new])
                old.pop(marker, None)

    def test_replaced_tests_keep_the_answer_and_open_questions_in_both_lists(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        page = self.house.for_path(str(s.dir))
        for name in ("sun", "sun-2", "soil", "rain"):
            self.job(s, name).update(status="replaced", replaced_by="r2-more")
        s.state["jobs"].append(dict(id="r2-more", script="jobs/more.sh", commit="abc", status="waiting"))
        self.record(s, 2, [dict(script="jobs/more.sh", asks="Do more grow?")])
        self.finish(s, s.state["jobs"][-1])
        source = s.dir / "results/r1-rain/count.txt"
        source.parent.mkdir()
        source.write_text("Both trays grew.")
        self.command("main-result", s.name, "Yes", "Both trays grew.", "--from", "results/r1-rain/count.txt")
        trio.write_json(s.meta / "asks.json", dict(after=2, read=0, text="Keep r1-sun-2?"))
        fault = dict(id="c1-K1", by="gpt", text="Check depth", place="jobs/soil.sh:3", when="", round=1, **{"pass": 1})
        trio.write_json(s.meta / "clean.json", {"new": [fault], "person": {"c1-K1": {"ask": "Which depth?", "t": 1}}})

        def check(hidden):
            rows = page.research()["replaced"]
            self.assertEqual(len(rows), 4)
            self.assertEqual({r["id"] for r in rows if r.get("folded")}, hidden)
            jobs = self.command("jobs", str(s.dir))
            self.assertIn(f"{len(hidden)} replaced test", jobs)
            self.assertIn("--all", jobs)
            self.assertIn("r2-more", jobs)
            for r in rows:
                self.assertEqual(r["id"] + " replaced by r2-more" in jobs, r["id"] not in hidden)

        check({"r1-sun"})
        mark = page.mark(s)
        s.tell("Yes.", answer=s.question()["id"])
        self.assertNotEqual(mark, page.mark(s))
        self.command("answer", str(s.dir), "c1-K1", "Both.")
        mark = page.mark(s)
        self.command("main-result", s.name, "Yes", "Both trays grew.", "--from", "BRIEF.md")
        self.assertNotEqual(mark, page.mark(s))
        check({"r1-sun", "r1-sun-2", "r1-rain", "r1-soil"})
        all_jobs = self.command("jobs", str(s.dir), "--all")
        self.assertEqual(all_jobs.count("replaced by r2-more"), 4)
        self.assertNotIn("--all", all_jobs)
        self.assertEqual(trio.Study(s.dir).state["jobs"], s.state["jobs"])

    def test_replaced_test_has_no_link_to_an_absent_card(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        page = self.house.for_path(str(self.s.dir))
        old = self.job(self.s)
        new = dict(id="r2-more", script="jobs/more.sh", commit="abc", status="waiting")
        self.s.state["jobs"].append(new)
        self.record(self.s, 2, [dict(script=new["script"], asks="Does water help?", role="main")])
        old.update(status="replaced", replaced_by=new["id"])
        for status in ("waiting", "declined"):
            with self.subTest(status=status):
                new.update(status=status)
                self.s.save()
                path = self.s.meta / "jobs" / (new["id"] + ".json")
                if status == "waiting":
                    trio.write_json(path, {"status": "finished"})
                else:
                    path.unlink()
                replaced, = page.research()["replaced"]
                self.assertEqual(replaced["by"], new["id"])
                self.assertNotIn("update", replaced)

    def test_reading_chart_links_to_the_current_main(self):
        page, old, new = self.two_results()
        rel = self.result_file(old, "chart.json", {"series": [{"points": [{"x": 1, "y": 2}]}]}, trio.BY_AIS)
        trio.write_json(self.s.dir / trio.paper.PAPER, {"charts": [{"file": rel}]})
        chart, = page.research()["paper"]["page"]["charts"]
        self.assertEqual(chart.get("update", {}).get("test"), new["id"])

    def test_checked_recount_links_to_the_corrected_count(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        job = self.job(s)
        self.finish(s, job)
        page = self.house.for_path(str(s.dir))
        correction = self.recount(job, 250)
        (s.dir / "CLAIMS.md").write_text("### First count\n- **Evidence:** Eight of ten in results/r1-water/answer.json")
        claim = dict(text="Eight of ten.", state="idea", evidence=[dict(test=job["id"], says="Eight of ten.")])
        trio.write_json(s.dir / trio.paper.PAPER, dict(claims=[claim]))
        data = page.research()
        old = data["results"][0]
        self.assertEqual(old["answer"], correction)
        self.assertEqual(old["recount"], correction)
        self.assertEqual(data["claims"][0]["update"], old["update"])
        self.assertNotIn("Eight of ten", json.dumps(data["claims"]))
        self.assertNotIn("Eight of ten", json.dumps(data["paper"]["page"]["claims"]))
        self.assertTrue(old["update"]["recount"])
        s.end("Keep it.")
        copy = page.study_copy()
        self.assertIn(correction, copy["answer"])
        self.assertNotIn("The seeds grew faster.", json.dumps(copy))

    def test_paper_only_shows_real_gaps_sources_and_unverified_numbers(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        j = self.job(s)
        self.finish(s, j)
        chart = self.result_file(j, "chart.json", {"series": [{"points": [{"x": "tray", "y": 2}]}]})
        self.result_file(j, "counts.json", dict(live=4, total=20.0))
        page = self.house.for_path(str(s.dir))
        claim = dict(text="Some grew.", state="idea", evidence=[dict(test=j["id"], says="4 out of 20, or 20%."),
                                                                 dict(test=j["id"], says="Only 21.")])
        trio.write_json(s.dir / trio.paper.PAPER, dict(claims=[claim], charts=[dict(file=chart)],
                        gaps=[dict(text=""), dict(text="long " * 41), dict(text="More trays.")]))
        paper = page.paper(s)["page"]
        self.assertEqual([x["text"] for x in paper["gaps"]], ["More trays."])
        self.assertEqual(paper["charts"][0]["chart"]["file"], chart)
        self.assertEqual(page.logbook(s)[0]["drawn"]["file"], chart)
        self.assertEqual([e["lost"] for e in paper["claims"][0]["evidence"]], [[], ["21"]])
        self.assertEqual(trio.paper.old_lost(dict(says="20", sums=[]), "20.0"), [])
        self.assertEqual(trio.paper.lost(dict(says="20%"), "20 seconds"), ["20"])
        words = dict(question="How many grew?", answer="yes", why="Only 21.", next="Compare the trays.",
                     bars=[dict(label="trays", count=21, of=30)])
        (s.meta / "words").mkdir()
        file = s.meta / "words/r1-water.json"
        trio.write_json(file, dict(words=words, by="gpt", check="gpt"))
        self.assertEqual(page.paper(s)["page"]["claims"][0]["evidence"][1]["lost"], ["21"])
        trio.write_json(file, dict(words=words, by="gpt", check="gemini"))
        checked = page.paper(s)["page"]["claims"][0]
        self.assertEqual(checked["evidence"][1]["lost"], [])
        self.assertEqual(checked["evidence"][1]["checked"], "Gemini")
        self.assertEqual(checked["state"], "idea")
        (s.dir / chart).write_text("{}")
        self.assertFalse(page.paper(s)["page"]["charts"][0]["chart"])
        self.assertNotIn("checked", page.paper(s)["page"]["claims"][0]["evidence"][1])

    def test_rejected_repairs_need_another_try(self):
        s = self.s
        ids = ["c1-K1", "c1-K2"]
        faults = [dict(id=k, by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1}) for k in ids]
        run = dict(id=1, ids=ids, mode="alone", start=2, passes=[], t=1, ended=2, waiting=dict.fromkeys(ids, "Old note"))
        pending = {ids[0]: {"retry": {"verdict": "block"}}, ids[1]: {"again": True}}
        trio.write_json(s.meta / "clean.json", {"new": faults, "pending": pending, "runs": [run]})
        page = self.house.for_path(str(s.dir))
        info = page.cleaning(s)
        self.assertEqual((info["waiting"], info["redo"]), (1, 1))
        self.assertIn("1 waiting for a check, 1 to do again", info["last"]["says"])
        self.assertIn("one more try", info["last"]["left"][0]["why"])
        self.assertEqual(self.read()["faults"], dict(open=0, checked=0, pending=1, redo=1, person=0, closed=0))
        self.assertEqual(len(trio.later.waiting(s, trio.clean.read(s.meta))), 2)
        s.cleaning = run
        trio.clean.note(trio, s, "wait", why="No place")
        board = trio.clean.board(trio, s, True)
        self.assertEqual([board["rows"][k]["group"] for k in ids], ["redo", "pending"])
        self.assertEqual((board["run"]["pending"], board["run"]["redo"], board["run"]["done"]), (1, 1, 0))
        self.assertIn("1 to do again", board["run"]["apart"])

    def test_clean_up_counts_all_unanswered_questions(self):
        s = self.s
        ids = ["c1-K1", "c1-K2", "c1-K3", "c1-K4"]
        faults = [dict(id=k, by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1}) for k in ids]
        run = dict(id=1, ids=ids[:1], mode="alone", start=1, passes=[], t=1, ended=2)
        questions = {k: {"ask": "Keep it?", "later": True} for k in ids}
        trio.write_json(s.meta / "clean.json", {"new": faults, "person": questions, "runs": [run], "fixed": {ids[-1]: {"t": 1}}})
        page = self.house.for_path(str(s.dir))
        for n in (3, 2):
            report = page.cleaning(s)["last"]
            self.assertEqual(len(report["person"]), n)
            self.assertIn(f"{n} for you to decide", report["says"])
            self.assertEqual(self.read()["faults"]["person"], n)
            self.assertEqual(self.row()["questions"], n)
            if n == 3:
                trio.clean.decide(trio, s, ids[0], "Keep both.")
        self.assertEqual(report["left"][0]["why"], "Your answer is saved.")
        s.end("Finished.")
        self.assertFalse(page.cleaning(s)["last"]["person"])

    def test_pending_repairs_and_questions_are_separate_from_done(self):
        s = self.s
        ids = [f"c1-K{n}" for n in range(50)]
        faults = [dict(id=k, by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1}) for k in ids]
        trio.write_json(s.meta / "clean.json", {"new": faults, "pending": {k: {} for k in ids[:26]},
                        "person": {k: {"ask": "Keep it?"} for k in ids[26:28]}})
        s.cleaning = dict(id=1, ids=ids, mode="alone", start=50, passes=[])
        with self.hold(s.meta / "lock"):
            trio.clean.note(trio, s, "repair", lead="gpt", ids=ids[28:29])
            row = self.worker("gpt")["now"][0]
            self.assertEqual(row["progress"], dict(done=0, total=50, unit="faults"))
            self.assertIn("26 waiting for a check", row["what"])
            self.assertIn("2 for you to decide", row["what"])

    def test_passed_result_survives_old_file_times_and_preparation(self):
        s = self.s
        job = self.job(s)
        self.finish(s, job)
        path = "results/r1-water/run.json"
        run = s.dir / path
        trio.write_json(run, {"started": "1970-01-01T00:02:00+00:00", "seconds": 30, "exit": 0})
        job["files"][path] = self.house.for_path(str(s.dir)).digest(run)
        job.pop("ended")
        self.record(s, 2, answer="Yes. Sprouts appeared sooner.", answer_test=job["id"])
        prep = dict(id="r3-soil", script="jobs/soil.sh", status="waiting", commit="abc")
        s.state["jobs"].append(prep)
        self.finish(s, prep)
        prep["ended"] = 350
        for role in ("check", "pilot"):
            self.record(s, 3, [{"script": prep["script"], "role": role}])
            self.record(s, 4, passed=False, answer="No. A draft.", answer_test=job["id"])
            os.utime(run)
            row = self.row()
            self.assertEqual((row["answer"], row["sentence"], row["basis"]), ("yes", "Sprouts appeared sooner.", "round"))
            self.assertFalse(any("Does water" in x["text"] for x in self.read()["history"]["items"]))
            self.record(s, 4, findings=[{"text": "No shoots survived.", "basis": "results/r1-water/answer.json"}])
            self.assertEqual(self.row()["sentence"], "No shoots survived.")

    def test_file_time_alone_cannot_validate_an_answer(self):
        s = self.s
        job = self.job(s)
        self.finish(s, job)
        job.pop("ended")
        self.record(s, 2, answer="Yes. Sprouts appeared sooner.", answer_test=job["id"])
        os.utime(s.dir / "results/r1-water/run.json", (100, 100))
        self.assertEqual(self.row()["answer"], "none")
        os.utime(s.dir / "results/r1-water/run.json")
        self.assertEqual(self.row()["answer"], "none")
        self.assertFalse(any("Does water" in x["text"] for x in self.read()["history"]["items"]))

    def test_fresh_questions_and_fault_totals(self):
        s = self.s
        s.pause()
        ids = ["c1-K1", "c1-K2", "c1-K3", "c1-K4"]
        faults = [dict(id=k, by="gpt", text="Missing count", place="", when="", round=1, **{"pass": 1}) for k in ids]
        trio.write_json(s.meta / "clean.json", {"new": faults, "pending": {ids[2]: {}}, "fixed": {ids[3]: {"t": 1}},
                          "person": {k: {"ask": "Which tray " + k + "?", "t": 1} for k in ids[:2] + ids[3:]}})
        self.make("Shoots")
        page = self.house.for_path(str(s.dir))
        def needs():
            return trio.front.needs([page.card(self.house.listed()[0])])
        before = trio.clean.read(s.meta)
        q, other = needs()
        self.assertEqual([q["fault"], other["fault"]], ids[:2])
        self.assertEqual(self.read()["faults"], dict(open=0, checked=1, pending=1, person=2, closed=0))
        action = {"fault": q["fault"], "seen": q["seen"]}
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError):
            page.do(action | {"do": "later-fault"})
            self.assertTrue(needs()[0]["later"])
            with self.assertRaises(ValueError):
                page.do(action | {"do": "answer-fault", "seen": ["Wrong?", 1], "text": "No."})
            page.do(action | {"do": "answer-fault", "text": "Use <both>."})
            with self.assertRaises(ValueError):
                page.do(action | {"do": "answer-fault", "text": "Again."})
            self.assertEqual([n["fault"] for n in needs()], [ids[1]])
            with mock.patch.object(sys, "argv", ["trio.py", "answer", str(s.dir), ids[1], "The second."]):
                trio.main()
            trio.clean.save(trio, s, before)  # a pass that started before the two answers
        self.assertFalse(needs())
        self.assertFalse(s.messages())
        self.assertTrue(s.paused())
        self.assertFalse(upnext.read(trio))
        self.assertEqual(self.read()["faults"], dict(open=2, checked=1, pending=1, person=0, closed=0))
        decision = trio.clean.read(s.meta)["person"][ids[0]]
        self.assertEqual((decision["by"], decision["answer"]), ("person", "Use <both>."))
        self.assertGreater(decision["answered"], 1)
        for word in (q["text"], "Use <both>.", "The second."):
            self.assertIn(word, trio.clean.decisions(s.meta))
        with mock.patch.object(trio.byhand, "offered", return_value=True), \
                mock.patch.object(trio.byhand, "ask", return_value={"ready": True}) as hand:
            for s.phase in ("propose", "repair"):
                s.call("gemini", s.dir, "Task", "ready")
                task = hand.call_args.args[5]
                for word in (q["text"], "Use <both>.", "The second."):
                    self.assertIn(word, task)

    def test_no_old_request_after_read_error_or_answer(self):
        s = self.s
        p = self.house.for_path(str(s.dir))
        s.pause()
        trio.write_json(s.meta / "asks.json", {"after": 0, "read": 0, "text": "Which tray?"})
        card = lambda: p.card(self.house.listed()[0])
        self.assertEqual([n["go"] for n in card()["needs"]], ["say"])
        s.tell("Both.", answer=card()["needs"][0]["question_id"])
        with mock.patch.object(p, "needs", side_effect=ValueError), mock.patch.object(p, "odd"):
            self.assertTrue(card()["unread"])
            self.assertFalse(card()["needs"])
        self.assertFalse(card()["needs"])
        self.assertNotIn("Run 1 round", card()["next"])

    def test_rest_is_explicit_and_switches_are_visible(self):
        s = self.s
        s.pause()
        s.switch("gemini", False)
        self.assertFalse(self.row()["resting"])
        self.assertTrue(self.worker("gemini")["allOff"])
        with mock.patch.object(sys, "argv", ["trio.py", "next", str(s.dir), "Rest until spring.", "--rests"]):
            trio.main()
        self.assertTrue(self.row()["resting"])
        self.assertEqual(self.row()["detail"], "Rest until spring.")
        self.record(s, 1)
        self.assertFalse(self.row()["resting"])

    def test_only_unrecorded_workers_are_unknown(self):
        now = time.time()
        sight = [{"ai": a, "began": now, "by": "helper.py"} for a in ("gpt", "gemini", "claude")]
        run = dict(id="1-1", state="running", began=now - 5, where="trio", what="Count seeds", who=["gpt"])
        trio.write_json(self.s.meta / "clean-now.json", dict(t=now, step="repair", lead="gemini"))
        with self.hold(self.s.meta / "lock"), mock.patch.object(sidework, "entries", return_value=[run]), \
                mock.patch.object(sidework, "unknown", return_value=sight):
            self.assertEqual([x["what"] for x in self.worker("gpt")["now"]], ["Count seeds"])
            self.assertEqual(len(self.worker("gemini")["now"]), 1)
            self.assertEqual(self.worker("claude")["now"][0]["what"], "Unidentified work")

    def test_card_wait_reports_the_actual_obstacle(self):
        self.job(self.s)
        f = self.s.meta / "jobs/r1-water.json"
        with self.hold(f.with_suffix(".lock")), self.hold(self.home / "card/lock", "Seeds"):
            trio.write_json(f, dict(at=time.time(), status="waiting", other=True, why="Another program uses the card."))
            row = self.worker()
            self.assertEqual(row["use"], "Another program uses the card.")
            self.assertFalse(row["now"])
            self.assertEqual(row["then"][0]["state"], "automatic")

    def test_deadline_and_main_test_in_progress(self):
        s = self.s
        job = self.job(s)
        p = self.house.for_path(str(s.dir))
        f = s.meta / "jobs/r1-water.json"
        now = time.time()
        with self.hold(f.with_suffix(".lock")):
            trio.write_json(f, dict(at=now, status="running", deadline=now+120, progress=dict(
                end=now+1000, plan=[now+200, now+500], moved={"from": now+700, "to": now+1000})))
            current = p.current(s, p.view.Story(), [])["known"]
            self.assertIn("is running", current["why"])
            self.assertFalse(current["missing"])
            work, = self.worker()["now"]
            self.assertTrue(work["capped"])
            self.assertEqual(work["until"], now+120)
            self.assertEqual(trio.card_free_at(), now+120)
            self.assertFalse(p.live(s)[0]["moved"])
            trio.write_json(self.home / "plan.json", {"work": {"on": True}})
            trio.write_json(f, dict(at=now, status="running"))
            work, = self.worker()["now"]
            self.assertIsNone(work["progress"])  # an estimate could run ahead of the first measurement
            self.assertEqual(work["until"], now+600)
            self.assertEqual(self.row()["next"], "test running")
            later, = self.worker("gpt")["then"]
            self.assertEqual((later["after"], later["from"]), (work["id"], work["until"]))
        self.assertIsNone(trio.card_free_at())

    def test_beside_counts_before_time_and_unknown_progress(self):
        run = dict(id="1-1", state="running", began=100, where="trio", what="Count seeds", who=["gpt"])
        with mock.patch.object(sidework, "entries", return_value=[run]), mock.patch.object(time, "time", return_value=130):
            progress = lambda: self.worker("gpt")["now"][0]["progress"]
            self.assertIsNone(progress())
            run.update(until=220)
            self.assertEqual(progress(), dict(done=25, total=100, timed=True))
            run.update(done=0, total=4, unit="trays")
            self.assertEqual(progress(), dict(done=0, total=4, unit="trays"))

    def test_every_finish_since_yesterday_evening(self):
        d = sidework.folder(trio)
        start = self.read()["history"]["since"]
        self.assertEqual(time.localtime(start).tm_hour, 20)
        for i in range(8):
            trio.write_json(d / f"{i+1}-1.json", dict(where=str(self.s.dir), who=["pc"], what="Count seeds",
                state="failed" if i == 2 else "done", began=start-10, ended=start+i-1, result="A whole sentence."))
        rows = self.read()["history"]["items"]
        self.assertEqual([x["when"] for x in rows], [start+i for i in reversed(range(7))])
        self.assertIn("failed", rows[-2]["text"])
        self.assertIn("A whole sentence.", rows[0]["text"])

    def test_limits_keep_words_and_both_windows(self):
        text = "Jan 2, 2027, 3pm (Europe/Berlin)"
        self.assertIsInstance(trio.claude_time(text), float)
        trio.save_limits({"gpt": {"tried": time.time(), "failed": False, "rows": [
            dict(name="Week", left=30, resets=text), dict(name="5-hour", left=0, resets=None)]}})
        now = trio.read_json(self.home / "limits.json")["gpt"]
        look = dict(plan=self.house.plan(), limits={"gpt": dict(now=now, reading=False)}, studies=[], work=dict(cost=[]))
        row, = trio.front.left(look, {}, {"gpt": "GPT"})
        self.assertEqual([(x["name"], x["resets"]) for x in row["rows"]], [("Week", text), ("5 hours", None)])
        self.assertTrue(row["rows"][1]["low"])

    def ended_copy(self, limits=(), answer="Yes. No other factor changed it."):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        job = self.job(s)
        self.finish(s, job)
        self.result_file(job, "answer.json", {"answer": "Yes, water helped another group."})
        self.record(s, 2, answer=answer, answer_test=job["id"])
        trio.write_json(s.dir / trio.paper.PAPER, {"limits": list(limits)})
        s.end("Keep it.")
        return self.house.for_path(str(s.dir)).study_copy()

    def test_study_copy_hides_known_keys_and_marks_assignments(self):
        labels = "my_api_key=abc123456 openai_token=tok_987654 db_password=guess123"
        keys = "hf_short12345 sk-1234567890abcdef ghp_1234567890abcdef"
        out = self.ended_copy([labels, keys])
        self.assertEqual(out["open"], [labels, "[key] [key] [key]"])
        (path, spans), = out["marks"]
        self.assertEqual(path, ["open", 0])
        self.assertEqual([labels[a:b] for a, b in spans], labels.split())

    def test_copy_can_remove_each_private_value(self):
        # Check each part of the value. Losing a label or just the first word is not enough.
        private = [
            ("Read /home/testbox/my secret notes/report.txt today.", "testbox secret notes report"),
            ("Read /work/tray (old) private notes/report.txt here.", "tray old private notes report"),
            (r"See C:\Users\TestBox\My Secret Folder\report.txt today.", "TestBox Secret Folder report"),
            ("Read '/work/quiet fields/shaded rows.csv' instead.", "quiet fields shaded rows"),
            (r'Open "D:\green beds\blue rows" now.', "green beds blue rows"),
            (r"Read \\labshare\trays\soil.dat next.", "labshare trays soil"),
            ("Saved in ~/quiet/plot.pdf yesterday.", "quiet plot"),
            ("Read ./local/rows.csv again.", "local rows"),
            ("Check ../private/run.log next.", "private run"),
            ("Read results/trial/answer.json first.", "results trial answer"),
            ("The chart says folder/hidden.", "folder hidden"),
            ("See https://box.invalid/private?id=34 now.", "box invalid private 34"),
            ("Use postgres://worker:rose45@db.invalid:5432/set.", "worker rose45 db set"),
            ("Send to plot+local@box.invalid today.", "plot+local box"),
            ("Mail seed@localhost today.", "seed localhost"),
            ("Served on localhost today.", "localhost"),
            ("Open localhost:8765 now.", "localhost 8765"),
            ("At labhost:8080 today.", "labhost 8080"),
            ("At 192.0.2.34 today.", "192 34"),
            ("At 192.0.2.34:9812/traydata today.", "192 9812 traydata"),
            ("At 2001:db8::14 today.", "db8 14"),
            ("Found fe80::9 here.", "fe80"),
            ("Device 00:1a:2b:3c:4d:5e replied.", "1a 4d"),
            ("Check lab.internal today.", "lab.internal"),
            ("token is: x", "x"),
            ("The password is: rose42.", "rose42"),
            ("api key is: night67", "night67"),
            ("token is - pear70", "pear70"),
            ("Note (key is grass48) here.", "grass48"),
            ("apikey is moss74", "moss74"),
            ("api-key is ice97", "ice97"),
            ("accesskey is tile56", "tile56"),
            ("authkey is sun123", "sun123"),
            ("ssh-key is blue34", "blue34"),
            ("X-API-Key: pink456", "pink456"),
            ("my_token is reed18", "reed18"),
            ("myToken=loam22", "loam22"),
            ("the api key is leaf92", "leaf92"),
            ("api_key is berry32", "berry32"),
            ("token: soil34", "soil34"),
            ("password is moon98, db_password=rain35", "moon98 rain35"),
            ("passphrase = x", "x"),
            ("passwd = pond56", "pond56"),
            ("pwd = x", "x"),
            ("pass: desk38", "desk38"),
            ("PIN is 4829", "4829"),
            ("Passcode was 1976.", "1976"),
            ("username is plot80", "plot80"),
            ("User is bucket32", "bucket32"),
            ("Login: tile920", "tile920"),
            ("login:123-abc", "123 abc"),
            ("Cookie is sess98765", "sess98765"),
            ("The token was light2.", "light2"),
            ("The password was rust21.", "rust21"),
            ('password = "little green basket"', "little green basket"),
            ("passphrase: 'round silver beads'", "round silver beads"),
            ('{"password": "tiny violet arches"}', "tiny violet arches"),
            ('{"api_key": "peach32"}', "peach32"),
            ('export SERVICE_TOKEN="lime54"', "lime54"),
            ("Basic YWNjdDpwYXNz", "YWNjdDpwYXNz"),
            ("Token abc123def456", "abc123def456"),
            ("Bearer twig12345", "twig12345"),
            ("Authorization: Basic YWNjdDpwYXNz", "YWNjdDpwYXNz"),
            ("Authorization: Token clay987", "clay987"),
            ("Authorization: Bearer cloud333", "cloud333"),
            ("Used ASIA1234TEST5678DEMO here.", "ASIA1234TEST5678DEMO"),
            ("Used AKIA9876TEST1234DEMO here.", "AKIA9876TEST1234DEMO"),
            ("Used glpat-trial123456 here.", "trial123456"),
            ("Used SG.1234567890ABCDEF.xyz123 here.", "1234567890ABCDEF xyz123"),
            ("Used xapp-1-T12345678 here.", "T12345678"),
            ("Used github_pat_test78901234 here.", "test78901234"),
            ("Used xoxb-test31415926 here.", "test31415926"),
            ("Used d87u7f66dt99f17h9wsd6fz0a here.", "d87u7f66dt99f17h9wsd6fz0a"),
            ("Private key: -----BEGIN PRIVATE KEY-----\nopaquevalue\n-----END PRIVATE KEY-----", "opaquevalue"),
            ("-----BEGIN PGP PRIVATE KEY BLOCK-----\nseedvalue\n-----END PGP PRIVATE KEY BLOCK-----", "seedvalue"),
            ("-----BEGIN RSA PRIVATE KEY-----\nfieldvalue\n-----END RSA PRIVATE KEY-----", "fieldvalue"),
            ("Saved clip.mp4 today.", "clip"),
            ("Saved audio.mp3 today.", "audio"),
            ("Listen to voice.m4a today.", "voice"),
            ("Read weights.h5 here.", "weights"),
            ("Open archive.7z now.", "archive"),
            ("Extract dump.bz2 here.", "dump"),
            ("Open plot.backup.tar.gz here.", "plot backup tar gz"),
            ("Read sample.001 first.", "sample 001"),
            ("Read local.db3 here.", "local"),
            ("Compile main.c today.", "main"),
            ("Include config.h now.", "config"),
            ("Run analysis.R here.", "analysis"),
            ("Loaded .env today.", ".env"),
            ("Edited .bashrc today.", "bashrc"),
            ("Used .netrc here.", "netrc"),
            ("Read .env.local here.", ".env local"),
            # Ambiguous values stay available for review.
            ("Basic abcdefgh", "abcdefgh"),
            ("Bearer cornflower", "cornflower"),
            ("Bearer: topsecret771", "topsecret771"),
            ("Token amethyst", "amethyst"),
            ("Author: Blue Sky", "Blue Sky"),
            ("The token is marigold today.", "marigold"),
            ("Password=rose token=iris", "rose iris"),
            ("The secret key was indigo yesterday.", "indigo"),
            ("Read 2026.05.dat, 1.2.log and 3.5.mp4.", "2026.05.dat 1.2.log 3.5.mp4"),
            ("Connect to 2001:db8:: now.", "2001:db8::"),
            ("Relative path docs/my hidden folder/plan.md.", "docs hidden folder plan"),
            ("Key: amber", "amber"),
            ("token is violet", "violet"),
            ("Name: willow", "willow"),
            ("Run trial.x here.", "trial"),
            ("Compile x.c.", "x.c"),
            ("Yes.Water helped plants grow.", "Yes.Water"),  # Could be a filename.
            ("Password is pale yellow tulip.", "pale yellow tulip"),
        ]
        safe = trio.byhand.copy_filter(trio, self.s)
        self.assertGreaterEqual(len(private), 60)
        for text, value in private:
            with self.subTest(text=text):
                out = safe(text)
                if "[key]" not in out:
                    self.assertEqual(out, text)
                for a, b in reversed(trio.byhand.copy_places(out)):
                    out = out[:a] + out[b:]
                for part in value.split():
                    self.assertNotIn(part, out)

    def test_copy_keeps_ordinary_words_and_statistics(self):
        ordinary = [
            "The key difference is larger when token count exceeds 100 (n=50, p=0.01).",
            "Odds of 3:1 with k=5, 7/10 right.",
            "Each token is embedded as a vector.",
            "The stop token is predicted early.",
            "The response key is held for 200 ms.",
            "The key is well-defined and stable.",
            "The key is to compare both trays.",
            "A key feature was the second leaf.",
            "Token counts changed very little.",
            "Token count=31 and p=0.1.",
            "The token was split in two.",
            "Key: blue bars show treated trays.",
            "Name: control group grew faster.",
            "User: novice participants performed worse.",
            "Basic measurements were repeated.",
            "Bearer bonds yielded 4% annually.",
            "The benchmark stemmed from three stems.",
            "We scored yes/no questions.",
            "The before/after comparison held.",
            "Plants received water and/or light.",
            "The train/test split was fixed.",
            "The precision/recall curve improved.",
            "We recorded 120 tokens/s.",
            "Concentration rose to 12 mg/L.",
            "Speed stayed near 50 km/h.",
            "We counted ~50 sprouts.",
            "Variation was ~10%.",
            "This took ~2.5 s.",
            "A double-blind-randomized-trial showed no change.",
            "We tested chain-of-thought-prompting.",
            "The result was statistically-significant.",
            "Measured electrocardiographically in all groups.",
            "Some groups, e.g. green trays, grew faster.",
            "The first group, i.e. the control, stayed dry.",
            "Effect was significant (p<0.05).",
            "Effect was significant (p<=0.05, r>=0.70).",
            "The threshold was p=1e-4.",
            "We used lr=3e-4 (p=2.3e-5).",
            "Correlation was r=.82.",
            "The effect was d=-.45.",
            "The effect size was d=+0.45.",
            "The sample size was n=1,000.",
            "Use n=50.  Compare.",
            "Tested n=50-100 per group.",
            "Spread was SD=1.4 and SE=0.2.",
            "Performance reached AUC=0.94.",
            "Errors were MAE=0.12 and RMSE=0.21.",
            "We observed IQR=4.2.",
            "Parameters were mean=4.2 and std=1.5.",
            "We chose alpha=0.05.",
            "Agreement reached kappa=0.82.",
            "Validation gave acc=92%.",
            "Our score was F1=0.88.",
            "The fit reached R2=0.91.",
            "Welch's test gave t(48)=2.31.",
            "We found F(2,47)=5.12.",
            "The test gave chi2(1)=8.40.",
            "Sample [n=50] gave (n=50; p=0.01).",
            "Fit was R²=0.85.",
            "We used α=0.05 and found ρ=0.72.",
            "The score was 3.5/5.",
            "We measured 3.5/5.5.",
            "Use the ratio of hits / attempts.",
            "The ratio was 2.5:1.",
            "The mix was 1:2:3.",
            "We reached pass@1 of 62% and pass@10 of 85%.",
            "F_1 improved while p_value dropped.",
            "Mean 4.2 with CI=[3.8, 4.6].",
            "Latency was 2.5ms with 0.5mg dose.",
            "Does prompt-length affect accuracy?",
            "Results from the sleep_study were clear.",
            "Seeds germinated early.",
            "14.2 +/- 0.8, 70/15/15, 5 mg/kg/day, 2026/05/12, i.i.d., a.m., v2.1, pass@k.",
            "GPT and Gemini. Read /work/seed today and compare n=50.",
        ]
        with mock.patch.object(Path, "home", return_value=self.root / "stem"):
            safe = trio.byhand.copy_filter(trio, self.s)
            self.assertGreaterEqual(len(ordinary), 60)
            for text in ordinary:
                with self.subTest(text=text):
                    self.assertEqual(safe(text), text)

    def test_study_copy_keeps_the_rest_of_a_line_with_a_key(self):
        block = "-----BEGIN PRIVATE KEY-----\nMIIE/abc/def==\n-----END PRIVATE KEY-----"
        text = "In /work/seed tray/a.csv password=clay78 and n=50."
        copy = self.ended_copy(["One tray. " + block + " Two trays.", text])
        self.assertEqual(copy["open"], ["One tray. [key] Two trays.", text])
        (path, spans), = copy["marks"]
        self.assertEqual(path, ["open", 1])
        self.assertEqual([text[a:b] for a, b in spans], ["/work/seed tray/a.csv", "password=clay78"])

    def test_study_copy_marks_addresses_and_hides_only_own_home(self):
        addresses = "2001:db8::1 fe80::1 localhost:8765 labhost:8080 sample@invalid.test"
        home = self.root / "testbox"
        with mock.patch.object(Path, "home", return_value=home):
            out = self.ended_copy([addresses, f"testbox used {home}/results.", "Keep 3/7."])
        self.assertEqual(out["open"], [addresses, "[removed] used [removed]/results.", "Keep 3/7."])
        self.assertNotIn("testbox", json.dumps(out))
        path, spans = out["marks"][0]
        self.assertEqual(path, ["open", 0])
        self.assertEqual([addresses[a:b] for a, b in spans], addresses.split())

    def test_copy_long_unbroken_tokens(self):
        safe = trio.byhand.copy_filter(trio, self.s)
        for word in ("a-" * 500_000, "a.b-c" * 200_000):
            self.assertLessEqual(len(trio.byhand.copy_places(word)), 1)
            self.assertEqual(safe(word), word)

    def test_live_keys_leave_neither_copy(self):
        safe = trio.byhand.copy_filter(trio, self.s)
        for prefix in ("sk_live_", "pk_live_", "whsec_"):
            key = prefix + "test1234567890"
            self.assertEqual(safe(key), "[key]")
            self.assertEqual(trio.byhand.clean(key), "[key]")
            task = "Read jobs/trial.sh with " + key
            (self.s.dir / "BRIEF.md").write_text(task)
            packed, _, _ = trio.byhand.pack(self.s.dir, task)
            self.assertNotIn(key, packed)
            self.assertEqual(packed.count("jobs/trial.sh with [key]"), 2)

    def test_study_copy_excludes_quoted_messages_and_decisions(self):
        quote, decision = "The blue tray needs water.", "My private choice was tray seven."
        self.s.tell("A separate sentence. " + quote)
        trio.write_json(self.s.meta / "clean.json", {"person": {"r1-K1": dict(ask="Which?", by="person", answer=decision)}})
        text = json.dumps(self.ended_copy(["One tray. " + quote, decision]))
        for secret in ("blue tray", "private choice"):
            with self.subTest(secret=secret):
                self.assertNotIn(secret, text)
        self.assertIn("One tray.", text)

    def test_study_copy_preserves_answers_after_short_chat(self):
        for message in ("no", "yes", "another", "Change the plan. Done."):
            self.s.tell(message)
        upnext.step(trio, self.s, "Use shade. Done. Greenbox.")
        self.s.tell("Only indoors.")
        copy = self.ended_copy(["The analysis was done. Only indoors. Use shade.", "Note: Greenbox"])
        self.assertEqual(copy["open"], ["The analysis was done. [removed]. [removed].", "[removed]"])
        self.assertEqual(copy["answer"], "Yes. No other factor changed it.")
        self.assertEqual(copy["tests"][0]["answer"], "Yes, water helped another group.")

    def test_result_copy_hides_step_even_while_busy_or_asking(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        job = self.job(s)
        self.finish(s, job)
        note = "Check the shaded tray before noon."
        upnext.step(trio, s, note + " Call back.")
        self.result_file(job, "answer.json", {"answer": "Three grew. " + note})
        data = self.house.for_path(str(s.dir)).research(s=s)
        for state in ("idle", "busy", "asking", "open"):
            with self.subTest(state=state), mock.patch.object(s, "busy", return_value=state == "busy"), \
                    mock.patch.object(s, "asks", return_value=state == "asking"):
                if state == "open":
                    trio.write_json(s.meta / "open.json", {})
                out = trio.byhand.result_copy(trio, s, data, job["id"])
                self.assertIn("Three grew.", out["answer"])
                self.assertNotIn("shaded tray", out["answer"])

    def test_study_copy_hides_private_ending_note_even_after_reopening(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        note = "Keep the shaded tray for later."
        reason = "The grant ended."
        trio.write_json(s.dir / trio.paper.PAPER, {"limits": ["One crop only. " + note + " " + reason]})
        s.end(reason, note=note)
        page = self.house.for_path(str(s.dir))
        for state in ("ended", "reopened"):
            with self.subTest(state=state):
                if state == "reopened":
                    s.reopen()
                    s.end("Finished again.", note="Other tray.")
                out = page.study_copy()
                self.assertIn("One crop only.", out["open"][0])
                self.assertNotIn("shaded tray", json.dumps(out))
                self.assertNotIn("grant ended", json.dumps(out))

    def test_study_copy_keeps_the_full_topic(self):
        s = self.s = self.make("Seed spacing")
        (s.dir / "BRIEF.md").write_text("## Question\nDoes seed spacing affect growth?")
        out = self.ended_copy(["Seed spacing varied."], "Yes. Seed spacing mattered.")
        self.assertEqual(out["question"], "Does seed spacing affect growth?")
        self.assertEqual(out["answer"], "Yes. Seed spacing mattered.")
        self.assertEqual(out["open"], ["Seed spacing varied."])

    def test_study_copy_uses_the_only_recorded_takeaway(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        self.s.end("Private reason.", learned="Water made no difference.", note="Private note.")
        copy = self.house.for_path(str(self.s.dir)).study_copy()
        self.assertEqual(copy["answer"], "Water made no difference.")
        self.assertNotIn("Private", json.dumps(copy))

    def test_study_copy_does_not_quote_fallback_notes(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        job = self.job(s)
        self.record(s, 1, [dict(script=job["script"], role="main", why="Private explanation.")])
        self.finish(s, job)
        self.result_file(job, "answer.json", {})
        rel = f"results/{job['id']}/summary.md"
        (s.dir / rel).write_text("Verdict: Private summary.")
        page = self.house.for_path(str(s.dir))
        job["files"][rel] = page.digest(s.dir / rel)
        s.save()
        s.end("Finished.")
        self.assertNotIn("Private", json.dumps(page.study_copy()))

    def test_study_copy_keeps_completed_reading_counts_without_replies(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        job = self.job(s)
        self.finish(s, job)
        self.result_file(job, "answer.json", {"answer": "The replies still need reading."})
        job["reading"] = "done"
        reading = trio.readers.compare({"question": "Did water help?", "answers": ["yes", "no"]},
                                       {"gpt": {"private-id": "yes"}, "gemini": {"private-id": "yes"}},
                                       [], 0, trio.NAMES, {}, 2)
        self.result_file(job, "reading.json", reading, trio.BY_AIS)
        s.end("Keep it.")
        copy = self.house.for_path(str(s.dir)).study_copy()
        self.assertNotIn("private-id", json.dumps(copy))
        self.assertNotIn("still need reading", json.dumps(copy))
        self.assertIn('1 "yes"', copy["tests"][0]["answer"])
        self.assertEqual(copy["answer"], copy["tests"][0]["answer"])

    def test_ended_study_copy_only_named_fields(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        page = self.house.for_path(str(s.dir))
        (s.dir / "BRIEF.md").write_text("## Question\nDoes water help? Private background.")
        self.command("ask", s.name, "Does water help?")
        j = self.job(s)
        self.record(s, 1, [dict(script=j["script"], asks="Did they grow?", role="main",
                                what="Compare growth in two trays.", why="Do not copy this note.")])
        self.finish(s, j)
        self.result_file(j, "answer.json", {"answer": "Three grew."})
        self.result_file(j, "progress.json", dict(unit="cases", failed=1, parts=[dict(done=8, total=8)]))
        self.result_file(j, "chart.json", dict(title="Private title", x_label="token=hidden", y_label="api_token is hidden", note="Private note",
                         series=[dict(name="folder/private", points=[dict(x="unlisted", y=3, n=8)])]))
        (s.meta / "words").mkdir()
        words = dict(question="Did water help?", answer="yes", why="Three grew.", next="Private next step.",
                     bars=[dict(label="trays", count=3, of=8)])
        trio.write_json(s.meta / "words/r1-water.json", dict(words=words, by="gpt", check="gemini"))
        self.record(s, 2, answer="Yes. Three grew.", answer_test=j["id"])
        self.command("main-result", s.name, "Yes", "Three grew.", "--from", j["id"], "--open", "Only one season.")
        s.tell("Remember the message")
        trio.write_json(self.home / "private.json", ["unlisted"])
        trio.write_json(s.dir / trio.paper.PAPER, {"limits": ["One crop only.", "GPT checked " + s.name, "Name: hidden"]})
        with self.assertRaises(ValueError):
            page.study_copy()
        s.end("Keep it.", note="private write-up")
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError), mock.patch.object(trio, "write_json", side_effect=AssertionError):
            out = page.study_copy()
        self.assertEqual((out["answer"], out["question"]), ("Yes. Three grew.", "Does water help?"))
        self.assertEqual(set(out), {"question", "answer", "open", "tests", "marks"})
        self.assertEqual(out["open"][:2], ["Only one season.", "One crop only."])
        self.assertEqual(out["open"][2], "GPT checked " + s.name)
        self.assertIn("Name: hidden", out["open"])
        chart = ["tests", 0, "numbers", "charts", 0]
        self.assertEqual([path for path, spans in out["marks"]],
                         [["open", 3], chart + ["x"], chart + ["y"], chart + ["series", 0, "name"]])
        test, = out["tests"]
        self.assertEqual(set(test), {"name", "question", "answer", "numbers", "limits", "date", "checked_by"})
        self.assertEqual((test["name"], test["question"], test["checked_by"]), ("Did they grow?", "Did water help?", "Gemini"))
        self.assertEqual(test["date"], time.strftime("%Y-%m-%d", time.localtime(j["ended"])))
        self.assertEqual(test["numbers"]["count"], dict(done=8, bad=1, unit="cases"))
        self.assertEqual(test["numbers"]["bars"][0]["count"], 3)
        self.assertEqual(test["numbers"]["charts"][0]["series"][0]["points"][0]["y"], 3)
        for secret in (j["id"], "unlisted", "Remember", "private write-up",
                       "Private", "Compare growth", "Do not copy", ".json", "jobs/", "review"):
            self.assertNotIn(secret, json.dumps(out))
        (s.dir / "results" / j["id"] / "answer.json").write_text("{}")
        with self.assertRaises(ValueError):
            page.study_copy()

    def test_ended_study_copy_without_numbers_or_with_changed_source(self):
        self.enterContext(mock.patch.object(trio.Study, "git", return_value=""))
        s = self.s
        page = self.house.for_path(str(s.dir))
        (s.dir / "BRIEF.md").write_text("## Question\nDoes water help?")
        self.command("main-result", s.name, "Unclear", "No measurements.", "--from", "BRIEF.md")
        s.end("Finished.")
        out = page.study_copy()
        self.assertFalse(out["tests"])
        self.assertEqual(out["answer"], "Unclear. No measurements.")
        (s.dir / "BRIEF.md").write_text("Different question.")
        with self.assertRaisesRegex(ValueError, "changed"):
            page.study_copy()

    def test_tables_use_existing_page_key(self):
        # Exercise only the GET handler, with no socket, background services or tools.
        with mock.patch.object(trio, "Server") as server, mock.patch.object(trio.temporary, "sweep"), \
                mock.patch.object(trio.workspaces, "MODES", ()), mock.patch.object(trio.credit_link, "Page"), \
                mock.patch.object(trio.secrets, "token_urlsafe", return_value="page-key"):
            trio.make_server(None)
        handler = server.call_args.args[1]
        request = object.__new__(handler)
        request.path, request.server, request.send = "/tables", server.return_value, mock.Mock()
        request.headers = Message()
        request.headers["Host"] = f"{trio.HOST}:{request.server.server_port}"
        request.path = "/study-copy?study=" + trio.study_id(str(self.s.dir))
        with mock.patch.object(trio.Page, "study_copy", return_value={"answer": "Unclear"}) as copy:
            request.do_GET()
            self.assertEqual(request.send.call_args.args[0], 403)
            copy.assert_not_called()
            request.headers["X-Trio-Key"] = "page-key"
            request.do_GET()
            self.assertEqual(request.send.call_args.args, (200, copy.return_value))
            del request.headers["X-Trio-Key"]
        request.path = "/tables"
        request.do_GET()
        self.assertEqual(request.send.call_args.args[0], 403)
        request.headers["X-Trio-Key"] = "page-key"
        request.do_GET()
        self.assertEqual(request.send.call_args.args, (200, self.read()))

    def test_idle_automatic_order_rest_end_and_reopen(self):
        self.assertEqual([x["who"] for x in self.read()["queue"]], ["card", "gpt", "gemini", "claude"])
        self.assertEqual(self.row()["question"], "Do seeds sprout sooner?")
        self.assertEqual(self.row()["next"], "nothing planned")
        b = self.make("Shoots")
        plan = {"work": {"on": True, "how": "one", "main": str(b.dir)}}
        trio.write_json(self.home / "plan.json", plan)
        self.assertEqual(self.row()["next"], "starts by itself")
        self.assertTrue(self.read()["studies"][1]["main"])
        self.assertEqual(self.worker("gpt")["then"][0]["study"], trio.study_id(str(b.dir)))
        self.s.pause()
        self.assertTrue(self.row()["paused"])
        self.assertEqual(self.row()["next"], "nothing planned")
        self.s.end("Finished.", learned="The seeds sprouted.")
        self.assertTrue(self.row()["ended"])
        self.assertEqual(self.row()["sentence"], "The seeds sprouted.")
        self.s.reopen()
        self.assertTrue(self.row()["paused"])
        self.assertFalse(self.row()["ended"])
        self.assertEqual(self.row()["next"], "nothing planned")

    def test_ticket_precedes_automatic_work_and_a_round_never_queues_itself(self):
        b = self.make("Shoots")
        path = str(self.s.dir)
        trio.write_json(self.home / "plan.json", {"work": {"on": True, "order": [str(b.dir), path]}})
        self.record(self.s, 1, did="We counted the seeds.")
        upnext.step(trio, self.s, "Stale step.")
        with self.hold(self.s.meta / "lock"):
            with self.hold(self.home / "turn/1.wait", path):
                self.assertEqual(self.worker("gpt")["then"][0]["study"], trio.study_id(path))
            with self.hold(self.home / "turn/lock", "Seeds"):
                feed = self.s.meta / "feed.jsonl"
                for msg in ("round 2: proposing", "gpt: working", "gemini: working", "gemini: done"):
                    trio.append(feed, {"who": "trio", "t": time.time(), "text": msg})
                self.assertEqual(self.row()["next"], "round running")
                self.assertEqual(self.worker("gpt")["now"][0]["progress"], dict(done=0, total=7, unit="steps"))
                self.assertFalse(self.worker("gemini")["now"])
                self.assertEqual([x["study"] for x in self.worker("gpt")["then"]], [trio.study_id(str(b.dir))])
                trio.append(feed, {"who": "trio", "t": time.time(), "text": "gpt: done"})
                self.assertTrue(self.worker("trio")["now"])
        self.s.pause()
        self.record(self.s, 2, findings=[{"text": "The seeds stayed dry."}])
        self.assertEqual(self.row()["next"], "nothing planned")
        self.assertEqual(self.row()["sentence"], "The seeds stayed dry.")
        self.assertFalse(self.worker("gpt")["now"])

    def test_decisions_refresh_without_a_new_round(self):
        s = self.s
        trio.write_json(s.meta / "asks.json", {"after": 0, "read": 0, "text": "Which seeds?"})
        self.assertEqual(self.row()["next"], "waits for the person")
        s.tell("Another thought.")
        self.assertEqual(self.row()["next"], "waits for the person")
        s.tell("All of them.", answer=s.question()["id"])
        self.assertEqual(self.row()["next"], "nothing planned")
        self.record(s, 1, passed=False)
        self.assertIn("set aside", self.row()["detail"])
        s.go_on("fix")
        self.assertIn("saved", self.row()["detail"])
        trio.write_json(self.home / "night.json", {"on": True, "studies": [str(s.dir)], "until": time.time() + 7200})
        self.assertEqual(self.worker("claude")["then"][0]["what"], "One more fix")
        s.pause()
        self.assertFalse(self.worker("claude")["then"])

    def test_approval_order_request_changes_decline_and_reversal(self):
        a, b = self.s, self.make("Shoots")
        j, k = self.job(a), self.job(b, "light")
        self.assertEqual(self.row()["next"], "waits for the person")
        for s, job in ((b, k), (a, j)):
            upnext.add(trio, s, job["id"], s.approval(job)["request"])
        self.assertEqual([x["what"] for x in self.worker()["then"]], ["Does light help?", "Does water help?"])
        self.assertEqual(self.worker()["then"][1]["after"], self.worker()["then"][0]["id"])
        self.assertFalse(self.worker()["ask"])
        j["commit"] = "changed"
        a.save()
        self.assertEqual(len(self.worker()["then"]), 1)
        self.assertIn("changed", self.worker()["ask"][0]["wait"])
        a.decline(j["id"])
        self.assertFalse(self.worker()["ask"])
        self.assertEqual(self.row()["next"], "nothing planned")
        (a.meta / ("declined-" + j["id"])).unlink()
        self.assertTrue(self.worker()["ask"])

    def test_auto_test_needs_a_round_and_retry_still_needs_yes(self):
        s = self.s
        job = self.job(s)
        (s.meta / "config.toml").write_text(trio.CONFIG.replace('run = "ask"', 'run = "auto"'))
        self.assertEqual(self.worker()["then"][0]["state"], "planned")
        trio.write_json(self.home / "plan.json", {"work": {"on": True}})
        self.assertEqual(self.worker()["then"][0]["state"], "automatic")
        self.assertEqual(self.worker("gpt")["then"][0]["what"], "Next round")
        page = self.house.for_path(str(s.dir))
        needs = lambda: page.card(self.house.listed()[0])["needs"]
        self.assertFalse(needs())
        trio.write_json(upnext.path(trio), [dict(study=str(s.dir), job=job["id"], request="before")])
        self.assertTrue(needs()[0]["approval"])
        self.assertEqual(self.worker()["ask"][0]["state"], "needs yes")
        trio.write_json(upnext.path(trio), [])
        stop = s.meta / "jobs" / (job["id"] + ".stop")
        trio.write_json(stop, dict(attempt="previous", status="waiting"))
        self.assertTrue(needs()[0]["approval"])
        self.assertEqual(self.worker()["ask"][0]["state"], "needs yes")
        self.assertFalse(self.worker()["then"])
        stop.unlink()
        job["retry"] = "earlier"
        s.save()
        self.assertEqual(self.worker()["ask"][0]["state"], "needs yes")
        self.assertFalse(self.worker()["then"])

    def test_settling_a_result_does_not_queue_another_round(self):
        s = self.s
        job = self.job(s)
        self.finish(s, job, "unclear")
        with self.hold(s.meta / "lock"):
            self.assertEqual(self.row()["next"], "nothing planned")
            self.assertEqual(self.row()["answer"], "can't tell")
            self.assertFalse(self.worker("gpt")["then"])

    def test_clean_up_follows_the_live_worker_even_while_paused(self):
        s = self.s
        s.pause()
        f = s.meta / "clean-now.json"
        note = {"step": "repair", "t": time.time(), "lead": "gpt", "ids": ["a"], "done": 2, "of": 5,
                "run": {"mode": "alone"}}
        trio.write_json(f, note)
        with self.hold(s.meta / "lock"), self.hold(self.home / "side/lock", "Seeds"):
            work, = self.worker("gpt")["now"]
            self.assertEqual((work["study"], work["name"]), (self.row()["id"], "Seeds"))
            self.assertEqual(work["progress"], {"done": 2, "total": 5, "unit": "faults"})
            self.assertEqual(self.row()["next"], "clean-up running")
            self.assertFalse(any(w["then"] for w in self.read()["queue"]))
            for step in ("sortcheck", "recheck"):
                trio.write_json(f, note | {"step": step, "run": {"mode": "check"}, "check": ["claude", "gemini"]})
                self.assertFalse(self.worker("gpt")["now"])
                for who in ("claude", "gemini"):
                    self.assertIn("Checking", self.worker(who)["now"][0]["what"])
            trio.write_json(f, note | {"step": "finish"})
            self.assertTrue(self.worker("trio")["now"])
        self.assertFalse(any(w["now"] or w["then"] for w in self.read()["queue"]))
        self.assertEqual(self.row()["next"], "nothing planned")
        # A later use of the study lock to collect a test must not revive the repair.
        trio.write_json(f, note)
        os.utime(f, (1, 1))
        with self.hold(s.meta / "lock"):
            self.assertFalse(self.worker("gpt")["now"])
            self.assertEqual(self.row()["next"], "nothing planned")

    def test_only_a_live_clean_up_waits_for_a_place(self):
        s = self.s
        s.pause()
        trio.write_json(s.meta / "clean.json", {"pending": {"a": {}}})
        trio.write_json(s.meta / "clean-now.json", {"step": "wait", "why": "Every place is taken", "t": time.time()})
        with self.hold(s.meta / "lock"):
            waiting, = self.worker("trio")["then"]
            self.assertEqual(waiting["state"], "automatic")
            self.assertIn("Every place", waiting["wait"])
            self.assertEqual(self.row()["next"], "starts by itself")
            self.assertFalse(any(w["now"] for w in self.read()["queue"]))
            (s.meta / "STOP").touch()
            self.assertFalse(any(w["then"] for w in self.read()["queue"]))
        self.assertFalse(any(w["then"] for w in self.read()["queue"]))

    def test_clean_up_separates_prepared_repairs_and_drops_finished_checkers(self):
        s = self.s
        ids = ["c1-K1", "c1-K2"]
        faults = [{"id": k, "by": "gpt", "text": "Missing count", "place": "", "when": "", "round": 1, "pass": 1}
                  for k in ids]
        trio.write_json(s.meta / "clean.json", {"new": faults, "pending": {ids[0]: {}}})
        s.cleaning = {"id": 1, "ids": ids, "mode": "alone", "start": len(ids), "passes": []}
        with self.hold(s.meta / "lock"):
            trio.clean.note(trio, s, "sort", lead="gpt", ids=ids[1:])
            row = self.worker("gpt")["now"][0]
            self.assertEqual(row["progress"], {"done": 0, "total": 2, "unit": "faults"})
            self.assertIn("1 waiting for a check", row["what"])
            s.cleaning["mode"] = "check"
            trio.clean.note(trio, s, "recheck", lead="gpt", check=["claude", "gemini"], ids=ids)
            for msg in ({"step": "recheck", "part": "Clean-up", "text": "Checking"},
                        {"text": "claude: working"}, {"text": "gemini: working"}, {"text": "gemini: done"}):
                trio.append(s.meta / "feed.jsonl", {"who": "trio", "t": time.time(), **msg})
            with mock.patch.object(subprocess, "Popen", side_effect=AssertionError), \
                    mock.patch.object(trio, "write_json", side_effect=AssertionError):
                self.assertTrue(self.worker("claude")["now"])
                self.assertFalse(self.worker("gemini")["now"] or self.worker("gpt")["now"])

    def test_declined_while_the_supervisor_is_still_waiting(self):
        j = self.job(self.s)
        f = self.s.meta / "jobs/r1-water.json"
        with self.hold(f.with_suffix(".lock")):
            trio.write_json(f, {"status": "waiting", "at": time.time()})
            self.assertTrue(self.worker()["then"])
            self.s.decline(j["id"])
            self.assertFalse(self.worker()["then"] or self.worker()["ask"])
            self.assertEqual(self.row()["next"], "nothing planned")

    def test_finished_main_study_holds_back_automatic_starts(self):
        b = self.make("Shoots")
        plan = {"work": {"on": True, "how": "one", "main": str(b.dir)}}
        trio.write_json(self.home / "plan.json", plan)
        (b.dir / "BRIEF.md").write_text("## Question\nDo seeds grow?\n## Order of work\n1. Read.")
        trio.write_json(b.dir / "stages.json", [{"step": 1, "name": "Read", "status": "done", "evidence": "BRIEF.md"}])
        self.assertFalse(self.worker("gpt")["then"])
        self.assertEqual(self.row()["next"], "nothing planned")

    def test_a_rest_and_a_limit_are_read_again(self):
        s = self.s
        trio.write_json(self.home / "plan.json", {"work": {"on": True}})
        s.state["rest"] = {"gpt": time.time() + 1800}
        s.save()
        self.assertFalse(self.worker("gpt")["then"])
        s.switch("gpt", True)
        self.assertTrue(self.worker("gpt")["then"])
        self.assertTrue((s.meta / "wake-gpt").exists())
        with self.hold(s.meta / "lock"), self.hold(self.home / "turn/lock", s.name):
            trio.write_json(s.meta / "waits.json", [{"ai": "gpt", "row": "Week", "left": 0, "resets": time.time() + 100}])
            self.assertIn("limit", self.worker("gpt")["then"][0]["wait"])
            (s.meta / "waits.json").unlink()
            self.assertFalse(self.worker("gpt")["then"])
        with self.hold(s.meta / "lock"):
            self.assertNotIn("limit", self.worker("gpt")["then"][0]["wait"])

    def test_running_and_finished_test_cannot_appear_under_next(self):
        s = self.s
        j = self.job(s)
        upnext.add(trio, s, j["id"], s.approval(j)["request"])
        upnext.step(trio, s, "Stale step.")
        f = s.meta / "jobs/r1-water.json"
        s.pause()
        with self.hold(f.with_suffix(".lock")):
            trio.write_json(f, {"status": "waiting", "at": time.time(), "why": "Card in use."})
            self.assertEqual(self.row()["next"], "starts by itself")
            self.assertEqual(self.worker()["then"][0]["wait"], "Card in use.")
            until = time.time() + 600
            for cpu in (False, True):
                trio.write_json(f, {"status": "running", "cpu": cpu, "at": time.time(),
                                    "progress": {"done": 4, "total": 12, "unit": "trays", "end": until}})
                self.assertEqual(self.row()["next"], "test running")
                work, = self.worker("trio" if cpu else "card")["now"]
                self.assertEqual(work["progress"], {"done": 4, "total": 12, "unit": "trays"})
                self.assertEqual(work["until"], until)
                self.assertFalse(self.worker()["then"] or self.worker()["ask"])
            trio.write_json(f, {"status": "finished"})
            self.assertEqual(self.row()["next"], "nothing planned")
        self.assertFalse(self.worker()["now"] or self.worker()["then"] or self.worker()["ask"])
        self.finish(s, j)
        f.unlink()
        self.assertEqual(self.row()["sentence"], "The seeds grew faster.")
        self.assertEqual(self.row()["next"], "nothing planned")
        self.assertNotIn("Does water help?", json.dumps(self.read()))
        upnext.step(trio, s, "Compare the new counts.")
        self.assertEqual(self.row()["detail"], "Compare the new counts.")

    def test_checked_words_round_verdict_recount_and_changed_result(self):
        s = self.s
        j = self.job(s)
        self.finish(s, j)
        words = {"question": "Did water help?", "answer": "yes", "why": "The seeds sprouted earlier.",
                 "next": "Stale advice.", "bars": [{"label": "trays", "count": 1, "of": 2}]}
        (s.meta / "words").mkdir()
        trio.write_json(s.meta / "words/r1-water.json", {"words": words, "by": "gpt", "check": "gemini"})
        self.assertIn("sprouted earlier", self.row()["sentence"])
        self.assertEqual(self.row()["answer"], "none")
        for n, (verdict, want) in enumerate([("Yes.", "yes"), ("No,", "no"), ("Cannot tell.", "can't tell")], 2):
            self.record(s, n, answer=verdict + " Some seeds were dry.", answer_test=j["id"])
            self.assertEqual(self.row()["answer"], want)
            self.assertEqual(self.row()["sentence"], "Some seeds were dry.")
        self.record(s, 5, answer="Yes. Water helped.", answer_test=j["id"])
        trio.write_json(s.meta / "clean.json", {"runs": [{"ended": 600, "passes": [{"recounts": [
            {"changes": True, "plain": "The corrected count leaves a tie."}]}]}]})
        self.assertEqual(self.row()["answer"], "Counted again and changed")
        self.assertIn("corrected", self.row()["sentence"])
        self.record(s, 7, answer="No. There was a tie.", answer_test=j["id"])
        self.assertEqual(self.row()["answer"], "no")
        (s.dir / "results/r1-water/answer.json").write_text("{}")
        self.assertEqual(self.row()["answer"], "none")
        self.assertEqual(self.row()["next"], "waits for the person")

    def test_an_answer_before_the_last_part_needs_no_retry(self):
        s = self.s
        j = self.job(s)
        self.finish(s, j, "failed")
        out = s.dir / "results" / j["id"]
        trio.write_json(out / "progress.json", {"parts": [{"done": 3, "total": 3}, {"done": 0, "total": 1}]})
        for code in (3, 1):
            trio.write_json(out / "run.json", {"exit": code})
            j["files"] = {str(f.relative_to(s.dir)): self.house.for_path(str(s.dir)).digest(f) for f in out.iterdir()}
            s.save()
            row = self.row()
            self.assertEqual(row["answer"], "none")
            if code == 3:
                self.assertTrue(row["sentence"].startswith("The seeds grew faster."))
                self.assertIn("Still missing part 2.", row["sentence"])
                self.assertEqual(row["basis"], "test")
                self.assertEqual(row["next"], "nothing planned")
            else:
                self.assertIn("stopped with an error", row["sentence"])
                self.assertIn("try again", row["detail"])

    def test_own_test_before_reading_even_after_a_later_round(self):
        s = self.s
        j = self.job(s)
        self.finish(s, j)
        article = {"text": "Other seeds grew slowly.", "basis": "https://example.org/article"}
        self.record(s, 2, findings=[article])
        self.assertEqual((self.row()["sentence"], self.row()["basis"]), ("The seeds grew faster.", "test"))
        self.record(s, 2, findings=[{"text": article["text"], "basis": "Three of forty."}])
        self.assertEqual(self.row()["sentence"], "The seeds grew faster.")
        self.record(s, 3, findings=[article, {"text": "Water helped in both trays.", "basis": "results/r1-water/answer.json"}])
        self.assertEqual((self.row()["sentence"], self.row()["basis"]), ("Water helped in both trays.", "round"))
        b = self.make("Shoots")
        self.record(b, 1, findings=[article])
        other = self.read()["studies"][1]
        self.assertEqual((other["answer"], other["basis"], other["sentence"]), ("none", "reading", article["text"]))

    def test_newest_checked_words_win_regardless_of_job_order(self):
        s = self.s
        recent, early = self.job(s), self.job(s, "light")
        self.finish(s, early)
        self.finish(s, recent)
        recent["ended"] = 175
        self.record(s, 2, findings=[{"text": "Other seeds stayed dry.", "basis": "https://example.org/article"}])
        (s.meta / "words").mkdir()
        for job, why in ((recent, "Water helped in both trays."), (early, "Light made little difference.")):
            words = {"question": "Did it help?", "answer": "yes", "why": why, "next": "Compare the trays.",
                     "bars": [{"label": "trays", "count": 1, "of": 2}]}
            trio.write_json(s.meta / "words" / (job["id"] + ".json"), {"words": words, "by": "gpt", "check": "gemini"})
        row = self.row()
        self.assertEqual((row["answer"], row["sentence"], row["basis"]), ("none", "Water helped in both trays.", "test"))

    def test_only_finished_beside_results_belong_to_the_study(self):
        d = sidework.folder(trio)
        def result(n, end, text, state="done", where=str(self.s.dir)):
            trio.write_json(d / f"{n}-1.json", {"where": where, "who": ["pc"], "what": "Count seeds", "state": state,
                                                 "began": n, "ended": end, "result": text})
        result(1, 25, "Nine seeds sprouted")
        result(2, 20, "Five seeds sprouted.")
        result(3, 30, "Finished.")
        result(4, 40, "Only one seed…")
        result(5, 50, "All the seeds sprouted.", "failed")
        result(6, 60, "A different count.", where="trio")
        result(7, 70, "They grew. But only for a day.")
        for n in range(10, 10 + sidework.KEPT):
            result(n, n + 1, "Other work.", where="studio")
        row = self.row()
        self.assertEqual((row["answer"], row["sentence"], row["basis"]), ("none", "Nine seeds sprouted.", "beside"))
        self.assertFalse(any(w["other"] for w in self.read()["queue"]))
        page = self.house.for_path(str(self.s.dir))
        with mock.patch.object(page.limits, "refresh"):
            found, = page.look(-1)["research"]["known"]["findings"]
        self.assertEqual((found["text"], found["checked"]), ("Nine seeds sprouted.", False))
        j = self.job(self.s)
        self.finish(self.s, j)
        result(8, 200, "Another count.")
        self.assertEqual((self.row()["sentence"], self.row()["basis"]), ("The seeds grew faster.", "test"))
        (self.s.dir / "results/r1-water/answer.json").write_text("{}")
        self.assertEqual(self.row()["basis"], "")

    def test_written_step_and_planned_note_are_not_automatic(self):
        s = self.s
        s.pause()
        self.command("next", str(s.dir), "GPT checks the counts.", "--nothing-planned", "--rests")
        row = self.row()
        self.assertTrue(row["resting"])
        self.assertEqual((row["next"], row["detail"]), ("nothing planned", "GPT checks the counts."))
        upnext.step(trio, s, "Compare the trays.")
        self.assertEqual((self.row()["next"], self.row()["detail"]), ("planned", "Compare the trays."))
        self.assertFalse(any(w["then"] for w in self.read()["queue"]))
        trio.write_json(s.meta / "open.json", {})
        self.assertEqual(self.row()["next"], "nothing planned")
        (s.meta / "open.json").unlink()
        self.record(s, 1)
        self.assertEqual(self.row()["next"], "nothing planned")
        key = self.cli("add", "gpt", "Check soil", "--study", "Seeds")
        self.assertEqual((self.row()["next"], self.row()["detail"]), ("planned", "Check soil"))
        self.cli("remove", key)
        self.assertEqual(self.row()["next"], "nothing planned")

    def test_only_the_newest_account_and_only_unchanged_evidence(self):
        s = self.s
        job = self.job(s)
        self.finish(s, job)
        self.record(s, 2, answer="Yes. The seeds grew faster.", answer_test=job["id"])
        self.assertEqual(self.row()["answer"], "yes")
        # Repeated polling never loads the result bytes again just to recheck the hash.
        with mock.patch.object(Path, "read_bytes", side_effect=AssertionError):
            self.assertEqual(self.row()["answer"], "yes")
        # A newer finding about the same measurement replaces the earlier verdict.
        self.record(s, 3, findings=[{"text": "The results depend on soil type.", "basis": "results/r1-water/answer.json"}])
        self.assertEqual(self.row()["answer"], "none")
        self.assertEqual(self.row()["sentence"], "The results depend on soil type.")
        (s.meta / "rounds/003.json").write_text("{")
        self.assertEqual(self.row()["answer"], "none")
        self.assertNotIn("soil type", self.row()["sentence"])

    def test_no_pilot_as_answer_no_clipped_sentences_no_actions(self):
        j = self.job(self.s, role="pilot")
        self.finish(self.s, j)
        self.record(self.s, 2, answer="Yes. A pilot is enough.", answer_test=j["id"],
                    findings=[{"text": "Long " * 90}], did="We counted the seeds.")
        with mock.patch.object(subprocess, "Popen", side_effect=AssertionError), mock.patch.object(trio, "write_json", side_effect=AssertionError):
            self.assertEqual(self.row()["answer"], "none")
            self.assertEqual(self.row()["sentence"], "We counted the seeds.")
        self.assertEqual(json.loads(self.cli("list")), self.read())

    def test_missing_study_and_corruption_do_not_replay_old_rows(self):
        b = self.make("Shoots")
        key = self.cli("add", "gpt", "Check soil", "--study", "Seeds")
        self.job(b)
        self.assertTrue(self.worker()["ask"])
        b.state_file.write_text("{")
        self.s.dir.rename(self.root / "gone")
        got = self.house.tables()
        self.assertTrue(all(x["missing"] for x in got["studies"]))
        self.assertFalse(got["queue"][0]["ask"])
        self.assertEqual(got["queue"][1]["other"][0]["id"], key)
        for bad in ("{", "[{}]", "null", '{"wrong":1}'):
            (self.home / "queue.json").write_text(bad)
            self.assertTrue(any("queue" in x for x in self.house.tables()["warnings"]))
            with self.assertRaises(SystemExit):
                self.cli("add", "card", "New")
            self.assertEqual((self.home / "queue.json").read_text(), bad)

    def test_restart_reorder_after_remove_overdue_plain_text(self):
        a = self.cli("add", "gpt", "<b>Check soil</b>", "--minutes", "7", "--by", "gemini")
        b = self.cli("add", "gpt", "Check light", "--after", a)
        c = self.cli("add", "gpt", "Check water", "--from", "23:00")
        self.cli("add", "gpt", "Read notes", "--needs", "yes")
        self.cli("add", "gpt", "Lost step", "--from", "2000-01-01T10:00")
        self.cli("move", c)
        self.house = trio.Home(None)
        q = self.worker("gpt")
        self.assertEqual([x["id"] for x in q["then"]], [c, a, b])
        self.assertEqual(q["then"][1]["by"], "gemini")
        self.assertEqual(q["then"][1]["what"], "<b>Check soil</b>")
        self.assertEqual(q["then"][2]["after"], a)
        self.assertEqual(q["other"][0]["state"], "overdue")
        self.assertEqual(q["ask"][0]["what"], "Read notes")
        self.assertFalse(upnext.path(trio).exists())
        with self.assertRaises(SystemExit):
            self.cli("move", a, "--after", b)
        self.cli("move", b, "--after", c)
        self.cli("remove", a)
        self.assertEqual([x["id"] for x in self.worker("gpt")["then"]], [c, b])

    def test_two_writers(self):
        def add(i):
            return subprocess.check_output([sys.executable, "-B", str(ROOT / "trio.py"), "queue", "add",
                                            "gemini", f"Check {i}"], text=True, timeout=20).strip()
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            keys = list(pool.map(add, range(2)))
        self.assertEqual(set(keys), {x["id"] for x in self.worker("gemini")["then"]})

    def test_beside_moves_once_even_on_failure(self):
        key = self.cli("add", "gpt", "Check soil", "--study", "Seeds", "--by", "claude")
        self.cli("add", "trio", "Read report", "--after", key)
        cmd = [sys.executable, "-B", str(ROOT / "trio.py"), "beside", "Seeds", "Check soil", "--entry", key,
               "--who", "gpt,pc", "--minutes", "1", "--", sys.executable, "-c",
               "import sys,time; time.sleep(0.7); sys.exit(7)"]
        with subprocess.Popen(cmd) as child:
            for _ in range(100):
                if self.worker("gpt")["now"]:
                    break
                time.sleep(.025)
            work, = self.worker("gpt")["now"]
            self.assertEqual((work["id"], work["by"]), (key, "claude"))
            self.assertFalse(self.worker("gpt")["then"])
            self.assertEqual(child.wait(timeout=10), 7)
        self.house = trio.Home(None)
        self.assertFalse(self.worker("gpt")["now"] or self.worker("gpt")["then"])
        self.assertEqual(self.worker("gpt")["other"][0]["state"], "failed")
        self.assertIn("blocked", [x["state"] for x in self.worker("trio")["other"]])
        with self.assertRaises(ValueError):
            lineup.bind(trio, key, str(self.s.dir), ["gpt"], "7-8")

    def test_done_or_interrupted_beside_never_reappears(self):
        key = self.cli("add", "trio", "Read notes")
        self.assertEqual(sidework.run(trio, "trio", "Read notes", "pc", 1, [sys.executable, "-c", "pass"], entry=key), 0)
        self.assertEqual(self.worker("trio")["other"][0]["state"], "done")
        f = self.home / "beside" / (lineup.read(trio)[0]["run"] + ".json")
        trio.write_json(f, trio.read_json(f) | {"state": "running"})
        self.assertEqual(self.worker("trio")["other"][0]["state"], "failed")
        self.assertFalse(self.worker("trio")["now"] or self.worker("trio")["then"])

    def test_beside_starts_during_a_read(self):
        key = self.cli("add", "gpt", "Read notes")
        d = sidework.folder(trio)
        run = "123-4"
        def between(*args, **kwargs):
            lineup.bind(trio, key, "trio", ["gpt"], run)
            trio.write_json(d / f"{run}.json", {"state": "running", "where": "trio", "who": ["gpt"],
                                               "what": "Read notes", "began": time.time(), "done": 2, "total": 3})
            return []
        with self.hold(d / f"{run}.lock"), mock.patch.object(sidework, "entries", side_effect=between):
            got = self.worker("gpt")
            self.assertEqual([x["id"] for x in got["now"]], [key])
            self.assertFalse(got["then"])
            self.assertEqual(got["now"][0]["progress"]["done"], 2)

    def test_method_decisions_stay_with_ais_and_person_override_goes_first(self):
        s = self.s
        c = trio.clean
        rows = [{"id": f"r1-K{i}", "state": "open", "text": f"Fault {i}", "full": "", "place": "", "when": "", "round": 1} for i in range(1, 7)]
        sorted_ = [
            {"id": "r1-K1", "is": "person", "topic": "method", "ask": "Which cutoff?", "recommend": "Use 0.5.", "why": "Threshold"},
            {"id": "r1-K2", "is": "person", "topic": "question", "ask": "Widen the question?", "recommend": "Keep it narrow.", "why": "Changes scope"},
            {"id": "r1-K3", "is": "decide", "decision": "Count unclear replies as failures.", "why": "Avoids overstating accuracy."},
            {"id": "r1-K4", "is": "decide", "decision": "Drop unclear replies.", "why": "Simpler count."},
            {"id": "r1-K5", "is": "decide", "decision": "Require two matching runs.", "why": "Asks more of the evidence."},
            {"id": "r1-K6", "is": "person", "ask": "How to count ties?", "recommend": "Split ties.", "why": "Count rule"},
        ]
        checked = [
            {"id": "r1-K1", "right": True, "weight": "conclusion", "why": "ok"},
            {"id": "r1-K2", "right": True, "weight": "conclusion", "why": "changes the study question"},
            {"id": "r1-K3", "right": True, "weight": "conclusion", "why": "agreed"},
            {"id": "r1-K4", "right": False, "weight": "conclusion", "decision": "Keep unclear replies in the denominator.", "why": "Stricter evidence.", "stricter": "second"},
            {"id": "r1-K5", "right": False, "weight": "conclusion", "decision": "Allow one run.", "why": "Faster.", "stricter": "first"},
            {"id": "r1-K6", "right": False, "weight": "conclusion", "decision": "Count ties as failures.", "why": "Stricter.", "stricter": "second"},
        ]
        gone, person, decided, matters = c.resolve(rows, sorted_, checked, "claude", "gpt", 100.0)
        # Only r1-K2 (valid topic + recommendation) goes to person; r1-K1 (invalid topic) never goes to person
        self.assertEqual(list(person), ["r1-K2"])
        self.assertEqual(person["r1-K2"]["recommend"], "Keep it narrow.")
        self.assertIn("r1-K1", matters)
        # r1-K3 agreed; r1-K4 took stricter second (gpt); r1-K5 took stricter first (claude); r1-K6 caught by checker
        self.assertEqual(decided["r1-K3"]["decision"], "Count unclear replies as failures.")
        self.assertEqual((decided["r1-K4"]["decision"], decided["r1-K4"]["by"]), ("Keep unclear replies in the denominator.", "gpt"))
        self.assertEqual((decided["r1-K5"]["decision"], decided["r1-K5"]["by"]), ("Require two matching runs.", "claude"))
        self.assertEqual(decided["r1-K6"]["decision"], "Count ties as failures.")

        # Write decisions and person question into clean.json and verify logbook, decisions prompt, needs, and override
        faults = [dict(id=r["id"], by="gpt", text=r["text"], place="", when="", round=1, **{"pass": 1}) for r in rows]
        for i, d in decided.items():
            d["about"] = f"Method question for {i}"
        trio.write_json(s.meta / "clean.json", {"new": faults, "person": person, "decided": decided})
        page = self.house.for_path(str(s.dir))
        # Person question carries recommendation in needs and front.research
        self.make("Other")
        card = page.card(self.house.listed()[0])
        q_need = next(n for n in card["needs"] if n.get("fault") == "r1-K2")
        self.assertEqual(q_need["recommend"], "Keep it narrow.")
        home = trio.front.research({"studies": [card], "work": trio.work() | {"line": []}}, trio.NAMES)
        self.assertEqual(next(n for n in home["needs"] if n.get("fault") == "r1-K2")["recommend"], "Keep it narrow.")
        # AI decisions appear in clean.decisions() explicitly as AI decisions, never as the person's words
        prompt = c.decisions(s.meta)
        self.assertIn("Method decisions made by the AIs", prompt)
        self.assertNotIn("The person's decisions", prompt)
        self.assertIn("Require two matching runs.", prompt)
        # AI decisions stand in the logbook as decided by the AIs, changeable by the person
        book = page.logbook(s)
        entry = next(x for x in book if x.get("fault") == "r1-K5")
        self.assertEqual((entry["state"], entry["by"], entry["can_change"]), ("Decided by the AIs", "ai", True))
        self.assertIn("stricter decision counted", entry["means"])
        # Person changes the decision in the logbook -> person's answer goes first
        page.do({"do": "override-decision", "fault": "r1-K5", "seen": entry["seen"], "text": "One run is enough for the pilot."})
        prompt2 = c.decisions(s.meta)
        self.assertIn("The person's decisions", prompt2)
        self.assertIn("One run is enough for the pilot.", prompt2)
        self.assertNotIn("Require two matching runs.", prompt2)
        book2 = page.logbook(s)
        changed = next(x for x in book2 if x.get("fault") == "r1-K5")
        self.assertEqual((changed["state"], changed["by"], changed["result"]), ("Changed by you", "person", "One run is enough for the pilot."))
        self.assertIn("Your answer goes first", changed["means"])

    def test_set_aside_round_suppressed_while_followup_under_way(self):
        s = self.s
        self.house.limits.refresh = lambda *a: None
        self.record(s, 1, passed=False, audits=[{"gpt": {"verdict": "block", "blocking": ["Count is off."]}}])
        s.state["round"] = 1
        s.save()
        page = self.house.for_path(str(s.dir))

        def has_goon():
            with mock.patch.object(self.house, "read_memory", return_value={"use": "Quiet."}):
                h_front = self.house.front({})
                h_look = self.house.look()
                p_look = page.look(-1)
            return (any(n["go"] == "goon" for n in h_front["needs"]),
                    any(n["go"] == "goon" for n in h_look["needs"]),
                    any(n["go"] == "goon" for n in p_look["needs"]),
                    bool(p_look["goon"] and p_look["goon"]["can"]))

        # Without a follow-up, the request stays everywhere
        self.assertEqual(has_goon(), (True, True, True, True))

        # 1) Work beside the rounds running -> suppressed on Home, Research, counts, while study page keeps choice
        d = sidework.folder(trio)
        trio.write_json(d / "10-1.json", {"id": "10-1", "where": str(s.dir), "what": "Recount trays", "who": ["gpt"],
                                          "now": ["gpt"], "doing": "", "began": time.time(), "until": time.time() + 600,
                                          "state": "running", "pid": 1, "ended": None, "result": ""})
        with self.hold(d / "10-1.lock"):
            self.assertEqual(has_goon(), (False, False, False, True))
        # Once that follow-up failed/stopped (lock released -> failed), the request comes back
        self.assertEqual(has_goon(), (True, True, True, True))
        trio.write_json(d / "10-1.json", {"id": "10-1", "where": str(s.dir), "what": "Recount trays", "who": ["gpt"],
                                          "began": time.time() - 60, "until": time.time(), "state": "stopped",
                                          "pid": 1, "ended": time.time() - 10, "result": "Stopped before the end."})
        self.assertEqual(has_goon(), (True, True, True, True))

        # 2) Next round begun (open.json for round 2) -> suppressed
        trio.write_json(s.meta / "open.json", {"n": 2, "at": "work", "lead": "claude", "ref": "abc"})
        self.assertEqual(has_goon()[:3], (False, False, False))
        (s.meta / "open.json").unlink()
        self.assertEqual(has_goon()[:3], (True, True, True))

        # 3) Next round ordered (held ticket in turn/*.wait) -> suppressed
        with self.hold(self.home / "turn" / "0.wait", str(s.dir)):
            self.assertEqual(has_goon(), (False, False, False, True))
        self.assertEqual(has_goon()[:3], (True, True, True))

        # 4) Planned note that starts by itself -> suppressed; plain planned note -> stays
        plain_id = self.command("planned", "add", "--who", "gpt", "--where", "Seeds", "Manual check")
        self.assertEqual(has_goon()[:3], (True, True, True))
        self.command("planned", "drop", plain_id)
        auto_id = self.command("planned", "add", "--who", "gpt", "--where", "Seeds", "Auto check", "--by-itself")
        self.assertEqual(has_goon(), (False, False, False, True))
        # A planned note with --by-itself blocked by a failed predecessor does not count as under way
        self.command("planned", "drop", auto_id)
        trio.write_json(self.home / "queue.json", [
            {"id": "aaaaaaaaaaaa", "by": "person", "run": "10-1"},
            {"id": "bbbbbbbbbbbb", "who": "gpt", "what": "After failed", "by": "person",
             "study": trio.study_id(str(s.dir)), "minutes": 10, "from": None, "needs": "no",
             "after": "aaaaaaaaaaaa", "when": "", "follows": "", "by_itself": True, "added": time.time()}
        ])
        self.assertEqual(has_goon()[:3], (True, True, True))

    def test_beside_per_worker_now_waiting_and_round_workers_only(self):
        s = self.s
        d = sidework.folder(trio)
        trio.write_json(d / "20-1.json", {
            "id": "20-1", "where": str(s.dir),
            "what": "Gemini repairs 7 faults, then GPT checks them.",
            "short": "Repair and check 7 faults",
            "who": ["gemini", "gpt"], "now": ["gemini"], "doing": "Repairs 7 faults",
            "began": time.time() - 30, "until": time.time() + 600,
            "state": "running", "pid": 1, "ended": None, "result": ""
        })
        with self.hold(d / "20-1.lock"):
            home = trio.tables.home(trio, self.house)
            by_home = {w["who"]: w for w in home["now"]}
            self.assertEqual([x["what"] for x in by_home["gemini"]["now"]], ["Repairs 7 faults"])
            self.assertEqual(by_home["gpt"]["now"], [])
            self.assertEqual(by_home["gpt"]["wait"], "Waits for Gemini in Seeds")
            self.assertEqual(home["studies"][0]["beside"], "Gemini repairs 7 faults, then GPT checks them.")
            self.assertEqual(home["studies"][0]["beside_short"], "Repair and check 7 faults")
            # Same in the full queue on Research
            full = self.house.tables()
            by_q = {w["who"]: w for w in full["queue"]}
            self.assertEqual([x["what"] for x in by_q["gemini"]["now"]], ["Repairs 7 faults"])
            self.assertEqual(by_q["gpt"]["now"], [])
            self.assertEqual(by_q["gpt"]["wait"], "Waits for Gemini in Seeds")
            # Step switches to GPT -> Gemini waits for GPT
            sidework.step(trio, "gpt", "Checks 7 repairs", id="20-1")
            home2 = trio.tables.home(trio, self.house)
            by_home2 = {w["who"]: w for w in home2["now"]}
            self.assertEqual([x["what"] for x in by_home2["gpt"]["now"]], ["Checks 7 repairs"])
            self.assertEqual(by_home2["gemini"]["now"], [])
            self.assertEqual(by_home2["gemini"]["wait"], "Waits for GPT in Seeds")
        # In a running round, only the AIs working right now have a line of work
        now = time.time()
        with self.hold(s.meta / "lock"), self.hold(self.home / "turn/lock", s.name):
            trio.append(s.meta / "feed.jsonl", {"who": "trio", "t": now, "text": 'round 1: claude leads "Count trays"'})
            trio.append(s.meta / "feed.jsonl", {"who": "trio", "t": now, "text": "claude: working"})
            by_round = {w["who"]: w for w in trio.tables.home(trio, self.house)["now"]}
            self.assertEqual(len(by_round["claude"]["now"]), 1)
            self.assertEqual(by_round["gpt"]["now"], [])
            self.assertEqual(by_round["gemini"]["now"], [])

    def test_next_short_passed_to_home_and_full_kept_for_research(self):
        upnext.step(trio, self.s, "Gemini checks the soil logs. Then GPT verifies counts.", short="Check soil logs")
        home = trio.tables.home(trio, self.house)
        self.assertEqual(home["studies"][0]["short"], "Check soil logs")
        self.assertEqual(home["studies"][0]["detail"], "Gemini checks the soil logs. Then GPT verifies counts.")
        research = self.house.tables()
        self.assertEqual(research["studies"][0]["detail"], "Gemini checks the soil logs. Then GPT verifies counts.")


    def test_solo_sort_defers_missing_or_invalid_rows_and_checks_the_old_question(self):
        s = self.s
        s.pause()
        s.set_option("alone", True)
        s.git = lambda *a, **k: ""
        s.line = mock.Mock()
        key = "c1-K1"
        fault = dict(id=key, by="gpt", text="Missing count", place="", when="", round=0, **{"pass": 1})
        question = {"ask": "Keep unclear replies?", "why": "method", "t": 1}
        trio.write_json(s.meta / "clean.json", {"new": [fault], "sorted": {key: {}}, "person": {key: question}})
        ask = self.enterContext(mock.patch.object(trio.clean, "ask"))
        self.enterContext(mock.patch.object(trio, "readings", return_value={}))
        self.enterContext(mock.patch.object(trio, "say"))
        self.enterContext(mock.patch.object(trio.later, "gpt", return_value=True))
        self.enterContext(mock.patch.object(trio.later, "checker", return_value=None))
        self.enterContext(mock.patch.object(trio.clean, "place"))
        bad = {"id": key, "is": "person", "topic": "money", "ask": "Pay for a test?"}
        good = {"id": key, "is": "decide", "decision": "Keep unclear replies.", "why": "Avoid bias."}
        ask.side_effect = [({"faults": rows}, None) for rows in ([], [bad], [good])]
        for n in (1, 2, 2):
            trio.later.go(trio, s, 0, False, 0, False)
            self.assertEqual(ask.call_count, n)
            self.assertEqual(trio.clean.read(s.meta)["person"][key], question)
        row = trio.clean.board(trio, s, False)["rows"][key]
        self.assertIn("twice", row["says"])
        self.assertTrue(row["retry"])
        s.want([key], "retry")
        trio.later.go(trio, s, 0, False, 0, False)
        data = trio.clean.read(s.meta)
        self.assertNotIn(key, data["person"])
        self.assertIn("decide", data["pending"][key])
        self.assertEqual(len(trio.later.waiting(s, data)), 1)

    def test_retry_cannot_be_lost_to_clean_up(self):
        s = self.s
        key = "c1-K1"
        fault = dict(id=key, by="gpt", text="Missing count", place="", when="", round=0, **{"pass": 1})
        trio.write_json(s.meta / "clean.json", {"new": [fault], "sort_tries": {key: 2}, "left_by_gpt": {key: "Old failure."}})
        page = self.house.for_path(str(s.dir))
        action = dict(do="faults", to="retry", ids=[key])
        for lock in (s.meta / "lock", self.home / "repairs.lock"):
            with self.hold(lock):
                self.assertRaises(ValueError, page.do, action)
                self.assertFalse(trio.clean.board(trio, s, s.busy())["rows"][key].get("retry"))
        self.assertTrue(trio.clean.why_not(trio, s))
        self.assertTrue(trio.clean.board(trio, s, False)["rows"][key]["retry"])
        page.do(action)
        self.assertNotIn(key, trio.clean.read(s.meta)["left_by_gpt"])
        self.assertFalse(trio.clean.why_not(trio, s))

    def test_blocked_auto_followup_after_ended_or_moved_study_shows_goon(self):
        s = self.s
        other = self.make("Shoots")
        self.house.limits.refresh = lambda *a: None
        self.record(s, 1, passed=False)
        pre_id = self.command("queue", "add", "gpt", "Other work", "--study", other.name)
        trio.write_json(self.home / "queue.json", trio.read_json(self.home / "queue.json") + [
            {"id": "cccccccccccc", "who": "gpt", "what": "Auto follow-up", "by": "person",
             "study": trio.study_id(str(s.dir)), "minutes": 10, "from": None, "needs": "no",
             "after": pre_id, "when": "", "follows": "", "by_itself": True, "added": time.time()}
        ])
        page = self.house.for_path(str(s.dir))
        def has_goon():
            with mock.patch.object(self.house, "read_memory", return_value={"use": "Quiet."}):
                h_home = trio.tables.home(trio, self.house)
                h_tables = self.house.tables()
                p_look = page.look(-1)
            row_r = next(r for r in h_tables["studies"] if r["id"] == trio.study_id(str(s.dir)))
            return (any(n["go"] == "goon" for n in h_home["needs"]),
                    row_r["next"] == "waits for the person",
                    any(n["go"] == "goon" for n in p_look["needs"]))
        self.assertEqual(has_goon(), (False, False, False))
        other.end("Done.")
        self.assertEqual(has_goon(), (True, True, True))
        other.reopen()
        other.pause(False)
        self.assertEqual(has_goon(), (False, False, False))
        moved = self.root / "other-moved"
        other.dir.rename(moved)
        self.assertEqual(has_goon(), (True, True, True))

    def test_two_failed_rounds_need_person_even_with_auto_note(self):
        s = self.s
        self.house.limits.refresh = lambda *a: None
        for n in (1, 2):
            self.record(s, n, passed=False)
            f = s.meta / f"rounds/{n:03}.json"
            trio.write_json(f, trio.read_json(f) | {"cut": False})
        self.command("planned", "add", "--who", "gpt", "--where", "Seeds", "Auto follow-up", "--by-itself")
        expected = "Trio stopped after two rounds that did not pass. Choose how to go on."
        home = trio.tables.home(trio, self.house)
        self.assertTrue(any(n["short"] == expected for n in home["needs"]), home["needs"])
        self.assertEqual(home["studies"][0]["next"], "waits for the person")
        self.assertEqual(home["studies"][0]["detail"], expected)
        research = self.house.tables()
        self.assertEqual(research["studies"][0]["next"], "waits for the person")
        self.assertEqual(research["studies"][0]["detail"], expected)

    def test_beside_missing_run_waits_ten_seconds_before_warning(self):
        key = self.cli("add", "gpt", "Read notes")
        lineup.bind(trio, key, "trio", ["gpt"], f"{time.time_ns()}-99999")
        # Link bound just now (< 10s ago) must not warn
        self.assertFalse(any(key in w for w in self.house.tables()["warnings"]))
        # Link older than 10s must warn
        rows = lineup.read(trio)
        rows[0]["bound"] = time.time() - 15
        rows[0]["run"] = "123-4"
        trio.write_json(self.home / "queue.json", rows)
        self.assertTrue(any(f"The work for note {key} could not be found." in w for w in self.house.tables()["warnings"]))


if __name__ == "__main__":
    unittest.main()
