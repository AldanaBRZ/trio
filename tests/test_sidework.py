"""Work beside the rounds: its entry begins, counts and ends by itself, and nothing runs unseen."""
import fcntl, json, os, signal, subprocess, sys, time, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import front, sidework, temporary, trio

PY = [sys.executable, "-B"]


class Beside(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(temporary.directory(area="local", tests=True)))
        self.enterContext(mock.patch.dict(os.environ, TRIO_HOME=str(self.root / "home")))
        (self.root / "home").mkdir()
        self.study = self.root / "Rain"
        self.study.mkdir()
        trio.write_json(trio.home() / "studies.json", [{"name": "Rain", "path": str(self.study)}])

    def run_it(self, code, where="Rain", **more):
        return sidework.run(trio, where, "Try ten lists", "gpt", 5, [*PY, "-c", code], **more)

    def begin(self, *args, code="import time; time.sleep(60)"):
        p = subprocess.Popen([*PY, str(ROOT / "trio.py"), "beside", *args, "--", *PY, "-c", code], start_new_session=True, stderr=subprocess.PIPE)
        self.addCleanup(p.stderr.close)
        self.addCleanup(trio.end_group, p, signal.SIGKILL)
        for _ in range(100):
            if any(x["state"] == "running" for x in sidework.entries(trio)):
                return p
            time.sleep(.1)
        self.fail("no entry")

    def test_done_with_count_result_and_file(self):
        rows, said, out = self.root / "rows", self.root / "said", self.root / "result.md"
        self.assertEqual(self.run_it(f"open({str(rows)!r},'w').write('a\\n\\nb\\n'); open({str(said)!r},'w').write('Two of three\\nheld.'); open({str(out)!r},'w').write('All of it')",
                                     total=3, unit="lists", count=rows, result=said, file=out), 0)
        x, = sidework.entries(trio)
        self.assertEqual((x["state"], x["done"], x["result"], x["where"]), ("done", 2, "Two of three held.", str(self.study)))
        shown = sidework.shown(x)
        self.assertEqual(shown["file"], "result.md")
        self.assertNotIn(str(self.root), json.dumps(shown))
        self.assertEqual(sidework.text(trio, x["id"])["text"], "All of it")
        self.assertFalse(list((trio.home() / "beside").glob("*-*.lock")))

    def test_the_command_can_say_its_result(self):
        self.run_it(f"import subprocess; subprocess.run([{sys.executable!r}, '-B', {str(ROOT / 'trio.py')!r}, 'beside-result', 'Nine held.'], check=True)")
        self.assertEqual(sidework.entries(trio)[0]["result"], "Nine held.")
        sidework.note(trio, sidework.entries(trio)[0]["id"], "Eight held.")
        self.assertEqual(sidework.entries(trio)[0]["result"], "Eight held.")
        for bad in ("", "../../x", "1-2"):
            with self.assertRaises(ValueError):
                sidework.note(trio, bad, "x")

    def test_an_error_and_a_missing_command_never_stay_running(self):
        self.assertEqual(self.run_it("raise SystemExit(3)"), 3)
        self.assertEqual(sidework.run(trio, "trio", "Install", "pc", 5, ["/no/such/program"]), 1)
        self.assertEqual([x["state"] for x in sidework.entries(trio)], ["failed", "failed"])

    def test_stop_from_the_page(self):
        p = self.begin("trio", "Check", "--who", "claude", "--minutes", "5")
        x, = sidework.entries(trio)
        sidework.stop(trio, x["id"])
        self.assertEqual(p.wait(20), 130)
        self.assertEqual(sidework.entries(trio)[0]["state"], "stopped")
        with self.assertRaises(ValueError):
            sidework.stop(trio, x["id"])

    def test_an_install_cannot_be_stopped_halfway(self):
        p = self.begin("trio", "Install", "--who", "pc", "--minutes", "5", "--whole", code="import time; time.sleep(2)")
        x, = sidework.entries(trio)
        self.assertTrue(sidework.shown(x)["whole"])
        with self.assertRaises(ValueError):
            sidework.stop(trio, x["id"])
        (sidework.folder(trio) / f"{x['id']}.stop").touch()
        self.assertEqual(p.wait(20), 0)
        self.assertEqual(sidework.entries(trio)[0]["state"], "done")

    def test_a_quick_command_keeps_its_exit_code(self):
        for code in (0, 23) * 4:
            self.assertEqual(sidework.run(trio, "trio", "Check", "pc", 1, ["sh", "-c", f"exit {code}"], whole=code == 23), code)
        self.assertEqual({x["state"] for x in sidework.entries(trio)[::2]}, {"failed"})
        self.assertEqual({x["state"] for x in sidework.entries(trio)[1::2]}, {"done"})

    def test_a_stop_reaches_a_program_with_any_name(self):
        f, code = self.worker()
        name = self.root / "daten-pruefen-Überblick"
        name.write_text(f"#!{sys.executable}\n{code}\n")
        name.chmod(0o755)
        p = self.begin("Rain", "Check", "--who", "pc", "--minutes", "5", code=f"import os; os.execv({str(name)!r}, [{str(name)!r}])")
        self.wait(f.exists)
        sidework.stop(trio, sidework.entries(trio)[0]["id"])
        self.assertEqual(p.wait(20), 130)
        self.assertFalse(self.works(f))

    def test_a_wish_that_comes_too_late_changes_nothing(self):
        p = self.begin("Rain", "Check", "--who", "pc", "--minutes", "5", code="import time; time.sleep(.5); raise SystemExit(23)")
        with open(sidework.folder(trio) / "write.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            time.sleep(2)  # the command has ended, and its runner waits here
            p.send_signal(signal.SIGINT)
            time.sleep(.2)
        self.assertEqual(p.wait(20), 23)
        self.assertEqual(sidework.entries(trio)[0]["state"], "failed")

    def test_an_interrupt_during_the_start_starts_nothing(self):
        f, start = self.root / "ran", subprocess.Popen

        def begin(*a, **k):
            os.kill(os.getpid(), signal.SIGINT)
            return start(*a, **k)
        with mock.patch.object(sidework.subprocess, "Popen", begin):
            self.assertEqual(self.run_it(f"open({str(f)!r}, 'w')"), 130)
        self.assertFalse(f.exists())

    def test_a_stop_before_the_start_starts_nothing(self):
        f, write = self.root / "ran", trio.write_json

        def early(path, data):
            write(path, data)
            Path(path).with_suffix(".stop").touch()
        with mock.patch.object(trio, "write_json", early):
            self.assertEqual(self.run_it(f"open({str(f)!r}, 'w')"), 130)
        self.assertFalse(f.exists())
        self.assertEqual(sidework.entries(trio)[0]["state"], "stopped")

    def wait(self, ready, secs=15):
        end = time.time() + secs
        while not ready():
            self.assertLess(time.time(), end, "too late")
            time.sleep(.05)

    def worker(self, name="ticks"):
        """A program that shows that it works, and where it writes that."""
        f = self.root / name
        return f, f"import time\nwhile True:\n    open({str(f)!r}, 'a').write('x'); time.sleep(.05)"

    def works(self, f):
        n = f.stat().st_size
        time.sleep(.4)
        return f.stat().st_size > n

    def test_a_killed_runner_takes_its_command_along(self):
        f, code = self.worker()
        p = self.begin("Rain", "Check", "--who", "gpt", "--minutes", "5", code=code)
        self.wait(f.exists)
        p.kill()
        p.wait()
        self.wait(lambda: sidework.entries(trio)[0]["state"] == "failed")
        self.assertFalse(self.works(f))
        self.assertIn("Broke off", sidework.entries(trio)[0]["result"])

    def test_an_install_goes_on_without_its_runner(self):
        go = self.root / "go"
        p = self.begin("trio", "Install", "--who", "pc", "--minutes", "5", "--whole", code=f"import os,time\nwhile not os.path.exists({str(go)!r}): time.sleep(.05)")
        p.terminate()
        time.sleep(.6)
        self.assertIsNone(p.poll())
        p.kill()
        p.wait()
        time.sleep(.5)
        self.assertEqual(sidework.entries(trio)[0]["state"], "running")
        go.touch()
        self.wait(lambda: sidework.entries(trio)[0]["state"] == "failed")

    def test_work_that_a_launcher_leaves_behind_still_runs_and_can_be_stopped(self):
        f, code = self.worker()
        p = self.begin("Rain", "Check", "--who", "pc", "--minutes", "5", code=f"import subprocess,sys; subprocess.Popen([sys.executable, '-c', {code!r}], start_new_session=True)")
        self.wait(f.exists)
        time.sleep(.6)
        x, = sidework.entries(trio)
        self.assertEqual(x["state"], "running")
        self.assertTrue(self.works(f))
        sidework.stop(trio, x["id"])
        self.assertEqual(p.wait(20), 130)
        self.assertFalse(self.works(f))

    def test_stop_never_signals_a_stored_number(self):
        d = sidework.folder(trio)
        x = {"id": "5-5", "where": "trio", "what": "x", "who": ["pc"], "began": 1, "until": 2, "state": "running", "pid": 0}
        trio.write_json(d / "5-5.json", x)
        with open(d / "5-5.lock", "w") as lock, mock.patch.object(os, "kill") as kill, mock.patch.object(os, "killpg") as group:
            fcntl.flock(lock, fcntl.LOCK_EX)
            sidework.stop(trio, "5-5")
        self.assertFalse(kill.called or group.called)
        self.assertTrue((d / "5-5.stop").exists())

    def test_a_pipe_holds_nothing_up(self):
        try:
            os.mkfifo(self.root / "rows")
        except OSError as e:
            self.skipTest(f"This disk has no pipes: {e}")
        os.mkfifo(sidework.folder(trio) / "9-9.json")
        os.mkfifo(sidework.folder(trio) / "8-8.lock")
        (sidework.folder(trio) / "7-7.json").mkdir()
        self.assertEqual(self.run_it("pass", count=self.root / "rows", result=self.root / "rows", file=self.root / "rows"), 0)
        self.assertEqual([(x["state"], x["result"]) for x in sidework.entries(trio)], [("done", "Finished.")])
        n = len(os.listdir("/proc/self/fd"))
        sidework.entries(trio)
        self.assertEqual(len(os.listdir("/proc/self/fd")), n)

    def test_a_link_made_later_shows_no_other_file(self):
        (self.root / "other.txt").write_text("private")
        f = self.root / "said.txt"
        self.run_it(f"import os; os.symlink('other.txt', {str(f)!r})", result=f, file=f)
        x, = sidework.entries(trio)
        self.assertEqual((x["result"], sidework.shown(x)["file"]), ("Finished.", ""))
        with mock.patch.object(sidework, "shown", return_value={"file": "said.txt"}), self.assertRaises(ValueError):
            sidework.text(trio, x["id"])
        (self.root / "a").mkdir()
        g = self.root / "a" / "said.txt"
        g.write_text("fine")
        self.run_it(f"import os; os.rename({str(g.parent)!r}, {str(self.root / 'b')!r}); os.symlink('b', {str(g.parent)!r})", file=g)
        with self.assertRaises(ValueError):
            sidework.text(trio, sidework.entries(trio)[0]["id"])

    def test_a_long_history_hides_nothing_that_runs(self):
        self.begin("Rain", "Check", "--who", "gpt", "--minutes", "5")
        live, = sidework.entries(trio)
        for i in range(sidework.KEPT + 20):
            trio.write_json(sidework.folder(trio) / f"{time.time_ns() + 10**12 + i}-1.json", {k: v for k, v in live.items() if k != "id"} | {"state": "done"})
        got = sidework.entries(trio)
        self.assertEqual([x["id"] for x in got if x["state"] == "running"], [live["id"]])
        self.assertEqual(len(got), sidework.KEPT + 1)
        sidework.stop(trio, live["id"])
        self.wait(lambda: sidework.one(trio, live["id"])["state"] == "stopped")

    def test_a_result_said_at_the_last_moment_stays(self):
        p = self.begin("Rain", "Check", "--who", "gpt", "--minutes", "5", code="import time; time.sleep(.5)")
        x, = sidework.entries(trio)
        with open(sidework.folder(trio) / "write.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            time.sleep(1.5)  # the command has ended, and its runner waits here
            trio.write_json(sidework.folder(trio) / f"{x['id']}.json", {k: v for k, v in x.items() if k != "id"} | {"result": "Three held."})
        self.assertEqual(p.wait(20), 0)
        self.assertEqual([(x["state"], x["result"]) for x in sidework.entries(trio)], [("done", "Three held.")])

    def test_keys_of_the_terminal_stay_out(self):
        out = self.root / "env.json"
        code = f"import os,json; json.dump(dict(os.environ), open({str(out)!r}, 'w'))"
        with mock.patch.dict(os.environ, OPENAI_API_KEY="k", HF_TOKEN="k", HTTPS_PROXY="http://a:b@c", CODEX_HOME="/c"):
            sidework.run(trio, "trio", "Check", "pc", 5, [*PY, "-c", code])
            env = json.loads(out.read_text())
            self.assertFalse({"OPENAI_API_KEY", "HF_TOKEN", "HTTPS_PROXY", "CODEX_HOME"} & set(env))
            self.assertTrue(env[sidework.ENTRY] and env["TRIO_HOME"] and env["PATH"])
            sidework.run(trio, "trio", "Check", "gpt", 5, [*PY, "-c", code])
            env = json.loads(out.read_text())
            self.assertFalse({"OPENAI_API_KEY", "HF_TOKEN"} & set(env))
            self.assertEqual((env["CODEX_HOME"], env["HTTPS_PROXY"]), ("/c", "http://a:b@c"))

    def test_bad_input_and_a_damaged_entry(self):
        for where, who, minutes in (("Snow", "gpt", 5), ("Rain", "somebody", 5), ("Rain", "gpt", 0)):
            with self.assertRaises(ValueError):
                sidework.run(trio, where, "x", who, minutes, ["true"])
        self.assertEqual(sidework.entries(trio), [])
        self.run_it("pass")
        (trio.home() / "beside" / "9-9.json").write_text('{"state": "running"')
        self.assertEqual(len(sidework.entries(trio)), 1)

    def test_only_text_that_an_entry_names_can_be_read(self):
        f = self.root / "key.bin"
        f.write_text("x")
        self.run_it("pass", file=f)
        with self.assertRaises(ValueError):
            sidework.text(trio, sidework.entries(trio)[0]["id"])

    def proc(self, **rows):
        d = self.root / "proc"
        for pid, (parent, cmd, env) in rows.items():
            p = d / pid[1:]
            p.mkdir(parents=True)
            (p / "stat").write_text(f"{pid[1:]} (a b) c) S {parent} " + " ".join(["0"] * 17) + " 500 0")
            (p / "cmdline").write_bytes(b"".join(x.encode() + b"\0" for x in cmd))
            (p / "environ").write_bytes(b"".join(x.encode() + b"\0" for x in env))
        (d / "stat").write_text("btime 1000\n")
        return d

    def test_round_and_beside_locks_account_for_their_own_children(self):
        second = self.root / "Other"
        trio.remember(second)
        step = ["TRIO_STEP=gpt"]
        proc = self.proc(p10=(1, ["python", "trio.py", "run", str(self.study)], []),
                         p11=(10, ["helper"], []), p12=(11, ["worker"], step),
                         p20=(1, ["python", "trio.py", "run", str(second)], []), p21=(20, ["worker"], step),
                         p30=(1, ["runner"], []), p31=(30, ["worker"], step),
                         p40=(1, ["python", "unknown.py"], []), p41=(40, ["worker"], step))
        for f, pid in [(self.study/".trio/lock", 10), (second/".trio/lock", 20), (trio.home()/"beside/1-30.lock", 30)]:
            f.parent.mkdir(parents=True)
            lock = self.enterContext(f.open("w"))
            fcntl.flock(lock, fcntl.LOCK_EX)
            lock.write(str(pid))
            lock.flush()
        self.assertEqual([x["by"] for x in sidework.unknown(trio, proc)], ["unknown.py"])

    def test_what_trio_does_not_know(self):
        trio_py = str(ROOT / "trio.py")
        d = self.proc(p10=(1, ["python3", trio_py, "run", "x"], []), p11=(10, ["bwrap", "codex"], ["TRIO_STEP=gpt", "KEY=secret"]), p12=(11, ["codex"], ["TRIO_STEP=gpt"]),
                      p20=(1, ["python3", "/tmp/forgot.py"], []), p21=(20, ["claude"], ["TRIO_STEP=claude"]),
                      p31=(1, ["codex"], ["TRIO_STEP=gpt"]), p40=(1, ["claude"], []))
        got = sidework.unknown(trio, d)
        self.assertEqual([(x["ai"], x["by"]) for x in got], [("claude", "forgot.py"), ("gpt", "")])
        sibling = self.proc(p50=(1, ["python3", str(ROOT / "helper.py")], []), p51=(50, ["codex"], ["TRIO_STEP=gpt"]),
                            p60=(1, ["python3", "trio.py", "beside"], []), p61=(60, ["codex"], ["TRIO_STEP=gpt"]))
        (sibling / "60" / "cwd").symlink_to(ROOT)
        self.assertEqual([x["by"] for x in sidework.unknown(trio, sibling) if x["by"] != "forgot.py" and x["by"]], ["helper.py"])
        self.assertEqual(len(sidework.unknown(trio, sibling)), 3)
        self.assertNotIn("secret", json.dumps(got))
        self.assertGreater(got[0]["began"], 1000)

    def test_every_ai_step_carries_the_mark(self):
        f, seen = self.root / "last.txt", []
        with mock.patch.object(trio, "feed"):
            trio.run_cli("claude", [sys.executable, "-c", "import os,json; print(json.dumps({'type':'result','result':os.environ['TRIO_STEP'],'session_id':'1'}))"],
                         self.root, dict(os.environ), 1, f, lambda _: None, seen.append)
        self.assertEqual(seen[0]["result"], "claude")

    def test_the_top_line_of_a_study_agrees(self):
        trio.init(self.study, None); s = trio.Study(self.study); s.pause()
        with mock.patch.object(trio.Limits, "refresh"):
            look = trio.Page(self.study).look(-1)
        self.assertEqual(look["story"]["now"], "Nothing planned")
        self.assertEqual(sidework.head(look, [])["story"], look["story"])
        self.assertEqual(sidework.head(look, [{"id": "1"}])["story"]["now"], "Working beside the rounds")

    def test_a_paused_study_with_such_work_counts_as_working(self):
        x = {"id": "1-1", "what": "Try ten lists", "who": ["gpt"], "names": "GPT", "began": 1, "until": 99, "late": False, "total": 12, "done": 9, "unit": "lists"}
        s = {"id": "a", "name": "Rain", "color": 1, "paused": True, "working": False, "turn": "", "live": [], "story": None, "needs": [], "now": "Paused", "next": "", "events": [], "beside": [x]}
        look = {"studies": [s], "work": {"how": "turns", "main": None, "on": False}, "idle": "",
                "beside": {"live": [x | {"key": "a", "name": "Rain"}, x | {"key": "trio", "name": "Trio itself"}], "past": [], "unknown": [{"ai": "gpt", "names": "GPT", "by": "x.py", "began": 5}]}}
        got = front.research(look, trio.NAMES, now=50)
        self.assertEqual(got["says"], "1 study working")
        self.assertEqual([r["name"] for r in got["rows"]], ["Rain", "Trio itself", "Something is running that Trio doesn’t know"])
        self.assertEqual(got["rows"][0]["now"], "GPT: Try ten lists · 9 of 12 lists")
        self.assertFalse(got["quiet"] or got["idle"])
        stuck = s | {"working": True, "live": [{"state": "stuck", "done": 1, "total": 4}], "beside": [x, x]}
        row = front.research(look | {"studies": [stuck]}, trio.NAMES, now=50)["rows"][0]
        self.assertTrue(row["active"])
        self.assertIn("Also: Try ten lists · 9 of 12 lists, and 1 more", row["now"])

    def test_now_and_beside_step_and_short_form(self):
        gate = self.root / "gate"
        done = self.root / "done"
        trio_py = str(ROOT / "trio.py")
        code = (
            f"import pathlib, subprocess, sys, time\n"
            f"subprocess.run([sys.executable, '-B', {trio_py!r}, 'beside-step', 'gemini', 'Repairs 7 faults'], check=True)\n"
            f"pathlib.Path({str(gate)!r}).write_text('step1')\n"
            f"while pathlib.Path({str(gate)!r}).read_text() == 'step1': time.sleep(.05)\n"
            f"subprocess.run([sys.executable, '-B', {trio_py!r}, 'beside-step', 'gpt', 'Checks 7 repairs'], check=True)\n"
            f"pathlib.Path({str(done)!r}).write_text('step2')\n"
            f"while pathlib.Path({str(done)!r}).read_text() == 'step2': time.sleep(.05)\n"
        )
        p = self.begin("Rain", "Gemini repairs 7 faults, then GPT checks them.",
                       "--who", "gemini,gpt", "--now", "gemini", "--short", "Repair and check 7 faults",
                       "--minutes", "5", code=code)
        self.wait(gate.exists)
        x, = sidework.entries(trio)
        self.assertEqual((x["now"], x["doing"], x["short"]), (["gemini"], "Repairs 7 faults", "Repair and check 7 faults"))
        gate.write_text("next")
        self.wait(done.exists)
        x, = sidework.entries(trio)
        self.assertEqual((x["now"], x["doing"]), (["gpt"], "Checks 7 repairs"))
        with self.assertRaises(ValueError):
            sidework.step(trio, "claude", "Not in --who", id=x["id"])
        with self.assertRaises(ValueError):
            sidework.step(trio, "gpt", "   ", id=x["id"])
        done.write_text("finish")
        self.assertEqual(p.wait(20), 0)
        with self.assertRaises(ValueError):
            sidework.step(trio, "gpt", "After finish", id=x["id"])
        with self.assertRaises(ValueError):
            sidework.run(trio, "Rain", "Work", "gemini,gpt", 5, ["true"], now="claude")
        with self.assertRaisesRegex(ValueError, "60 characters"):
            sidework.run(trio, "Rain", "Work", "gpt", 5, ["true"], short="x" * 61)


if __name__ == "__main__":
    unittest.main()
