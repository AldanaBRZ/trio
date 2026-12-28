"""Work beside the rounds: its entry begins, counts and ends by itself, and nothing runs unseen."""
import json, os, signal, subprocess, sys, time, unittest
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
        self.begin("trio", "Install", "--who", "pc", "--minutes", "5", "--whole")
        x, = sidework.entries(trio)
        self.assertTrue(sidework.shown(x)["whole"])
        with self.assertRaises(ValueError):
            sidework.stop(trio, x["id"])

    def test_a_killed_program_broke_off(self):
        p = self.begin("Rain", "Check", "--who", "gpt", "--minutes", "5")
        kids = subprocess.run(["pgrep", "-P", str(p.pid)], capture_output=True, text=True).stdout.split()
        p.kill()
        p.wait()
        for k in kids:
            os.killpg(int(k), signal.SIGKILL)
        x, = sidework.entries(trio)
        self.assertEqual(x["state"], "failed")
        self.assertIn("Broke off", x["result"])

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

    def test_what_trio_does_not_know(self):
        trio_py = str(ROOT / "trio.py")
        d = self.proc(p10=(1, ["python3", trio_py, "run", "x"], []), p11=(10, ["bwrap", "codex"], ["TRIO_STEP=gpt", "KEY=secret"]), p12=(11, ["codex"], ["TRIO_STEP=gpt"]),
                      p20=(1, ["python3", "/tmp/forgot.py"], []), p21=(20, ["claude"], ["TRIO_STEP=claude"]),
                      p31=(1, ["codex"], ["TRIO_STEP=gpt"]), p40=(1, ["claude"], []))
        got = sidework.unknown(trio, d)
        self.assertEqual([(x["ai"], x["by"]) for x in got], [("claude", "forgot.py"), ("gpt", "")])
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


if __name__ == "__main__":
    unittest.main()
