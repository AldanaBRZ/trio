"""Offline regression tests for shared records and decisions made from them."""
import contextlib
import json
import os
from pathlib import Path
import sys
import time
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import temporary
import studio
import trio as T
import view


class Records(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(temporary.directory(area="local", tests=True))
        self.enterContext(mock.patch.dict(os.environ, TRIO_HOME=str(self.root), HOME=str(self.root), GIT_TEMPLATE_DIR=str(self.root / "empty")))
        (self.root / "empty").mkdir()
        self.enterContext(mock.patch.object(T, "say"))
        self.enterContext(mock.patch.object(T.Limits, "read", side_effect=AssertionError("offline")))
        self.enterContext(mock.patch.object(T.Limits, "fetch", side_effect=AssertionError("offline"), create=True))
        self.d = self.root / "study"
        meta = self.d / ".trio"
        meta.mkdir(parents=True)
        (meta / "config.toml").write_text(T.CONFIG)
        (self.d / "BRIEF.md").write_text("First question")
        T.write_json(meta / "state.json", {"round": 0, "led": {}, "rest": {}, "jobs": [], "read": 0})
        self.s = T.Study(self.d)
        self.page = T.Page(self.d)

    def test_installed_files_identify_version(self):
        with mock.patch.object(T, "HERE", self.root), mock.patch.object(T, "PARTS_OF_PAGE", ["part"]):
            part = self.root / "part"
            part.write_text("first")
            first = T.version_label([123000000000])
            self.assertEqual(first["date"], 123)
            self.assertEqual(len(first["number"]), 8)
            self.assertEqual(first["number"], T.version_label([0])["number"])
            part.write_text("second")
            self.assertNotEqual(first["number"], T.version_label([123000000000])["number"])

    def test_read_only_memory(self):
        with mock.patch.object(T, "card_tool", return_value="meter"), mock.patch.object(
                T.subprocess, "run") as meter, mock.patch.object(T, "free_memory", return_value=2) as pc:
            meter.side_effect = [mock.Mock(stdout="200, 30, 1024\n100, 40, 2048"), mock.Mock(stdout="")]
            self.assertEqual(T.memory_report(), {"pc": 2.048, "card": 1024**3 / 1e9, "used": 0.2,
                                                 "use": "Used by another program, 30% busy."})
            self.assertIn("--query-gpu=memory.used,utilization.gpu,memory.free,memory.total", meter.call_args_list[0].args[0])
            pc.assert_called_once_with(seen={}, fresh=True)
            meter.side_effect, pc.return_value = OSError, None
            self.assertEqual(T.memory_report(), {"pc": None, "card": None, "used": None, "use": "Can't be read now"})

    def test_free_and_total_memory_from_one_sample(self):
        for windows in (True, False):
            with self.subTest(windows=windows), mock.patch.object(T.shutil, "which", return_value="shell" if windows else None), \
                    mock.patch.object(Path, "read_text", return_value="MemTotal: 4000000 kB\nMemAvailable: 1000000 kB"), \
                    mock.patch.object(T, "card_tool", return_value="meter"), mock.patch.object(T.subprocess, "run") as meter:
                meter.side_effect = ([mock.Mock(stdout="1000000\n4000000\n")] if windows else []) + [
                    mock.Mock(stdout="200, 30, 0, 2048\n100, 40, 2048, 4096"), mock.Mock(stdout="")]
                result = T.memory_report()
                self.assertEqual((result["pc"], result["pc_total"]), (1.024, 4.096))
                self.assertEqual((result["card"], result["card_total"]), (0, 2 * 1024**3 / 1e9))

    def test_model_lists_from_output_only(self):
        ask = mock.Mock(side_effect=[
            {"data": [{"id": "empty"}, {"id": "old", "hidden": True, "supportedReasoningEfforts": ["high"]}],
             "nextCursor": "next"},
            {"data": [{"id": "listed", "supportedReasoningEfforts": [{"reasoningEffort": "high"}, "low"]}]}])
        with mock.patch.object(T, "codex_server", return_value=contextlib.nullcontext(ask)):
            self.assertEqual(T.models_gpt(None), [{"id": "listed", "efforts": ["low", "high"]}])
            ask.assert_called_with("model/list", {"cursor": "next"})
        output = "  │ \033[32mgemini-one-high\033[0m │\n other-high\n* gemini-one-low\ngemini-one-low"
        self.assertEqual(T.models_gemini(lambda _: output), [{"id": "gemini-one", "efforts": ["low", "high"]}])
        self.assertEqual(T.models_gemini(lambda _: "No models listed"), [])

    def test_copy_only_checked_result_fields(self):
        T.write_json(self.root / "private.json", ["privateword"])
        self.s.tell("please skip this private line")
        chart = view.chart({"title": "privateword", "note": "sample@invalid.test", "x_label": "token=abc",
                            "series": [{"name": "folder/hidden", "points": [{"x": "please skip this private line", "y": 2}]}]})
        chart["file"] = "hidden"
        r = dict(id="hidden", name="How many?", answer="Two.", label="Finished", status="finished",
                 count={"unit": "replies", "done": 3, "bad": 1}, charts=[chart], ok=True,
                 reading="Read by AIs", empty_reading=False, first=True, small=False, explanation="",
                 files=["hidden"], tail="hidden", told="hidden", words={"bars": [
                     {"label": "sk-" + "z" * 24, "count": 2, "of": 3, "from": "hidden"}]})
        data = {"results": [r], "paper": {"page": {"limits": ["Small sample", "privateword"]}}}
        out = T.byhand.result_copy(T, self.s, data, "hidden")
        for secret in ("privateword", "please skip", "zzzz", "tail", "told", "files"):
            self.assertNotIn(secret, json.dumps(out))
        self.assertEqual(json.dumps(out).count("hidden"), 1)  # Only the marked folder name.
        self.assertEqual(out["charts"][0]["note"], "sample@invalid.test")
        self.assertEqual(out["charts"][0]["x"], "token=abc")
        self.assertEqual([path[2:] for path, spans in out["marks"]],
                         [["x"], ["note"], ["series", 0, "name"]])
        self.assertEqual((out["question"], out["answer"], out["read"]), ("How many?", "Two.", True))
        self.assertIn("Small sample", out["limits"])
        self.assertEqual(out["charts"][0]["series"][0]["points"][0]["y"], 2)
        self.assertEqual(out["bars"][0]["of"], 3)
        r["ok"] = False
        self.assertRaises(ValueError, T.byhand.result_copy, T, self.s, data, "hidden")

    def test_unfinished_counts_with_normal_exit(self):
        progress = dict(unit="cases", parts=[dict(name="Second part", done=2, total=3)])
        label, note, answered = view.test_state(True, False, 0, progress, "Yes", {}, None, False)
        self.assertEqual(label, "Not finished")
        self.assertIn("2 of 3", note)
        self.assertFalse(answered)
        path = "results/run/progress.json"
        (self.d / path).parent.mkdir(parents=True)
        T.write_json(self.d / path, progress)
        self.s.state["jobs"] = [dict(id="run", status="finished", ended=10, script="jobs/run.sh",
                                    files={path: self.page.digest(self.d / path)})]
        roles = {"run": dict(state="done", role="main", first=False, small=False)}
        rec = view.told({"answer": "Yes"}) | dict(round=1, began=20, passed=True, rule="full")
        known = T.tables.headline(T, self.page, self.s, roles, [], [rec], [])["known"]
        self.assertFalse(known["answer"])
        self.assertIn("incomplete", known["why"])

    def test_usage_tail(self):
        f = self.root / "usage.jsonl"
        T.note_use(drops={"gpt": 4})
        torn = b'{"path":"\xe2\x82'
        f.write_bytes(f.read_bytes() + torn)
        self.assertEqual(T.usage()[0]["drops"], {"gpt": 4})
        self.assertTrue(f.read_bytes().endswith(torn))
        T.note_use(drops={"gpt": 7})
        self.assertEqual([json.loads(x)["drops"]["gpt"] for x in f.read_bytes().splitlines()], [4, 7])
        self.assertEqual((self.root / "usage.jsonl.damaged").read_bytes(), torn)
        with mock.patch.object(T, "readings", return_value={"gpt": [row(100)]}):
            self.assertIn("usage.jsonl", T.room(["gpt"]))
            self.assertIn("usage.jsonl", T.too_low(["gpt"])[0]["text"])

    def test_torn_messages(self):
        for name, read in (("talk", self.s.conversation), ("messages", self.s.messages)):
            with self.subTest(name=name):
                f = self.s.meta / (name + ".jsonl")
                f.write_bytes(b'{"part":"a","text":"old"}\n{"text":')
                self.assertEqual([m["text"] for m in read()], ["old"])
                self.assertIn(f.name, str(self.page.needs(self.s, False, T.AIS, [], view.Story())))
                T.append(f, {"part": "b", "text": "next"})
                self.assertEqual([m["text"] for m in read()], ["old", "next"])
                self.assertEqual(f.with_suffix(".jsonl.damaged").read_bytes(), b'{"text":')
                self.assertIn(f.name, str(self.page.needs(self.s, False, T.AIS, [], view.Story())))

    def test_other_journals(self):
        for name in ("feed", "library", "night-log", "logbook"):
            with self.subTest(name=name):
                f = (self.root if name in ("library", "night-log") else self.s.meta) / (name + ".jsonl")
                f.write_bytes(b'{"id":"first"}\n{"id":\n')
                T.append(f, {"id": "second"})
                self.assertEqual([json.loads(x)["id"] for x in f.read_bytes().splitlines()], ["first", "second"])
                f.write_bytes(f.read_bytes().rstrip())
                T.append(f, {"id": "third"})
                self.assertEqual(len(f.read_bytes().splitlines()), 3)

    def test_fragment_followed_by_old_writer(self):
        # A writer predating the lock may already have joined its line to the fragment.
        f = self.root / "usage.jsonl"
        f.write_bytes(b'{"t":1}\n{"t":{"t":2}\n{"t":3}\n')
        self.assertEqual([x["t"] for x in T.usage()], [1, 3])
        self.assertIn("usage.jsonl", T.too_low(["gpt"], {"gpt": [row(100)]})[0]["text"])
        f.write_bytes(b'{"t":1}\n{"t":2}\n{"t":3}\n')
        self.assertFalse(T.missing_use())

    def check_locked(self, f, edit):
        # A separate open file description, just as in a second process.
        lock, read, write = f.with_suffix(".lock"), Path.read_text, T.write_text
        seen = []
        def check_read(path, *args, **kw):
            if path == f:
                seen.append(("read", T.locked(lock)))
            return read(path, *args, **kw)
        def check_write(path, *args, **kw):
            if path == f:
                seen.append(("write", T.locked(lock)))
            return write(path, *args, **kw)
        with mock.patch.object(Path, "read_text", check_read), mock.patch.object(T, "write_text", check_write):
            edit()
        self.assertEqual(seen, [("read", True), ("write", True)])

    def test_windows_drive(self):
        mounts = self.root / "self/mountinfo"
        mounts.parent.mkdir()
        target = self.root / "data.json"
        dev = self.root.stat().st_dev
        device = f"{os.major(dev)}:{os.minor(dev)}"
        with mock.patch.multiple(T.memory, PROC=self.root, wsl=lambda: True):
            self.assertFalse(temporary.windows_drive(target))
            for fs, windows in (("9p C: rw,aname=drvfs;path=C:", True), ("drvfs D: rw", True),
                                ("ext4 /dev/test rw", False), ("9p shared rw", False)):
                mounts.write_text(f"1 0 99:99 / /mnt/c rw - drvfs C: rw\n2 1 {device} / /other rw - {fs}\n")
                self.assertEqual(temporary.windows_drive(target), windows)

    def test_windows_replace(self):
        path, replace = self.root / "answer.json", Path.replace
        for write in (studio.write, T.write_json):
            with self.subTest(writer=write):
                path.write_text("{}")
                tried = []
                def busy(tmp, target):
                    self.assertEqual(target.read_text(), "{}")
                    self.assertEqual(json.loads(tmp.read_text()), {"answer": "blue"})
                    tried.append(tmp)
                    if len(tried) < 3:
                        raise PermissionError
                    return replace(tmp, target)
                with mock.patch.object(temporary, "windows_drive", return_value=True), \
                        mock.patch.object(Path, "replace", busy), mock.patch.object(time, "sleep") as sleep:
                    write(path, {"answer": "blue"})
                self.assertEqual((len(set(tried)), sleep.call_count), (1, 2))
                self.assertEqual(T.read_json(path), {"answer": "blue"})
                self.assertFalse(tried[0].exists())

    def test_replace_stops(self):
        path = self.root / "record.json"
        path.write_text("{}")
        for write in (studio.write, T.write_json):
            for windows, error in ((True, PermissionError), (False, PermissionError), (True, FileNotFoundError)):
                with self.subTest(writer=write, windows=windows, error=error):
                    delays = []
                    with mock.patch.object(temporary, "windows_drive", return_value=windows), \
                            mock.patch.object(Path, "replace", side_effect=error) as replace, \
                            mock.patch.object(time, "monotonic", lambda: sum(delays)), mock.patch.object(time, "sleep", delays.append):
                        self.assertRaises(error, write, path, {"new": 1})
                    self.assertEqual(path.read_text(), "{}")
                    if windows and error is PermissionError:
                        self.assertAlmostEqual(sum(delays), 1)
                        self.assertLessEqual(max(delays), .1)
                    else:
                        replace.assert_called_once()
                        self.assertFalse(delays)
                    if write == studio.write:
                        self.assertFalse(list(self.root.glob("*.tmp")))

    def test_option_lock(self):
        self.check_locked(self.s.meta / "config.toml", lambda: self.s.set_option("discuss", False))
        T.Study(self.d).set_option("archive", True)
        self.assertFalse(self.s.option("discuss"))
        self.assertTrue(self.s.option("archive"))

    def test_spend_lock(self):
        f = self.root / "spend.json"
        self.check_locked(f, lambda: T.allow("claude", "Week", [row(9, "Week")]))
        T.allow("gpt", "5-hour", [row(8)])
        self.assertEqual(set(T.read_json(f)), {"claude Week", "gpt 5-hour"})
        self.check_locked(f, lambda: T.forget("claude", "Week"))
        self.assertEqual(list(T.read_json(f)), ["gpt 5-hour"])

    def test_setup_without_templates(self):
        new = self.root / "new"
        T.init(new, None, listed=False)
        self.assertIn(".trio/", (new / ".git/info/exclude").read_text())
        self.assertEqual(T.Study(new).git("status", "--porcelain"), "")

    def test_resume_setup(self):
        new = self.root / "new"
        with mock.patch.object(T.Study, "commit", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            T.init(new, None, listed=False)
        (new / "BRIEF.md").write_text("Keep this")
        T.init(new, None, listed=False)
        self.assertEqual((new / "BRIEF.md").read_text(), "Keep this")
        self.assertEqual((new / ".git/info/exclude").read_text().count(".trio/"), 1)
        self.assertRaises(SystemExit, T.init, new, None)
        self.assertRaises(SystemExit, T.init, self.d, None)

    def test_home_resumes_setup(self):
        self.resume_home(listed=False)

    def test_home_resumes_listed_setup(self):
        self.resume_home(listed=True)

    def resume_home(self, listed):
        new = T.studies_folder() / "dots"
        if listed:
            T.remember(new, "Dots")  # Home stopped before it could remove the unfinished study
        with mock.patch.object(T.Study, "commit", side_effect=OSError("interrupted")), self.assertRaises(OSError):
            T.init(new, None, listed=False)
        # Run init in this process, leaving the other process for the study's Git.
        run = T.subprocess.run
        def local(cmd, **kw):
            if cmd[0] != sys.executable:
                return run(cmd, **kw)
            self.assertEqual(cmd[2:], ["init", str(new)])
            T.init(new, None)
            return T.subprocess.CompletedProcess(cmd, 0)
        with mock.patch.object(T.subprocess, "run", local):
            T.Home(None).new("Dots", "How many dots?")
        self.assertIn("How many dots?", (new / "BRIEF.md").read_text())
        self.assertEqual(len(T.studies()), 1)
        self.assertRaises(ValueError, T.Home(None).new, "Dots", "Overwrite?")
        self.assertNotIn("Overwrite?", (new / "BRIEF.md").read_text())

    def test_take_in_replay(self):
        new = self.root / "new"
        # This test also runs before the missing-template fix.
        (self.root / "empty/info").mkdir()
        (self.root / "empty/info/exclude").touch()
        T.init(new, None, listed=False)
        s = T.Study(new)
        j = {"id": "r1-seed", "script": "jobs/seed.sh", "status": "waiting"}
        s.state["jobs"].append(j)
        s.save()
        info = {"status": "finished", "files": {}, "attempt": "a1", "exit": 0}
        out = s.job_output(j["id"], info)
        out.mkdir(parents=True)
        (out / "answer.json").write_text("{}")
        with mock.patch.object(s, "save", side_effect=OSError("cut")), self.assertRaises(OSError):
            s.take_in(j, info)
        head = s.head()
        s = T.Study(new)
        s.take_in(s.state["jobs"][0], info)
        self.assertEqual((new / "LOG.md").read_text().count("## Experiment r1-seed:"), 1)
        self.assertEqual((s.head(), T.Study(new).state["jobs"][0]["status"]), (head, "finished"))

    def waiting_job(self, **fields):
        job = {"id": "r1-count", "script": "jobs/count.sh", "commit": "abc", "status": "waiting"}
        self.s.state["jobs"] = [job]
        self.s.save()
        (self.s.meta / "rounds").mkdir()
        entry = {"script": job["script"], **fields}
        T.write_json(self.s.meta / "rounds/001.json", {"round": 1, "summary": {"experiments": [entry]}, "audits": [], "passed": True})
        self.enterContext(mock.patch.object(self.page.limits, "refresh"))
        self.enterContext(mock.patch.object(T.Study, "git", return_value=""))
        return job

    def test_live_progress_only_from_a_small_regular_file(self):
        f = self.root / "progress.json"
        data = json.dumps({"parts": [{"done": 2, "total": 3}]})
        def watch():
            p, notes = mock.Mock(), []
            p.wait.side_effect = [T.subprocess.TimeoutExpired("job", 2), 0]
            self.assertEqual(self.s.follow_job(p, self.root, time.time(), lambda **x: notes.append(x), 1, cpu=True), 0)
            return [x["progress"]["done"] for x in notes if "done" in x["progress"]]
        f.write_text(data)
        self.assertEqual(watch(), [2])
        regular = f.stat()
        f.rename(self.root / "target")
        try:
            os.mkfifo(f)
        except OSError:
            self.skipTest("no pipes on a Windows drive")
        # Release a blocking reader on the old version, so even a failure ends.
        stop = T.threading.Event()
        def writer():
            while not stop.wait(.01):
                try:
                    fd = os.open(f, os.O_WRONLY | os.O_NONBLOCK)
                except OSError:
                    continue
                with os.fdopen(fd, "w") as w:
                    w.write(data)
                return
        thread = T.threading.Thread(target=writer)
        thread.start()
        try:
            # Even a pipe that replaced a regular file after the first check is ignored.
            with mock.patch.object(Path, "lstat", return_value=regular):
                self.assertEqual(watch(), [])
        finally:
            stop.set()
            thread.join()
        f.unlink()
        f.symlink_to("target")
        self.assertEqual(watch(), [])
        f.unlink()
        f.write_text(data + " " * 65536)
        with mock.patch.object(Path, "lstat", return_value=regular):  # it grew during the check
            self.assertEqual(watch(), [])

    def test_loading_hint(self):
        # Scale the model and free memory down together.
        model = self.root / "tiny model.gguf"
        model.write_bytes(b"x" * 9000)
        self.enterContext(mock.patch.object(T.memory, "LARGE", 1000))
        job = self.waiting_job(uses=f'GPU, 30 GB, "{model}"')
        self.enterContext(mock.patch.dict(T.MEMORY, at=time.time(), gb=1000 / 1e9))
        def card():
            return self.page.look(-1)["jobs"][0]["card"].get("loading", "")
        with mock.patch.object(T, "free_memory", side_effect=AssertionError("waited on the page")), \
                mock.patch.object(T.threading, "Thread") as thread:
            hint = card()
            self.assertIn("10 minutes", hint)
            for gb in (None, 8500 / 1e9, 9000 / 1e9, 12000 / 1e9):
                T.MEMORY["gb"] = gb
                self.assertFalse(card())
            thread.assert_not_called()
            T.MEMORY.update(at=time.time() - 61, gb=1000 / 1e9)
            self.assertFalse(card())
            thread.return_value.start.assert_called_once()
        info = self.run_waiting_job(job)
        self.assertEqual((self.s.job_output(job["id"], info) / "output.log").read_text().splitlines(), [hint])

    def run_waiting_job(self, job, replies=0):
        def launch(*args, stdout, **kwargs):
            if replies:
                out = Path(stdout.name).parent / self.reading["file"]
                out.write_text("".join(json.dumps({"id": i, "text": "sky"}) + "\n" for i in range(replies)))
            return mock.Mock(pid=1234, wait=lambda **kw: 0)
        with mock.patch.object(T, "FEED", None), mock.patch.object(T, "free_memory", return_value=1000 / 1e9), \
                mock.patch.object(T, "card_in_use", return_value=""), mock.patch.object(T, "card_unseen", return_value=""), \
                mock.patch.object(T, "surroundings", return_value=({}, True)), mock.patch.object(self.s, "copy", return_value=self.d), \
                mock.patch.object(T.memory, "wsl", return_value=False), mock.patch.object(T.os, "killpg"), \
                mock.patch.object(T, "shielded"), mock.patch.object(self.s, "busy", return_value=True), \
                mock.patch.object(T.subprocess, "Popen", side_effect=launch) as run:
            self.s.run_job(job, self.s.approval(job)["request"])
            run.assert_called_once()
        info = self.s.job_now(job["id"])
        self.assertEqual(info["status"], "finished")
        return info

    def test_logbook_keeps_each_interrupted_attempt(self):
        job = self.waiting_job()
        def stop(*args, **kwargs):
            info = self.s.job_now(job["id"])
            with mock.patch.object(T.os, "kill") as send:
                self.page.do(dict(do="stop-job", id=job["id"], status=info["status"], attempt=info["attempt"]))
                send.assert_called_once_with(os.getpid(), T.signal.SIGTERM)
            raise KeyboardInterrupt
        for target, method, interrupt in [(T.Line, "take", stop), (self.s, "follow_job", stop),
                                          (self.s, "follow_job", KeyboardInterrupt)]:
            with mock.patch.object(target, method, side_effect=interrupt), self.assertRaises(KeyboardInterrupt):
                self.run_waiting_job(job)
        self.run_waiting_job(job)
        book = self.page.logbook(self.s)
        self.assertEqual(book[0]["state"], "Awaiting collection")
        rows = [r for r in book if r.get("interrupted")]
        self.assertEqual(len({r["attempt"] for r in rows}), 3)
        self.assertIn("cause not known", rows[0]["result"])
        self.assertIn("You stopped", rows[1]["result"])
        self.assertIn("took back approval", rows[2]["result"])
        self.assertIn("needs your approval", rows[2]["means"])

    def test_lost_supervisor_recorded_once_before_a_retry(self):
        job = self.waiting_job()
        path = self.s.meta / "jobs" / (job["id"] + ".json")
        path.parent.mkdir(exist_ok=True)
        T.write_json(path, dict(status="running", attempt="older", at=100))
        self.assertIn("cause not known", self.page.logbook(self.s)[0]["result"])
        self.s.settle()
        self.run_waiting_job(job)
        rows = [r for r in self.page.logbook(self.s) if r.get("interrupted")]
        self.assertEqual([r["attempt"] for r in rows], ["older"])

    def test_only_named_model_files(self):
        self.enterContext(mock.patch.object(T.memory, "LARGE", 1000))
        model, data = self.root / "one.safetensors", self.root / "answers.json"
        data.write_bytes(b"x" * 12000)
        with mock.patch.object(T, "free_memory", return_value=1000 / 1e9) as free:
            entry = {"reads": [str(model), str(data), str(self.root)], "uses": "A 9 GB model"}
            self.assertFalse(T.loading_hint(entry, self.d))
            model.write_bytes(b"x" * 9000)
            self.assertFalse(T.loading_hint(entry | {"reads": [str(self.root)]}, self.d))
            free.assert_not_called()
            self.assertTrue(T.loading_hint(entry, self.d))
            free.return_value = None
            self.assertFalse(T.loading_hint(entry, self.d))

    def test_processor_line(self):
        # A made-up cgroup. Never touch the machine's controllers, drivers or programs.
        group = self.root / "groups/counters"
        group.mkdir(parents=True)
        self.enterContext(mock.patch.object(T, "CGROUPS", group.parent, create=True))
        self.enterContext(mock.patch.dict(os.environ, TRIO_CPU_GROUP=str(group)))
        for name, value in (("cpu.max", "50000 100000"), ("memory.max", "1073741824"), ("cgroup.procs", "")):
            (group / name).write_text(value)
        s = self.s
        job = {"id": "r1-count", "script": "jobs/count.sh", "commit": "abc", "status": "waiting"}
        entry = {"uses": "processor only", "script": job["script"]}
        s.state["jobs"] = [job]
        s.save()
        (s.meta / "rounds").mkdir()
        T.write_json(s.meta / "rounds/001.json", {"round": 1, "summary": {"experiments": [entry]}, "audits": [], "passed": True})
        card = T.Line("card", "film")
        self.assertTrue(card.take())
        self.addCleanup(card.leave)
        def launch(argv, **kwargs):
            self.assertEqual(T.Line.holder("card"), "film")
            self.assertEqual(T.Line.holder("cpu"), s.name)
            other = T.Line("cpu", "other")
            self.addCleanup(other.leave)
            self.assertFalse(other.take())
            self.assertEqual((group / "cgroup.procs").read_text().strip(), str(os.getpid()))
            self.assertNotIn("--dev-bind", argv)
            self.assertEqual(argv[argv.index("--dev") + 1], "/dev")
            self.assertIn("--unshare-net", argv)
            self.assertEqual(len(kwargs["pass_fds"]), 2)
            proc = mock.Mock(pid=1234)
            proc.wait.return_value = 0
            return proc
        shielded = T.shielded
        def shield(*args, **kw):
            with mock.patch.object(T.shutil, "which", return_value="bwrap"), mock.patch.object(T.os.path, "isdir", return_value=False), \
                    mock.patch.object(T.os.path, "realpath", side_effect=str), mock.patch.object(T, "home", return_value=self.root):
                return shielded(*args, **kw)
        with mock.patch.object(T, "FEED", None), mock.patch.object(T.time, "sleep", side_effect=AssertionError("waited for GPU")), \
                mock.patch.object(T, "card_in_use", side_effect=AssertionError("checked GPU")), \
                mock.patch.object(T, "card_unseen", side_effect=AssertionError("checked GPU")), \
                mock.patch.object(T, "surroundings", return_value=({}, True)), mock.patch.object(s, "copy", return_value=self.d), \
                mock.patch.object(T.memory, "experiment", side_effect=AssertionError("touched GPU cache")), mock.patch.object(T.os, "killpg"), \
                mock.patch.object(T, "shielded", side_effect=shield), mock.patch.object(s, "busy", return_value=True), \
                mock.patch.object(T.subprocess, "Popen", side_effect=launch) as run:
            request = s.approval(job)["request"]
            read = Path.read_text
            def outside(path, *args, **kw):
                return "" if path == group / "cgroup.procs" else read(path, *args, **kw)
            with mock.patch.object(Path, "read_text", outside):
                self.assertRaisesRegex(SystemExit, "limit changed", s.run_job, job, request)
            run.assert_not_called()
            self.assertFalse(T.Line.holder("cpu"))
            s.run_job(job, request)
            run.assert_called_once()
        self.assertFalse(T.Line.holder("cpu"))
        self.assertTrue(s.job_now(job["id"])["cpu"])
        self.assertFalse(T.processor({"uses": "CPU and GPU"}))
        for name in ("cpu.max", "memory.max"):
            request = s.approval(job)["request"]
            (group / name).write_text("max")
            self.assertFalse(T.processor(entry))
            self.assertRaisesRegex(ValueError, "changed", s.approval, job, request)
            (group / name).write_text("10000 100000" if name == "cpu.max" else "500000")
        (group / "cgroup.procs").unlink()
        self.assertFalse(T.processor(entry))

    def test_brief_tabs(self):
        old = T.hashlib.sha256(b"First question").hexdigest()
        first = {"do": "brief", "version": old, "text": "Question A"}
        self.page.do(first)
        with self.assertRaisesRegex(ValueError, "changed") as error:
            T.Page(self.d).do(first | {"text": "Question B"})
        self.assertEqual(error.exception.current, {"text": "Question A", "version": T.hashlib.sha256(b"Question A").hexdigest()})
        self.assertRaises(ValueError, self.page.do, {"do": "brief", "text": "No base"})
        self.assertEqual((self.d / "BRIEF.md").read_text(), "Question A")

    def test_project_tabs(self):
        import studio
        service = studio.Studio(self.root / "studio", None, None, T.workspace_lock, None, None)
        self.addCleanup(service.close)
        ident = service.do({"do": "project-new", "name": "Kites"})["id"]
        base = studio.alike({})
        edit = {"do": "project-save", "id": ident, "base": base}
        service.do(edit | {"same": base | {"about": "Sunset"}})
        service.do(edit | {"same": base | {"music": "Quiet"}})
        saved = base | {"music": "Quiet", "about": "Sunset"}
        self.assertEqual(service.projects()["projects"][ident]["same"], saved)
        with self.assertRaisesRegex(ValueError, "about"):
            service.do(edit | {"same": base | {"about": "Sunrise", "format": "1:1"}})
        self.assertEqual(service.projects()["projects"][ident]["same"], saved)

    def test_resolve_one_project_conflict(self):
        import studio
        service = studio.Studio(self.root / "studio", None, None, T.workspace_lock, None, None)
        self.addCleanup(service.close)
        ident = service.do({"do": "project-new", "name": "Bells"})["id"]
        edit = {"do": "project-save", "id": ident}
        base = service.do(edit | {"same": {"about": "Sunset", "music": "Quiet"}})["same"]
        service.do(edit | {"base": base, "same": {"about": "Midnight", "audience": "Adults"}})
        draft = base | {"about": "Sunrise", "music": ""}
        with self.assertRaises(ValueError) as error:
            service.do(edit | {"base": base, "same": draft})
        self.assertEqual(error.exception.current, {"about": "Midnight"})
        merged = service.do(edit | {"base": base | error.exception.current, "same": draft})
        self.assertEqual(merged["same"], draft | {"audience": "Adults"})

    def test_shares_when_usage_is_incomplete(self):
        h = T.Home(str(self.d))
        T.note_use(path=str(self.d), ai="gpt", s=5)
        self.assertEqual(h.plan()["shares"][0]["used"], 100)
        with (self.root / "usage.jsonl").open("ab") as f:
            f.write(b'{"s":')
        self.assertIsNone(h.plan()["shares"][0]["used"])

    def test_refresh_while_waiting_for_provider(self):
        limits, now = self.page.limits, time.time()
        def result(start, left):
            return {"gpt": {"tried": start, "at": start, "rows": [row(left)], "failed": False}}
        T.save_limits(result(now - 90, 75))
        def late(ai):
            T.save_limits(result(now, 0))
            limits.refresh(ai, 300)  # a page poll while its own older request is still in flight
            self.assertEqual(limits.last[ai]["rows"][0]["left"], 0)
            return result(now - 10, 90)[ai] | {"resets": {"count": 2, "expire": [now + 600, None]}}
        limits.fetch.side_effect = late
        with mock.patch.object(T.threading, "Thread", side_effect=lambda target, args=(), **kw: mock.Mock(start=lambda: target(*args))):
            limits.refresh("gpt")
        self.assertEqual(limits.last["gpt"]["rows"][0]["left"], 0)
        limits.refresh("gpt", 300)
        self.assertEqual(limits.last["gpt"]["resets"], {"count": 2, "expire": [now + 600, None]})
        self.assertNotIn("resets", T.read_json(self.root / "limits.json")["gpt"])

    def test_week_only_for_one_model(self):
        now, name = time.time(), "Week, Fable"
        def report(at, *rows):
            return T.save_limits({"claude": {"tried": at, "failed": False, "rows": list(rows)}})["claude"]
        report(now - 3599, row(5, name, now + 9999), row(70, "Week"))
        saved = report(now, row(60, "Week"))
        def numbers(at):
            return {r["name"]: (r["left"], r["resets"]) for r in T.current_rows(saved, at)}
        self.assertEqual(numbers(now)[name], (5, now + 9999))
        self.assertEqual(numbers(now + 1), {name: (None, None), "Week": (60, None)})
        saved = report(now + 10, row(55, "Week"), row(3, name))
        self.assertEqual(numbers(now + 10)[name], (3, None))

    def test_failed_reading_on_home(self):
        h, now = T.Home(None), time.time()
        T.save_limits({"gpt": {"tried": now - 120, "failed": False, "rows": [row(4, "Week")]}})
        T.save_limits({"gpt": {"tried": now - 60, "failed": False, "rows": [row(85)]}})
        T.save_limits({"gpt": {"tried": now, "failed": True}})
        h.limits.refresh("gpt")
        look = {"plan": h.plan(), "limits": {a: {"now": h.limits.last.get(a), "reading": False} for a in T.AIS},
                "work": {"cost": []}, "studies": []}
        gpt = next(x for x in T.front.left(look, {}, T.NAMES) if x["ai"] == "gpt")
        self.assertFalse(gpt["rows"])
        self.assertIn("try again", gpt["warning"])
        self.assertEqual(gpt["previous"], [{"name": "Week", "left": 4, "read": now - 120, "resets": None},
                                            {"name": "5 hours", "left": 85, "read": now - 60, "resets": None}])
        self.assertFalse(h.rows()["gpt"])
        self.assertFalse(T.round_cost(h.limits.last))
        h.limits.going.add("gpt")  # a refresh is pending as one number ages out
        with mock.patch.object(T.time, "time", return_value=now + 3480):
            h.limits.refresh("gpt")
            self.assertEqual([r["left"] for r in h.limits.last["gpt"]["rows"]], [None, 85])

    def test_stale_scout_reading(self):
        h, past = T.Home(None), time.time() - 4000
        T.write_json(self.root / "limits.json", {"gpt": {"tried": past, "at": past, "rows": [row(3, "Week")]}})
        for how in ("use", "until"):
            self.assertRaises(ValueError, h.do, {"do": "scout-say", "row": "Week", "ai": "gpt", "how": how})

    def test_wakes_during_limit_check(self):
        self.s.switch("gemini", False)
        waited = []
        def check(ais):
            self.s.switch("gemini", True)
            return {a: [row(0 if a == "gemini" and not waited else 70)] for a in ais}
        def wait(_):
            waited.append(T.read_json(self.s.meta / "waits.json")[0]["ai"])
        with mock.patch.object(T, "readings", check), mock.patch.object(T.time, "sleep", wait):
            self.s.budget()
        self.assertEqual(waited, ["gemini"])

    def test_renewal_ends_only_its_permission(self):
        for name in ("Week", "5-hour"):
            with self.subTest(name=name):
                other = "Week" if name == "5-hour" else "5-hour"
                f = self.root / "limits.json"
                f.unlink(missing_ok=True)
                now = time.time()
                def report(t, left):
                    T.save_limits({"gpt": {"tried": now + t, "failed": False,
                                           "rows": [row(left, name), row(10, other)]}})
                report(0, 15)
                T.allow("gpt", name, [row(15, name)])
                T.allow("gpt", other, [row(10, other)])
                self.assertTrue(T.allowed("gpt", row(8, name)))
                report(1, 94)
                report(2, 8)
                self.assertFalse(T.allowed("gpt", row(8, name)))
                self.assertEqual([x["row"] for x in T.exceptions()], [other])
                T.allow("gpt", name, [row(8, name)])
                self.assertTrue(T.allowed("gpt", row(7, name)))
                self.assertFalse(T.allowed("gpt", row(7, name, now + 900)))

    def test_already_recorded_renewal(self):
        week = row(15, "Week")
        T.allow("gpt", "Week", [week])
        T.write_json(self.root / "renewed.json", {"gpt": time.time()})
        self.assertFalse(T.allowed("gpt", row(8, "Week")))
        self.assertFalse(T.exceptions())

    def test_move_waiting_repairs_after_rounds_and_a_stop(self):
        d = self.root / "moving"
        T.init(d, None, listed=False)
        s = T.Study(d)
        base = s.head()
        data = T.clean.read(s.meta) | {"pending": {}}
        for i, name in enumerate(("first", "added", "last"), 1):
            folder = s.copy("repair", base, bare=True)
            (folder / name).write_text("repair")
            base = s.capture(folder, name, base)
            data["pending"][f"r1-K{i}"] = {"ref": base}
        old = data["pending"]["r1-K2"]["ref"]
        T.later.save(T, s, data)
        for name in ("before", "added", "after"):
            (d / name).write_text("round")
            s.commit(name)
        head = s.head()
        faults = [{"id": i, "state": "open"} for i in data["pending"]]
        with mock.patch.object(s, "known", return_value=faults), mock.patch.object(s, "small", return_value=[]):
            original = T.later.fit
            def stop(s, ref, onto):
                if ref == base:
                    raise KeyboardInterrupt
                return original(s, ref, onto)
            with mock.patch.object(T.later, "fit", stop):
                self.assertRaises(KeyboardInterrupt, T.later.refresh, T, s)
            self.assertEqual(s.git("rev-parse", T.later.BRANCH).strip(), base)
            self.assertEqual(T.clean.read(s.meta)["pending"], data["pending"])
            with mock.patch.object(T.later, "branch", side_effect=[None, KeyboardInterrupt]):
                self.assertRaises(KeyboardInterrupt, T.later.refresh, T, s)
            moved = T.later.refresh(T, s)
            self.assertEqual([x["id"] for x in T.later.waiting(s, moved)], ["r1-K1", "r1-K3"])
            self.assertEqual(moved["left_by_gpt"], {"r1-K2": "written for an older state"})
            self.assertEqual(s.git("rev-parse", "refs/trio-old-repairs/r1-K2").strip(), old)
            tip = T.later.tip(moved)
            self.assertEqual(s.git("rev-parse", T.later.BRANCH).strip(), tip)
            self.assertEqual(s.git("rev-parse", tip + "~2").strip(), head)
            self.assertEqual(s.git("show", tip + ":added"), "round")
            self.assertEqual(s.git("diff", "--name-only", head, tip).split(), ["first", "last"])
            self.assertEqual(s.head(), head)
            self.assertEqual(T.later.tip(T.later.refresh(T, s)), tip)

            # One more round between clean-ups. Stop at the point that would ask for a new repair.
            (d / "next").write_text("another change")
            s.commit("next round")
            moved["sorted"]["r1-K2"] = {"single": True}
            T.later.save(T, s, moved)
            s.pause()
            s.set_option("alone", True)
            s.line = mock.Mock()
            with mock.patch.object(T.clean, "why_not", return_value=""), mock.patch.object(
                    T.clean, "place"), mock.patch.object(T.later, "checker", return_value=None), mock.patch.object(
                    T.later, "gpt", return_value=True), mock.patch.object(T, "readings", return_value={}), mock.patch.object(
                    T.later, "repair", side_effect=T.clean.Cut("stop")) as prepare:
                T.later.go(T, s, 0, False, 0, False)
            batch, parent = prepare.call_args.args[3:5]
            self.assertEqual([x["id"] for x in batch], ["r1-K2"])
            self.assertEqual(s.git("rev-parse", parent + "~2").strip(), s.head())
            self.assertEqual(s.git("diff", "--name-only", "HEAD", parent).split(), ["first", "last"])

    def test_solo_repairs_respect_clean_up_minimum(self):
        s = self.s
        T.change_plan(keep=dict.fromkeys(T.AIS, 0), work={"tidy": True, "tidy_least": 30})
        with mock.patch.object(T, "readings") as readings:
            for left, allowed in ((None, False), (29, False), (30, True)):
                readings.return_value = {"gpt": [row(left, "Week"), row(80)]}
                self.assertEqual(T.later.gpt(T, s, 0), allowed)
            T.change_plan(keep={"gpt": 40})
            self.assertFalse(T.later.gpt(T, s, 0))

    def test_busy_repair_can_be_checked_again(self):
        q = {"do": "check-repairs"}
        with mock.patch.object(T.later, "waiting", return_value=[{}]), mock.patch.object(self.page, "start") as start:
            with T.workspace_lock(self.root / "repairs.lock"):
                self.assertRaisesRegex(ValueError, "Another study", self.page.do, q)
                start.assert_not_called()
                self.assertRaisesRegex(SystemExit, "Try again", T.later.go, T, self.s, 0, False, 0, True)
            self.page.do(q)
            self.assertEqual(start.call_args.args[1:], ("clean", "--check"))

    def test_limit_order(self):
        f = self.root / "limits.json"
        now = time.time()
        def arrive(ai):
            # A different process finished a newer request for one window while ours ran.
            T.write_json(f, {"gpt": {"tried": now, "at": now, "rows": [row(0, "Week", now + 600)]},
                             "claude": {"tried": now, "at": now, "rows": [row(8)]}})
            fake.last[ai] = {"tried": now - 20, "at": now - 20, "failed": False,
                             "rows": [row(90, "Week"), row(35)]}
        with mock.patch.object(T, "Limits") as factory:
            fake = factory.return_value
            fake.last = {}
            fake.read.side_effect = arrive
            got = T.readings(["gpt"])
            self.assertEqual(next(r["left"] for r in got["gpt"] if r["name"] == "Week"), 0)
            self.assertFalse((self.root / "renewed.json").exists())
            fake.read.side_effect = lambda a: fake.last.update({a: {"tried": now + 1, "at": now + 1, "failed": False,
                                                                    "rows": [row(70), row(None, "Week")]}})
            T.readings(["gpt"], 0)
        data = T.read_json(f)
        self.assertEqual({r["name"]: r["left"] for r in data["gpt"]["rows"]}, {"Week": 0, "5-hour": 70})
        self.assertEqual(data["claude"]["rows"], [row(8)])

    def test_invalid_revoke_does_not_make_a_study(self):
        h = T.Home(None)
        with mock.patch.object(h, "new") as new:
            self.assertRaises(ValueError, h.do, {"do": "revoke", "ai": "gpt", "row": "bad"})
            new.assert_not_called()

    def test_floor_and_revoke(self):
        now = time.time()
        week = row(9, "Week", now + 3600)
        T.allow("gpt", "Week", [week])
        self.assertEqual(T.too_low(["gpt"], {"gpt": [week]}), [])
        for left in (0, .8, 1):
            low = week | {"left": left}
            self.assertFalse(T.allowed("gpt", low))
            self.assertRaises(ValueError, T.allow, "gpt", "Week", [low])
            wait, = T.too_low(["gpt"], {"gpt": [low]})
            T.write_json(self.s.meta / "waits.json", [wait])
            need, = self.page.needs(self.s, True, T.AIS, [], view.Story())
            self.assertEqual([x.get("how") for x in need["ask"]], ["leave"])
            self.assertRaises(ValueError, self.page.do, {"do": "once", "ai": "gpt", "row": "Week", "how": "use"})
        with mock.patch.object(T.time, "time", return_value=now + 3601):
            self.assertFalse(T.allowed("gpt", week))
        h = T.Home(None)
        x, = h.plan()["exceptions"]
        self.assertEqual((x["ai"], x["until"]), ("gpt", week["resets"]))
        self.assertIn("all studies", x["text"])
        h.do({"do": "revoke", "ai": "gpt", "row": "Week"})
        self.assertFalse(T.allowed("gpt", week))
        self.assertEqual(h.plan()["exceptions"], [])

    def test_stale_spend_button(self):
        wait = {"ai": "gpt", "row": "5-hour", "left": 0}
        T.write_json(self.s.meta / "waits.json", [wait])
        self.assertRaises(ValueError, self.page.do, {"do": "spend", "ai": "gpt", "row": "5-hour"})
        self.assertRaises(ValueError, T.allow, "gpt", "Week", [row(3, "Week"), row(1)])
        self.assertFalse((self.root / "spend.json").exists())

    def test_zero_without_cost(self):
        for name in ("5-hour", "Week"):
            with self.subTest(name=name):
                T.change_plan(keep=dict.fromkeys(T.AIS, 0))
                low, = T.too_low(["gpt"], {"gpt": [row(0, name)]})
                self.assertEqual(low["left"], 0)
                T.write_json(self.s.meta / "once.json", {"asked": "mark", f"gpt {name}": "use"})
                rows = {a: [row(0 if a == "gpt" else 60, name)] for a in T.AIS}
                with mock.patch.object(T.secrets, "token_hex", return_value="mark"), mock.patch.object(T, "readings", return_value=rows), \
                        mock.patch.object(self.s, "hold", lambda ready, why: self.assertFalse(ready())):
                    self.s.budget()

    def test_credit_starts_a_round_at_zero(self):
        (self.root / "credit.sqlite3").touch()
        rows = {a: [row(0 if a == "claude" else 60)] for a in T.AIS}
        for enough in (True, False):
            for name, starts in (("5-hour", enough), ("Week", False)):  # the credit never stands in for the week
                with self.subTest(enough=enough, name=name):
                    rows["claude"] = [row(0), row(60 if name == "5-hour" else 1, "Week")]
                    def wait(ready, why):
                        self.assertEqual(bool(ready()), starts)
                        self.assertEqual("0%" in why(), not starts)
                    with mock.patch.object(T.credit_link, "channel", True), mock.patch.object(self.s, "credit_ready", return_value=enough), \
                            mock.patch.object(T, "readings", return_value=rows), mock.patch.object(self.s, "hold", wait):
                        self.s.budget()
                    self.assertEqual(self.s.wait_for_plan, starts)

    def test_credit_keeps_the_week_as_the_question(self):
        (self.root / "credit.sqlite3").touch()
        T.change_plan(keep=dict.fromkeys(T.AIS, 20))
        now = time.time()
        rows = {a: [row(0 if a == "claude" else 60), row(5 if a == "claude" else 60, "Week")] for a in T.AIS}
        T.write_json(self.root / "limits.json", {a: {"tried": now, "at": now, "rows": r} for a, r in rows.items()})
        seen = []
        def wait(ready, why):
            self.assertFalse(ready())
            page = T.Page(self.s.dir)
            seen.extend(x["row"] for x in page.waits(self.s))
        with mock.patch.object(T.credit_link, "channel", True), mock.patch.object(self.s, "credit_ready", return_value=True), \
                mock.patch.object(T, "readings", return_value=rows), mock.patch.object(self.s, "hold", wait):
            self.s.budget()
        self.assertEqual(seen, ["Week"])

    def test_credit_needs_a_known_week(self):
        now = time.time()
        for week, right in ((row(60, "Week"), True), (row(1, "Week"), False), (row(None, "Week"), False), (None, False),
                            (row(60, "Week") | {"resets": now - 5}, False)):
            self.assertEqual(self.s.exhausted({"claude": [row(0), *([week] if week else [])]}), right, week)
        rows = [row(0), row(5, "Week") | {"resets": now + 9999}]
        with self.assertRaises(ValueError):
            T.allow("claude", "Week", rows)
        T.allow("claude", "Week", rows, paid=True)
        self.assertTrue(T.allowed("claude", rows[1]))
        with self.assertRaises(ValueError):
            T.allow("claude", "5-hour", rows, paid=True)

    def test_undo_keeps_a_later_edit(self):
        h = T.Home(None)
        for keep in (30, 40):
            h.set_plan({"ai": "gpt", "keep": {"gpt": keep}})
        with self.assertRaisesRegex(ValueError, "changed elsewhere"):
            h.set_plan({"ai": "gpt", "keep": {"gpt": 20}, "was": 30})
        self.assertEqual(T.plan()["keep"]["gpt"], 40)
        h.set_plan({"ai": "gpt", "keep": {"gpt": 20}, "was": 40})
        self.assertEqual(T.plan()["keep"]["gpt"], 20)

    def test_old_zero_never_costs_money(self):
        now, f = time.time(), self.root / "limits.json"
        zero, week = row(0) | {"resets": now + 9000}, row(60, "Week")
        # Read 125 minutes ago, then a failed try, then a report with the week only.
        T.write_json(f, {"claude": {"tried": now - 60, "at": 0, "failures": 1, "rows": [zero, week]}})
        got = T.save_limits({"claude": {"tried": now, "failed": False, "rows": [week]}})["claude"]
        rows = T.current_rows(got)
        self.assertEqual({r["name"]: r["left"] for r in rows}, {"5-hour": None, "Week": 60})
        self.assertFalse(self.s.exhausted({"claude": rows}))
        # Ten minutes old and not in the last report: known, but not good enough for paying.
        T.write_json(f, {"claude": {"tried": now - 600, "at": now - 600, "rows": [zero, week]}})
        rows = T.current_rows(T.save_limits({"claude": {"tried": now, "failed": False, "rows": [week]}})["claude"])
        self.assertEqual(next(r["left"] for r in rows if r["name"] == "5-hour"), 0)
        self.assertFalse(self.s.exhausted({"claude": rows}))
        rows = T.current_rows(T.save_limits({"claude": {"tried": now + 1, "failed": False, "rows": [zero, week]}})["claude"])
        self.assertTrue(self.s.exhausted({"claude": rows}))
        # Two reports that began at the same moment are still two reports.
        f.unlink()
        for part in ([zero], [week]):
            got = T.save_limits({"claude": {"tried": now, "failed": False, "rows": part}})["claude"]
        self.assertFalse(self.s.exhausted({"claude": T.current_rows(got)}))
        # The hour of the old number ends between two reports: the week stays readable.
        T.write_json(f, {"claude": {"tried": now - 3599, "at": now - 3599, "rows": [zero, week]}})
        got = T.save_limits({"claude": {"tried": now, "failed": False, "rows": [week]}})["claude"]
        for later, five in ((0, 0), (2, None), (3000, None)):
            self.assertEqual({r["name"]: r["left"] for r in T.current_rows(got, now + later)}, {"5-hour": five, "Week": 60})
        self.assertEqual(T.current_rows(got, now + 3601), [])
        # The page shows the same as the rounds go by.
        T.write_json(f, {"claude": got | {"tried": now - 2, "at": now - 2, "again": now + 60, "windows": {"Week": now - 2, "5-hour": now - 3601}}})
        lim = T.Limits()
        lim.refresh("claude")
        self.assertEqual({r["name"]: r["left"] for r in lim.last["claude"]["rows"]}, {"5-hour": None, "Week": 60})
        T.save_limits({"claude": {"tried": now, "failed": True}})  # the last known numbers stay beside the warning
        lim.refresh("claude", 60)
        shown = lim.last["claude"]
        self.assertTrue(shown["failed"] and shown["warning"])
        self.assertEqual({r["name"]: r["left"] for r in shown["rows"]}, {"5-hour": None, "Week": 60})
        self.assertEqual(lim.rows()["claude"], [])  # and nobody goes by them

    def test_night_reuses_only_durations(self):
        night, path = T.Night(), str(self.d)
        feed = self.s.meta / "feed.jsonl"
        default = T.lengths(self.s)
        T.append(feed, dict(who="trio", text="round 1: proposing", t=100))
        end = dict(who="trio", text="round 1: passed", t=110)
        T.append(feed, end)
        with mock.patch.object(T.jsonl, "records", wraps=T.jsonl.records) as read:
            self.assertEqual(night.why_not(path, float("inf")), ("", ""))
            start, whole = T.lengths(self.s)
            self.assertEqual(start, default[0] - 350)
            self.assertEqual(night.why_not(path, time.time())[1], "time")
            self.s.pause()
            self.assertEqual(night.why_not(path, float("inf"))[1], "person")
            self.s.pause(False)
            with (self.s.meta / "lock").open("a") as lock:
                self.assertTrue(T.hold(lock))
                self.assertEqual(night.why_not(path, float("inf"))[1], "busy")
            with mock.patch.object(T.Study, "all_done", return_value=True):
                self.assertEqual(night.why_not(path, float("inf"))[1], "done")
            self.assertEqual(night.why_not(path, float("inf")), ("", ""))
            self.assertEqual(read.call_args_list.count(mock.call(feed)), 1)
            self.s.set_option("discuss", False)
            self.assertEqual(T.lengths(self.s), (start - 440, whole - 440))
            self.s.set_option("discuss", True)
            old = feed.stat().st_mtime_ns
            feed.write_bytes(feed.read_bytes().replace(b"110", b"120"))
            os.utime(feed, ns=(old, old + 1_000_000_000))
            self.assertEqual(T.lengths(self.s)[0], start + 10)
            stamp = feed.stat().st_mtime_ns
            other = feed.with_suffix(".tmp")
            other.write_bytes(feed.read_bytes().replace(b"120", b"130"))
            os.utime(other, ns=(stamp, stamp))
            other.replace(feed)
            self.assertEqual(T.lengths(self.s)[0], start + 20)
            T.append(feed, dict(who="trio", text="round 2: proposing", t=200))
            T.append(feed, end | {"t": 240})
            os.utime(feed, ns=(stamp, stamp))
            self.assertEqual(T.lengths(self.s)[0], start + 30)
            feed.unlink()
            self.assertEqual(T.lengths(self.s), default)

    def test_a_round_by_hand_breaks_the_run_of_failed_starts(self):
        path, night = str(self.d), T.Night()
        def failed():
            night.kids[path] = mock.Mock(returncode=1), self.s.state["round"]
            night.reap()
        failed()
        self.assertEqual(night.why_not(path, float("inf")), ("", ""))
        failed()
        self.assertIn("stopped twice", night.why_not(path, float("inf"))[0])
        handed = night.handover()
        night = T.Night()
        night.take_over(handed)
        self.assertIn("stopped twice", night.why_not(path, float("inf"))[0])
        self.s.state["round"] = 1
        self.s.save()
        self.assertEqual(night.why_not(path, float("inf")), ("", ""))
        failed()
        self.assertEqual(night.why_not(path, float("inf")), ("", ""))
        failed()
        self.assertIn("stopped twice", night.why_not(path, float("inf"))[0])

    def test_waiting_study_always_gives_up_its_turn(self):
        line = self.s.line = mock.Mock(held=True)
        answers = iter([False, False, False, True])
        with mock.patch.object(T.time, "sleep"), mock.patch.object(T, "say"), mock.patch.object(self.s, "check_stop"):
            self.s.hold(lambda: next(answers), lambda: "the same reason")
        self.assertEqual(line.leave.call_count, 3)

    def test_yes_does_not_carry_over(self):
        now = time.time()
        old, new = now + 600, now + 7 * 86400
        with self.assertRaisesRegex(ValueError, "reset since"):
            T.allow("gpt", "Week", [row(100, "Week") | {"resets": new}], resets=old)
        with self.assertRaisesRegex(ValueError, "reset since"):
            T.allow("gpt", "Week", [row(100, "Week") | {"resets": new}], resets=None)
        self.assertFalse((self.root / "spend.json").exists())
        T.allow("gpt", "Week", [row(5, "Week") | {"resets": old + 60}], resets=old)
        self.assertTrue((self.root / "spend.json").exists())
        with self.assertRaises(ValueError):  # a little is left of the five hours, so the credit does not pay
            T.allow("claude", "Week", [row(.5), row(5, "Week") | {"resets": new}], paid=True, resets=new)

    def test_answer_is_for_one_question(self):
        rows = {a: [row(5 if a == "gpt" else 60, "Week")] for a in T.AIS}
        waits, once, got = self.s.meta / "waits.json", self.s.meta / "once.json", []
        q = {"do": "once", "ai": "gpt", "row": "Week"}
        T.write_json(once, {"gpt Week": "use"})  # without a mark, from an older version
        def wait(ready, why):
            self.assertFalse(ready())
            mark = T.read_json(waits)[0]["asked"]
            got.append(mark)
            for bad in (None, "", 0, True, *got[:-1]):
                with self.assertRaisesRegex(ValueError, "earlier question"):
                    self.page.do(q | {"how": "use", "asked": bad})
            self.page.do(q | {"how": "use", "asked": mark})
            if len(got) == 2:  # one more answer, while the runner reads the limits
                def late(ais):
                    if not late.done:
                        late.done = True
                        self.page.do(q | {"how": "leave", "asked": mark})
                    return rows
                late.done = False
                with mock.patch.object(T, "readings", late):
                    self.assertFalse(ready())
            self.assertTrue(ready())
            self.assertRaises(ValueError, self.page.do, q | {"how": "leave", "asked": mark})
            self.assertTrue(ready())  # it may be asked again, after waiting for its turn
        with mock.patch.object(T, "readings", return_value=rows), mock.patch.object(self.s, "hold", wait):
            self.s.budget()
            self.assertNotIn("out", self.s.state)
            self.s.budget()
        self.assertEqual(self.s.state["out"], ["gpt"])
        self.assertFalse(once.exists() or waits.exists())

    def test_scout_answer_is_for_one_window(self):
        h, now = T.Home(None), time.time()
        new = now + 7 * 86400
        T.write_json(self.root / "limits.json", {"gpt": {"tried": now, "at": now, "rows": [row(8, "Week") | {"resets": new}]}})
        h.limits.last["gpt"] = T.read_json(self.root / "limits.json")["gpt"]
        q = {"do": "scout-say", "row": "Week", "ai": "gpt"}
        for how in ("use", "until"):
            for bad in ({}, {"resets": None}, {"resets": now - 5}, {"resets": now + 600}, {"resets": True}):
                self.assertRaises(ValueError, h.do, q | {"how": how} | bad)
        self.assertFalse((self.root / "spend.json").exists() or (self.root / "scout-say.json").exists())
        h.do(q | {"how": "until", "resets": new})
        self.assertTrue((self.root / "spend.json").exists())

    def parked(self):
        self.s.state["round"] = 1
        self.s.save()
        (self.s.meta / "rounds").mkdir()
        T.write_json(self.s.meta / "rounds/001.json", {
            "round": 1, "passed": False, "lead": "gpt", "commit": "old", "summary": {"summary": "work"},
            "proposals": [{"author": "gpt", "proposal": {"title": "test"}}],
            "audits": [{"claude": {"verdict": "block", "blocking": ["wrong"]}}]})

    def test_stop_only_the_attempt_and_state_shown(self):
        jobs = self.s.meta / "jobs"
        jobs.mkdir()
        job = {"id": "test", "status": "waiting"}
        self.s.state["jobs"] = [job]
        self.s.save()
        stop = {"do": "stop-job", "id": "test", "attempt": "new", "status": "waiting"}
        with T.workspace_lock(jobs / "test.lock"), mock.patch.object(T.os, "kill") as kill:
            (jobs / "test.lock").write_text("123")
            T.write_json(jobs / "test.json", {"status": "running", "at": 1, "attempt": "new"})
            with mock.patch.object(self.s, "handed_in", return_value={}):
                self.assertEqual(self.page.live(self.s)[0]["attempt"], "new")
            for stale in (stop, stop | {"status": "running", "attempt": "old"}, {"do": "stop-job", "id": "test"}):
                self.assertRaises(ValueError, self.page.do, stale)
            kill.assert_not_called()
            self.page.do(stop | {"status": "running"})
            kill.assert_called_once_with(123, T.signal.SIGTERM)
            T.write_json(jobs / "test.json", {"status": "waiting", "attempt": "new"})
            self.page.do(stop)
            self.assertEqual(kill.call_count, 2)

    def test_rejected_choice_keeps_pause_and_previous_choice(self):
        self.parked()
        self.s.go_on("smaller")
        self.s.pause()
        old = self.s.choice_made()
        q = {"do": "go-on", "round": 1, "how": "else", "text": "old message"}
        with mock.patch.object(T, "readings", return_value={}), mock.patch.object(self.page, "start", side_effect=OSError) as start:
            self.assertRaisesRegex(ValueError, "message", self.page.do, q)
            start.assert_not_called()
            self.assertTrue(self.s.paused())
            q["text"] = T.go_on_text("else", 1, "", old)
            self.assertRaises(OSError, self.page.do, q)
            self.assertTrue(self.s.paused())
            self.assertEqual(self.s.choice_made(), old)
            start.side_effect = None
            self.page.do(q)
            self.assertFalse(self.s.paused())
            self.assertEqual(self.s.choice_made()["how"], "else")

    def test_accept_checks_before_resuming(self):
        self.parked()
        self.s.pause()
        mark = self.s.pause_id()
        q = {"do": "go-on", "round": 1, "how": "accept", "text": ""}
        way = {"how": "accept", "text": "", "no": ""}
        with mock.patch.object(self.page, "go_on", return_value={"ways": [way], "can": True, "round": 1}), \
                mock.patch.object(T.Study, "refit", return_value=None) as fit, mock.patch.object(self.page, "start") as start:
            self.assertRaises(ValueError, self.page.do, q)
            start.assert_not_called()
            self.assertEqual(self.s.pause_id(), mark)
            fit.return_value = "fits"
            start.side_effect = OSError
            self.assertRaises(OSError, self.page.do, q)
            self.assertEqual(self.s.pause_id(), mark)
            self.assertEqual(start.call_args.args[1:], ("accept", "1", "--resume", mark))

    def test_personal_acceptance_and_first_looks(self):
        rec = view.told({"findings": [{"text": "A finding"}]}) | {"round": 1, "passed": False, "accepted": True}
        def finding(**changes):
            return view.known([rec | changes], {}, {})["findings"][0]
        self.assertFalse(finding()["checked"])
        self.assertTrue(finding()["accepted"])
        self.assertFalse(finding(passed=True, rule="first")["checked"])
        self.assertTrue(finding(passed=True, rule="small")["first"])
        self.assertEqual(finding(passed=True, checkers=1)["checkers"], 1)

    def test_other_two_repair_and_check(self):
        self.parked()
        s = self.s
        rows = {a: [row(left, "Week")] for a, left in (("gpt", 80), ("claude", 60), ("gemini", 90))}
        self.enterContext(mock.patch.object(T, "readings", return_value=rows))
        T.write_json(s.meta / "once.json", {"asked": "mark", "gpt": "leave"})
        with mock.patch.object(T.secrets, "token_hex", return_value="mark"):
            s.budget()
        self.assertEqual(s.fixer("gpt")[0], "gemini")
        self.assertIn("left out", s.fixer("gpt")[1])
        (self.d / "_trio").mkdir()
        s.arrived = 0
        with mock.patch.multiple(s, refit=lambda _: "old", copy=lambda *a, **kw: self.d, git=lambda *a: "",
                                 capture=lambda *a: "fixed", finish=mock.DEFAULT, call=mock.DEFAULT,
                                 hold=mock.Mock(side_effect=AssertionError("waited for GPT"))) as calls, \
                mock.patch.object(T.precheck, "look", return_value={"wrong": [], "tests": [], "block": []}):
            calls["call"].side_effect = [{"summary": "fixed"}, {"verdict": "pass", "checked": ["read the change"]}]
            self.assertTrue(s.one_more_fix(2))
            self.assertEqual([x.args[0] for x in calls["call"].call_args_list], ["gemini", "claude"])
            self.assertEqual(set(calls["finish"].call_args.args[1]["audits"][0]), {"claude"})
        rows["gemini"] = [row(3, "Week")]
        self.assertEqual(s.fixer("gemini")[0], "gemini")  # the only other AI has to check

    def test_no_fix_without_a_checker(self):
        self.parked()
        self.s.state["out"] = ["claude"]  # said for the last round only
        self.s.switch("gemini", False)
        self.s.save()
        self.assertFalse(self.s.fixer("gpt")[0])
        with mock.patch.object(T, "readings", return_value={}):
            self.assertEqual(self.s.fixer("gpt", ahead=True)[0], "gpt")
        self.s.switch("claude", False)
        with mock.patch.object(T, "readings", return_value={}), mock.patch.object(self.page, "start") as start:
            story = view.Story()
            g = self.page.go_on(self.s, story, False, T.AIS)
            shown = self.page.weigh(self.s, g, story, T.AIS)
            fix = next(w for w in shown["ways"] if w["how"] == "fix")
            self.assertFalse(fix["what"])
            self.assertIn("two AIs", fix["no"])
            with self.assertRaisesRegex(ValueError, "two AIs"):
                self.page.do({"do": "go-on", "round": 1, "how": "fix", "text": fix["text"]})
            start.assert_not_called()
            self.assertIsNone(self.s.choice_made())

    def test_left_out_lead_never_waits_for_itself(self):
        self.s.state["out"] = ["gpt"]
        with mock.patch.object(self.s, "hold", side_effect=AssertionError("waited")), mock.patch.object(self.s, "call") as call:
            self.assertIsNone(self.s.ask_lead({"lead": "gpt", "n": 2}, self.d, "fix"))
            call.assert_not_called()

    def test_two_ais_always_stay(self):
        rows = {a: [row(60 if a == "claude" else 0)] for a in T.AIS}
        T.write_json(self.s.meta / "once.json", {"asked": "mark", "gpt": "leave", "gemini": "leave"})
        with mock.patch.object(T.secrets, "token_hex", return_value="mark"), mock.patch.object(T, "readings", return_value=rows), mock.patch.object(self.s, "hold", lambda ready, why: self.assertFalse(ready())):
            self.s.budget()
        self.assertEqual(len(self.s.awake()), 2)
        self.s.state["out"] = []
        self.assertTrue(self.s.spare("gpt"))
        self.assertFalse(self.s.spare("gpt", ["gemini"]))

    def test_scout_rejects_stale_exception(self):
        h, now = T.Home(None), time.time()
        T.write_json(self.root / "limits.json", {"gpt": {"tried": now, "at": now, "rows": [row(0), row(8, "Week")]}})
        h.limits.last["gpt"] = {"tried": now - 60, "at": now - 60, "rows": [row(60), row(8, "Week")]}
        q = {"do": "scout-say", "row": "Week", "ai": "gpt"}
        for how in ("use", "until"):
            self.assertRaises(ValueError, h.do, q | {"how": how})
        self.assertFalse((self.root / "spend.json").exists())

    def test_unknown_retries(self):
        self.s.switch("gemini", False)
        now = time.time()
        with mock.patch.object(T, "Limits") as factory, mock.patch.object(T.time, "time", return_value=now) as clock:
            fake = factory.return_value
            fake.last = {}
            def read(ai):
                fake.last[ai] = {"tried": clock(), "failed": True}
            fake.read.side_effect = read
            def waiting(ready, why):
                self.assertFalse(ready())
                self.assertIn("could not be read", why())
                self.assertIn("try again", self.page.limit(self.s, True))
                for gap in (15, 30, 60):
                    calls = fake.read.call_count
                    clock.return_value += gap - 1
                    self.assertFalse(ready())
                    self.assertEqual(fake.read.call_count, calls)
                    clock.return_value += 1
                    self.assertFalse(ready())
                    self.assertGreater(fake.read.call_count, calls)
                self.assertIn("sign-in", str(self.page.needs(self.s, True, T.AIS, [], view.Story())))
                clock.return_value += 120
                fake.read.side_effect = lambda a: fake.last.update({a: {"tried": clock(), "at": clock(), "failed": False, "rows": [row(80)]}})
                self.assertTrue(ready())
            with mock.patch.object(self.s, "hold", waiting):
                self.s.budget()
        self.assertFalse((self.s.meta / "waits.json").exists())

    def test_away_reserve(self):
        h = T.Home(None)
        end = time.time() + 3600
        T.write_json(self.root / "night.json", {"on": True, "until": end, "keep": {"gpt": 3}})
        def gpt():
            look = {"plan": h.plan(), "limits": {a: {"now": {}, "reading": False} for a in T.AIS},
                    "work": {"cost": []}, "studies": []}
            return next(x for x in T.front.left(look, {}, T.NAMES) if x["ai"] == "gpt")
        x = gpt()
        self.assertEqual(x["keep"], 3)
        self.assertEqual((x["usual"], x["until"]), (20, end))
        h.set_plan({"keep": h.plan()["usual"] | {"gpt": 30}})
        self.assertEqual((gpt()["keep"], gpt()["usual"]), (3, 30))
        with mock.patch.object(T.time, "time", return_value=end + 1):
            self.assertEqual(gpt()["keep"], 30)

    reading = {"file": "ideas.jsonl", "question": "Did it name a colour?", "answers": ["red", "blue", "both"], "most": 12}

    def test_reader_choice(self):
        pair = ["claude", "gpt"]
        chosen = self.reading | {"readers": pair}
        self.assertIn("Claude and GPT", T.readers.about(chosen, T.NAMES))
        for bad in (["claude"], ["gpt", "gpt"], ["claude", "gemini"], ["gpt", "fish"], "gpt", [[], "gpt"]):
            self.assertTrue(T.readers.plan(self.reading | {"readers": bad}, pair)[1])
        self.assertEqual(T.readers.plan(self.reading, pair)[0]["readers"], ["gpt", "claude"])
        self.assertEqual(T.readers.plan(self.reading | {"readers": ["Claude", "GPT"]}, pair)[0]["readers"], pair)
        self.assertEqual(T.readers.plan(self.reading, T.AIS)[0]["readers"], ["gpt", "gemini"])
        self.s.switch("gemini", False)
        summary = {"experiments": [{"reading": dict(self.reading), "script": "jobs/ink.sh"}]}
        with mock.patch.object(T.precheck, "review", return_value={"wrong": [], "block": []}), mock.patch.object(T.precheck, "run_tests", return_value=[]):
            T.precheck.look(T, self.s, "base", "ink", summary)
        stored = summary["experiments"][0]["reading"]
        self.assertEqual(stored["readers"], ["gpt", "claude"])
        self.s.switch("gemini", True)
        self.s.switch("claude", False)
        self.assertIn("Claude is switched off", self.s.cannot_read(stored["readers"]))
        self.assertIn("GPT and Claude", T.readers.about(stored, T.NAMES))
        card = view.experiment(summary["experiments"], "jobs/ink.sh", "")
        self.assertIn("GPT and Claude", card["reading"])
        self.assertIn("GPT and Gemini", T.readers.about(self.reading, T.NAMES))

    def test_rare_line_breaks_stay_inside_a_reply(self):
        said = "one\u2028two\u2029three\x85four\x0bfive"
        text = "".join(json.dumps({"id": i, "text": said}, ensure_ascii=False) + end for i, end in (("a", "\r\n"), ("b", "\n")))
        self.assertEqual(T.readers.load(text, 5), ({"a": said, "b": said}, [], 0))

    def test_old_approval_keeps_both_readers(self):
        j = {"id": "r1-old", "script": "jobs/old.sh", "status": "finished"}
        self.s.state["jobs"] = [j]
        (self.s.meta / "rounds").mkdir()
        entry = {"script": j["script"], "reading": self.reading}
        T.write_json(self.s.meta / "rounds/001.json", {"round": 1, "summary": {"experiments": [entry]}, "audits": [], "passed": True})
        self.s.switch("gemini", False)
        with mock.patch.object(self.s, "read_job") as job:
            self.s.read_replies()
        plan = job.call_args.args[1]
        self.assertIn("GPT and Gemini", T.readers.about(plan, T.NAMES))
        self.assertIn("Gemini is switched off", str(self.page.needs(self.s, False, T.AIS, [], view.Story())))

    def test_disabled_reader_blocks_precheck(self):
        self.s.switch("gemini", False)
        entry = {"script": "jobs/ink.sh", "reading": self.reading | {"readers": ["gemini", "claude"]}}
        with mock.patch.object(T.precheck, "review", return_value={"wrong": [], "block": []}), \
                mock.patch.object(T.precheck, "run_tests", return_value=[]):
            report = T.precheck.look(T, self.s, "base", "ink", {"experiments": [entry]})
        self.assertIn("switched on", str(report["block"]))

    def test_readers_on_the_card_and_after_approval(self):
        self.reading["question"] = self.reading["question"].replace(" ", "  ", 1)
        job = self.waiting_job(reading=self.reading | {"readers": ["Claude", "GPT"]})
        def card():
            return self.page.look(-1)["jobs"][0]["card"]["reading"]
        self.assertIn("Claude and GPT", card())
        self.s.switch("claude", False)
        line = card()
        self.assertIn("Only GPT", line)
        self.assertIn("wait", line)
        self.assertIn(" ".join(self.reading["question"].split()), line)
        self.assertNotRegex(line, "Claude|Gemini")
        self.s.switch("gpt", False)
        self.assertIn("Neither reader", card())
        self.assertNotRegex(card(), "Claude|GPT|Gemini")
        self.s.switch("gpt", True)
        info = self.run_waiting_job(job, replies=1)
        self.s.take_in(job, info)
        # Even if the round changes after approval, Gemini was never asked.
        rec = self.s.job_record(job)
        rec["summary"]["experiments"][0]["reading"]["readers"] = ["gemini", "gpt"]
        T.write_json(self.s.meta / "rounds/001.json", rec)
        s = T.Study(self.d)
        with mock.patch.object(s, "one_reading", return_value=({"0": "blue"}, "made-up")) as ask, \
                mock.patch.object(T, "too_low", return_value=[]), mock.patch.object(T.time, "sleep", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                s.read_replies()
            ask.assert_not_called()
            self.assertIn("Claude is switched off", T.say.call_args.args[0])
            s.switch("claude", True)
            s.read_replies()
            self.assertCountEqual([c.args[0] for c in ask.call_args_list], ["claude", "gpt"])

    def test_switch_between_reader_batches(self):
        job = self.waiting_job(reading=self.reading | {"most": 25, "readers": ["claude", "gpt"]})
        self.s.take_in(job, self.run_waiting_job(job, replies=25))
        def first(ai, plan, ids, texts):
            self.s.switch("gpt", False)
            return dict.fromkeys(ids, "blue"), "made-up"
        with mock.patch.object(self.s, "one_reading", side_effect=first) as ask, \
                mock.patch.object(self.s, "each", lambda ais, fn: [fn(a) for a in ais]), \
                mock.patch.object(T, "too_low", return_value=[]), mock.patch.object(T.time, "sleep", side_effect=SystemExit):
            with self.assertRaises(SystemExit):
                self.s.read_replies()
            ask.assert_called_once()
            self.assertIn("GPT is switched off", T.say.call_args.args[0])

    def test_approved_readers(self):
        j = {"id": "r1-clue", "status": "finished", "script": "jobs/clue.sh", "files": {"results/r1-clue/ideas.jsonl": "ok"}}
        self.s.state["jobs"] = [j]
        self.s.save()
        (self.s.meta / "rounds").mkdir()
        plan = self.reading | {"readers": ["claude", "gpt"]}
        rec = {"round": 1, "passed": True, "audits": [], "summary": {"experiments": [{"reading": plan, "script": j["script"]}]}}
        T.write_json(self.s.meta / "rounds/001.json", rec)
        f = self.d / next(iter(j["files"]))
        f.parent.mkdir(parents=True)
        f.write_text('{"id":"a","text":"sky"}\n')
        self.s.switch("claude", False)
        self.assertIn("Claude is switched off", str(self.page.needs(self.s, False, T.AIS, [], view.Story())))
        self.s.switch("claude", True)
        with mock.patch.object(self.s, "verified", return_value={j["id"]}), mock.patch.object(self.s, "keep_reading") as saved, \
                mock.patch.object(self.s, "one_reading", return_value=({"a": "blue"}, "made-up")) as ask, \
                mock.patch.object(T, "too_low", return_value=[]):
            self.s.read_replies()
        self.assertEqual({c.args[0] for c in ask.call_args_list}, {"claude", "gpt"})
        self.assertEqual(saved.call_args.args[1]["readings"], [{"id": "a", "Claude": "blue", "GPT": "blue", "result": "blue"}])

    def test_counting_contract(self):
        sample = T.readers.compare(self.reading, {"claude": {"a": "blue"}, "gpt": {"a": "blue"}}, [], 0, T.NAMES, {}, 2)
        for key in sample:
            self.assertIn(f'"{key}"', T.RULES)
        self.assertIn("{reading}", T.RULES)
        self.assertIn('"readers"', T.WORK)

    def copy_study(self, name, ref, bare, into):
        mine = into / name
        mine.mkdir()
        return mine

    def test_counting_precheck(self):
        entry = {"script": "jobs/ink.sh", "reading": self.reading | {"readers": ["claude", "gpt"]},
                 "count": ["python3", "count.py", "{reading}"]}
        def run(*cmd, **kw):
            self.assertEqual(cmd[0][:2], ["protected", "python3"])
            path = Path(cmd[0][-1])
            self.assertEqual(path.name, "reading.json")
            data = T.read_json(path)
            self.assertEqual(data["replies"], len(data["readings"]))
            self.assertEqual(set(data["results"]), {*self.reading["answers"], "unclear"})
            self.assertEqual({x["result"] for x in data["readings"]}, set(data["results"]))
            for x in data["readings"]:
                self.assertEqual(set(x), {"id", "Claude", "GPT", "result"})
            kw["stdout"].write(b"Old output\n" * 400 + b"Counter failed")
            return mock.Mock(returncode=1, wait=lambda **_: 1)
        def protected(argv, folder, out, **kw):
            self.assertFalse(kw.get("internet"))
            self.assertFalse(kw["gpu"])
            return ["protected", *argv]
        with mock.patch.object(T.precheck, "review", return_value={"wrong": [], "block": []}), \
                mock.patch.object(T.precheck, "run_tests", return_value=[]), mock.patch.object(self.s, "copy", side_effect=self.copy_study), \
                mock.patch.object(T, "surroundings", return_value=({}, False)), mock.patch.object(T, "shielded", side_effect=protected), \
                mock.patch.object(T.subprocess, "Popen", side_effect=run) as call:
            report = T.precheck.look(T, self.s, "base", "ink", {"experiments": [entry]})
            self.assertEqual(call.call_count, 1)
            for k in ("block", "wrong"):
                self.assertIn("Counter failed", str(report[k]))
                self.assertLess(len(str(report[k])), 1300)
            self.assertFalse(call.call_args.kwargs["cwd"].exists())

    def test_library_append(self):
        f = self.root / "library.jsonl"
        f.write_bytes(b'{"id":')
        T.add_to_library(str(self.d), "Ink", {"round": 1, "passed": False, "audits": [{"gpt": {"blocking": ["test"]}}]}, None)
        self.assertEqual([x["note"] for x in T.library()], ["test"])

    def test_feed_after_repair(self):
        f = self.s.meta / "feed.jsonl"
        f.write_bytes(b'{"t":1}\n{"t":2}')
        self.page.story.add = mock.Mock()
        self.page.follow(f)
        self.assertEqual(self.page.story.add.call_args_list, [mock.call({"t": 1}), mock.call({"t": 2})])
        T.append(f, {"t": 3})
        self.assertEqual(T.jsonl.read(f, self.page.told)[0], [{"t": 3}])
        f.write_bytes(f.read_bytes() + b'{"a very long field":\n')
        self.page.follow(f)
        T.append(f, {"t": 4})
        self.assertEqual(T.jsonl.read(f, self.page.told)[0], [{"t": 4}])
        self.page.follow(f)
        self.assertEqual([x.args[0]["t"] for x in self.page.story.add.call_args_list], [1, 2, 3, 4])

    def test_pre_marker_setup(self):
        new = self.root / "old"
        T.subprocess.run(["git", "init", "-q", "-b", "main", str(new)], check=True)
        meta = new / ".trio"
        meta.mkdir()
        (meta / "config.toml").write_text(T.CONFIG)
        (meta / "state.json").write_text(json.dumps(self.s.state))
        for name, text in (("BRIEF.md", T.BRIEF), ("LOG.md", "# Log\n\n"), ("CLAIMS.md", "# Claims\n\nNothing established yet.\n")):
            (new / name).write_text(text)
        (new / "unrelated").touch()
        self.assertRaises(SystemExit, T.init, new, None)
        (new / "unrelated").unlink()
        T.init(new, None, listed=False)
        self.assertTrue(T.Study(new).head())

    def test_recheck_after_queue(self):
        self.s.switch("gemini", False)
        self.s.line = mock.Mock(held=False)
        totals = iter([80, 0, 60])
        def limits(ais):
            return {a: [row(available)] for a in ais}
        def join():
            nonlocal available
            available = next(totals)
            self.s.line.held = True
        available = 0
        self.s.line.leave.side_effect = lambda: setattr(self.s.line, "held", False)
        def reset(_):
            nonlocal available
            available = 80
        with mock.patch.object(T, "readings", limits), mock.patch.object(T.time, "sleep", reset), mock.patch.object(self.s, "wait_turn", join):
            # A different study takes the last of the limit while this one waits to rejoin.
            available = next(totals)
            self.s.budget()
        self.assertEqual(available, 60)

    def test_limit_when_second_ai_wakes(self):
        self.s.switch("gemini", False)
        self.s.state["rest"]["gpt"] = time.time() + 300
        left, waited = 0, []
        def rest(_):
            nonlocal left
            if self.s.state["rest"].pop("gpt", None):
                return
            waited.append(T.read_json(self.s.meta / "waits.json")[0]["ai"])
            left = 60
        with mock.patch.object(T.time, "sleep", rest), mock.patch.object(
                T, "readings", side_effect=lambda ais: {a: [row(left if a == "gpt" else 80)] for a in ais}):
            self.s.budget()
        self.assertEqual(waited, ["gpt"])

    def test_usage_pages(self):
        new = self.root / "pages"
        (self.root / "empty/info").mkdir()
        (self.root / "empty/info/exclude").touch()
        T.init(new, None, listed=False)
        h = T.Home(str(new))
        h.limits.refresh = lambda *args: None
        (self.root / "usage.jsonl").write_bytes(b'{"t":1,"s":4,"path":"test"}\n{"name":"\xff')
        with mock.patch.object(T.shutil, "which", return_value=None), mock.patch.object(T, "windows", return_value=None):
            h.this_card = lambda *_: {}
            h.read_memory = lambda: {}
            studio = mock.Mock()
            studio.front.return_value = {"needs": [], "latest": []}
            self.assertIn("usage.jsonl", str(h.front({"/api/studio": studio})["needs"]))
            cards = h.look()
            self.assertFalse(cards["studies"][0].get("missing"))
            self.assertIn("usage.jsonl", str(cards["needs"]))
            needs = T.front.needs(cards["studies"] * 2)
            shared, = [x for x in needs if x.get("shared")]
            self.assertIn("shared usage record", shared["text"])
            self.assertNotIn("jsonl", shared["text"])
            self.assertIn("usage.jsonl", str(h.page().look(-1)["needs"]))
            self.assertIsInstance(h.page().research(), dict)

    def test_two_processes(self):
        def overlap(f, first, second):
            # Let the second writer start after the first has read its copy.
            r, w = os.pipe()
            pid = os.fork()
            if not pid:
                os.close(r)
                read = Path.read_text
                def pause(path, *args, **kw):
                    try:
                        return read(path, *args, **kw)
                    finally:
                        if path == f:
                            os.write(w, b"1")
                            time.sleep(.1)
                try:
                    with mock.patch.object(Path, "read_text", pause):
                        first()
                except BaseException:
                    os._exit(1)
                os._exit(0)
            os.close(w)
            try:
                self.assertEqual(os.read(r, 1), b"1")
                second()
            finally:
                os.close(r)
                self.assertEqual(os.waitpid(pid, 0)[1], 0)
        overlap(self.s.meta / "config.toml", lambda: self.s.set_option("archive", True),
                lambda: self.s.set_option("cheaper", False))
        self.assertTrue(self.s.option("archive"))
        self.assertFalse(self.s.option("cheaper"))
        f = self.root / "spend.json"
        overlap(f, lambda: T.allow("claude", "Week", [row(3, "Week")]), lambda: T.allow("gpt", "5-hour", [row(7)]))
        self.assertEqual(set(T.read_json(f)), {"claude Week", "gpt 5-hour"})

    def test_counting_command(self):
        # Run only this invented probe in place of the protected runner. Never run study code here.
        entry = {"script": "jobs/ink.sh", "reading": dict(self.reading), "count": ["counter", "{reading}"]}
        def probe(argv, folder, out, **kw):
            self.assertEqual((argv[0], kw), ("counter", {"gpu": False}))
            return [sys.executable, "-I", "-B", "-c",
                    'import json,sys; x=json.load(open(sys.argv[1])); assert x["replies"]==4 and x["readings"][0]["GPT"]=="red"', argv[1]]
        with mock.patch.object(T, "surroundings", return_value=({}, False)), mock.patch.object(T, "shielded", side_effect=probe), \
                mock.patch.object(T.precheck, "review", return_value={"wrong": [], "block": []}), \
                mock.patch.object(T.precheck, "run_tests", return_value=[]), mock.patch.object(self.s, "copy", side_effect=self.copy_study) as copy:
            report = T.precheck.look(T, self.s, "base", "ink", {"experiments": [entry]})
            copy.assert_called_once_with("trio-count", "ink", bare=True, into=mock.ANY)
            self.assertEqual(report["block"], [])
            entry["count"] = ["counter", "missing"]
            self.assertIn("{reading}", str(T.precheck.look(T, self.s, "base", "ink", {"experiments": [entry]})["block"]))
            self.assertEqual(copy.call_count, 1)

    def test_limits_without_window_times(self):
        # The old file records when the request started, even if it kept an earlier reading.
        now = time.time()
        f = self.root / "limits.json"
        T.write_json(f, {"gpt": {"tried": now, "at": now - 60, "rows": [row(0)]}})
        def late(ai):
            fake.last[ai] = {"tried": now - 30, "at": now - 30, "failed": False, "rows": [row(95)]}
        with mock.patch.object(T, "Limits") as factory:
            fake = factory.return_value
            fake.last = {}
            fake.read.side_effect = late
            T.readings(["gpt"], 0)
        self.assertEqual(T.read_json(f)["gpt"]["rows"], [row(0)])

    def test_limit_windows(self):
        f = self.root / "limits.json"
        now = time.time()
        def arrive(ai):
            T.write_json(f, {ai: {"tried": now, "at": now, "rows": [row(0, "Week"), row(75)],
                                   "windows": {"Week": now, "5-hour": now - 60}}})
            fake.last[ai] = {"tried": now - 20, "at": now - 20, "failed": False,
                             "rows": [row(90, "Week"), row(0)]}
        with mock.patch.object(T, "Limits") as factory:
            fake = factory.return_value
            fake.last = {}
            fake.read.side_effect = arrive
            got = T.readings(["gpt"])
            self.assertEqual({r["name"]: r["left"] for r in got["gpt"]}, {"Week": 0, "5-hour": 0})
            self.assertEqual(T.read_json(f)["gpt"]["tried"], now)

    def test_late_independent_window(self):
        now = time.time()
        def result(start, *rows):
            return {"gpt": {"tried": start, "at": start, "rows": list(rows), "failed": False}}
        T.save_limits(result(now, row(90), row(None, "Week")))
        got = T.save_limits(result(now - 5, row(20), row(0, "Week")))
        self.assertEqual({r["name"]: r["left"] for r in got["gpt"]["rows"]}, {"5-hour": 90, "Week": 0})
        self.assertEqual(T.too_low(["gpt"])[0]["row"], "Week")

    def test_limit_warning_shared_with_page(self):
        now = time.time()
        def result(start, left):
            return {"tried": start, "at": start, "rows": [row(left)], "failed": False}
        T.save_limits({"gpt": result(now - 90, 77)})
        limits = self.page.limits
        limits.fetch.side_effect = lambda a: result(now - 30, 0)
        with mock.patch.object(T.threading, "Thread", side_effect=lambda target, args=(), **kw: mock.Mock(start=lambda: target(*args))):
            limits.refresh("gpt")
            self.assertEqual(T.too_low(["gpt"])[0]["left"], 0)
            T.save_limits({"gpt": result(now, 1)})
            limits.refresh("gpt", 300)
            self.assertEqual(limits.last["gpt"]["rows"][0]["left"], 1)
            limits.fetch.assert_called_once_with("gpt")

    def test_failed_after_good_read(self):
        now = time.time()
        T.save_limits({"gpt": {"tried": now - 60, "failed": False, "rows": [row(88), row(70, "Week")]}})
        got = T.save_limits({"gpt": {"tried": now, "failed": True}})["gpt"]
        self.assertEqual(T.too_low(["gpt"])[0]["row"], "unknown")
        self.assertFalse(got.get("rows") and time.time() - got["at"] < 3600)
        self.assertNotIn("gpt", T.five_left())
        self.assertIn("again", got)

    def test_fresh_floor_overrides_old_question(self):
        now = time.time()
        T.write_json(self.s.meta / "waits.json", [{"ai": "gpt", "row": "Week", "left": 9, "resets": None, "text": "Low"}])
        T.write_json(self.root / "limits.json", {"gpt": {"tried": now, "at": now, "rows": [row(9, "Week"), row(1)]}})
        need, = self.page.needs(self.s, True, T.AIS, [], view.Story())
        self.assertEqual([x.get("how") for x in need["ask"]], ["leave"])
        self.assertRaises(ValueError, self.page.do, {"do": "once", "ai": "gpt", "row": "Week", "how": "use"})
        self.assertFalse((self.s.meta / "once.json").exists())

    def test_old_exception_after_reset(self):
        now = time.time()
        T.allow("gpt", "Week", [row(8, "Week", now + 900)])
        after = row(10, "Week", now + 7 * 86400)
        T.write_json(self.root / "limits.json", {"gpt": {"tried": now, "at": now, "rows": [after]}})
        self.assertFalse(T.allowed("gpt", after))
        self.assertEqual(T.Home(None).plan()["exceptions"], [])

    def test_missing_limits_old_reader(self):
        with mock.patch.object(T, "Limits") as factory:
            fake = factory.return_value
            fake.last = {"gpt": {"tried": time.time(), "at": time.time(), "failed": False, "rows": [row(None), row(None, "Week")]}}
            T.readings(["gpt"])
            x = T.read_json(self.root / "limits.json")["gpt"]
            # The earlier reader uses this condition before returning rows.
            self.assertFalse(x.get("rows") and time.time() - x["at"] < 3600)
            self.assertIn("again", x)


def row(left, name="5-hour", resets=None):
    return {"name": name, "left": left, "resets": resets}


if __name__ == "__main__":
    unittest.main()
