"""Small offline checks for the page's repeated reads."""
from concurrent.futures import ThreadPoolExecutor
import email.message
import io
import json
from pathlib import Path
from types import SimpleNamespace
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import clean
import trio


class Protection(unittest.TestCase):
    def setUp(self):
        clean.KEPT.clear()
        self.addCleanup(clean.KEPT.clear)
        self.files = {"one.sh": "python3 a.py", "two.sh": "python3 b.py",
                      "a.py": "import other", "other.py": "", "b.py": ""}
        self.read = self.enterContext(mock.patch.object(clean, "code_of", return_value=self.files))

    def study(self, path="one", script="one.sh"):
        s = mock.Mock(dir=path)
        s.head.return_value = "first"
        s.waiting.return_value = [{"id": "test", "script": script}]
        s.running.return_value = []
        return s

    def locked(self, s, file="other.py"):
        return clean.locked(s, {"place": file + ":2"})

    def test_alternating_studies_and_eviction(self):
        a, b = self.study(), self.study("two", "two.sh")
        for _ in range(3):
            self.assertTrue(self.locked(a))
            self.assertFalse(self.locked(b))
        self.assertEqual(self.read.call_count, 2)
        for i in range(clean.KEPT_LIMIT - 1):
            self.assertTrue(self.locked(self.study(str(i))))
        self.assertEqual(len(clean.KEPT), clean.KEPT_LIMIT)
        self.assertFalse(self.locked(b))
        self.assertEqual(self.read.call_count, clean.KEPT_LIMIT + 1)
        self.assertTrue(self.locked(a))
        self.assertEqual(self.read.call_count, clean.KEPT_LIMIT + 2)

    def test_revision_scripts_and_dependencies(self):
        s = self.study()
        self.assertTrue(self.locked(s))
        s.head.return_value = "second"
        self.assertTrue(self.locked(s))
        self.read.assert_called_with(s, "second")
        self.files["a.py"] = ""
        s.head.return_value = "third"
        self.assertFalse(self.locked(s))
        s.waiting.return_value[0]["script"] = "two.sh"
        self.assertTrue(self.locked(s, "b.py"))
        job = {"id": "more", "script": "one.sh"}
        s.waiting.return_value.append(job)
        self.assertTrue(self.locked(s, "a.py"))
        s.waiting.return_value.pop()
        self.assertFalse(self.locked(s, "a.py"))
        s.running.return_value = [(job, {})]
        self.assertTrue(self.locked(s, "a.py"))
        job["script"] = "two.sh"
        self.assertFalse(self.locked(s, "a.py"))
        s.waiting.return_value.clear()
        s.running.return_value.clear()
        self.assertFalse(self.locked(s, "b.py"))

    def test_failed_or_moving_read_stays_locked(self):
        s = self.study()
        self.read.side_effect = OSError()
        self.assertTrue(self.locked(s, "b.py"))
        self.assertFalse(clean.KEPT)
        def change(study, ref):
            study.head.return_value = "next"
            return self.files
        self.read.side_effect = change
        self.assertTrue(self.locked(s, "b.py"))
        self.assertFalse(clean.KEPT)
        self.assertFalse(self.locked(s, "b.py"))

    def test_concurrent_checks(self):
        s, barrier = self.study(), threading.Barrier(2)
        def check(file):
            barrier.wait(timeout=5)
            return self.locked(s, file)
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(list(pool.map(check, ["a.py", "b.py"])), [True, False])
        self.assertEqual(self.read.call_count, 1)

    def test_script_changes_while_checking_cached_commit(self):
        s = self.study()
        self.assertFalse(self.locked(s, "b.py"))
        def moved():
            s.waiting.return_value[0]["script"] = "two.sh"
            return "first"
        s.head.side_effect = moved
        self.assertTrue(self.locked(s, "b.py"))
        self.assertTrue(self.locked(s, "b.py"))
        self.assertEqual(self.read.call_count, 2)


class Answers(unittest.TestCase):
    def setUp(self):
        self.cache = trio.PageAnswers()

    def test_shared_then_expires(self):
        started, release = threading.Event(), threading.Event()

        def slow():
            started.set()
            self.assertTrue(release.wait(5))
            return {"tables": {"queue": []}}
        make = mock.Mock(side_effect=slow)
        with mock.patch.object(trio.time, "monotonic", return_value=0) as clock, ThreadPoolExecutor(2) as pool:
            one = pool.submit(self.cache.get, "/front", make, True)
            self.assertTrue(started.wait(5))
            two = pool.submit(self.cache.get, "/front", make, True)
            release.set()
            self.assertEqual(one.result(), two.result())
            self.assertEqual(one.result(), self.cache.get("/front", make, True))
            make.assert_called_once()
            clock.return_value = 2.1
            self.assertEqual(one.result(), self.cache.get("/front", make, True))
            self.assertEqual(make.call_count, 2)

    def test_no_old_result_after_save_or_error(self):
        def old():
            self.cache.clear()
            self.cache.get("/front", new, True)
            return {"tables": {"queue": []}, "question": "old"}
        new = mock.Mock(return_value={"tables": {"queue": []}})
        before = self.cache.get("/front", old, True)
        after = self.cache.get("/front", new, True)
        self.assertNotEqual(before, after)
        new.assert_called_once()
        bad = mock.Mock(side_effect=OSError())
        self.assertRaises(OSError, self.cache.get, "/home", bad, True)
        self.assertEqual(self.cache.get("/home", new, True), after)

    def test_late_times_change_only_when_shown(self):
        def response(t):
            e = {"over": True, "late": [t, t + 300]}
            return {"studies": [{"ends": e, "story": {"ends": e}}],
                    "tables": {"queue": [{"now": [{"round_end": e, "until": t}]}]}}
        def page(t):
            self.cache.clear()
            body, tag = self.cache.get("/home", lambda: response(t), True)
            self.assertEqual(json.loads(body), response(t))
            return tag
        self.assertEqual(page(481), page(489))
        self.assertNotEqual(page(600), page(601))

    def test_cleanup_clock_and_question(self):
        def page(t, now=400, question="ask"):
            times = [t, t + 60]
            board = {"run": {"end": times}, "now": {"end": times}}
            task = {"clean_end": times, "until": times[1]}
            data = {"studies": [{"board": board}], "needs": [question],
                    "tables": {"queue": [{"now": [task]}]}}
            self.cache.clear()
            with mock.patch.object(trio.time, "time", return_value=now):
                body, tag = self.cache.get("/home", lambda: data, True)
            self.assertEqual(json.loads(body), data)
            return tag
        self.assertEqual(page(481), page(489))
        self.assertNotEqual(page(481), page(481, now=452))
        self.assertNotEqual(page(449), page(450))
        self.assertNotEqual(page(481), page(481, question="new"))


class PageReads(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(trio.temporary.directory(area="local", tests=True))
        self.enterContext(mock.patch.dict(trio.os.environ, TRIO_HOME=str(self.root)))
        self.enterContext(mock.patch.object(trio.Limits, "refresh"))
        self.enterContext(mock.patch.object(trio.Limits, "read", side_effect=AssertionError("offline")))

    def test_batch_reads_whole_blobs(self):
        s = mock.Mock()
        tree = "100644 blob a 3\tone.sh\n100644 blob b 1\ttwo.py\n"
        stream = b"a blob 3\nx\r\n\nb blob 1\ny\n"
        s.git.side_effect = [tree, stream, tree, stream[:-1], tree, stream[1:]]
        self.assertEqual(clean.code_of(s), {"one.sh": "x\n", "two.py": "y"})
        s.git.assert_called_with("cat-file", "--batch", batch=b"a\nb\n")
        for _ in range(2):
            self.assertRaises(ValueError, clean.code_of, s)

    def test_usage_read_once_and_append(self):
        f = self.root / "usage.jsonl"
        trio.append(f, {"t": 1, "drops": {"gpt": 3}})
        with mock.patch.object(trio.jsonl, "stream", wraps=trio.jsonl.stream) as stream:
            self.assertEqual(trio.usual_drop("gpt"), 3)
            trio.takes(["gpt"])
            trio.used_by()
            trio.round_cost({})
            stream.assert_called_once_with(f)
            trio.append(f, {"t": 2, "drops": {"gpt": 7}})
            self.assertEqual(trio.usual_drop("gpt"), 7)
            f.write_bytes(f.read_bytes().replace(b"7", b"9"))
            self.assertEqual(trio.usual_drop("gpt"), 9)
            self.assertEqual(stream.call_count, 3)

    def server(self):
        # Exercise the actual handler and headers without a network or background services.
        with mock.patch.object(trio, "Server", lambda addr, h: SimpleNamespace(handler=h, server_port=1234)), \
                mock.patch.object(trio.credit_link, "Page"), mock.patch.object(trio.credit, "closed"), \
                mock.patch.object(trio.secrets, "token_urlsafe", return_value="key"), \
                mock.patch.object(trio.workspaces.Studio, "resume"):
            return trio.make_server(None, ports=[0])[0]

    def request(self, path, tag="", post=None, key="key"):
        h = object.__new__(self.s.handler)
        h.server, h.path = self.s, path
        h.command = "POST" if post else "GET"
        h.requestline, h.request_version = h.command + " " + path, h.protocol_version
        h.headers = email.message.Message()
        h.headers["Host"] = f"{trio.HOST}:1234"
        h.headers["Cookie"] = "trio_1234=key"
        h.headers["X-Trio-Key"] = key
        h.headers["If-None-Match"] = tag
        body = json.dumps(post).encode()
        h.headers["Content-Length"] = str(len(body))
        h.rfile, h.wfile = io.BytesIO(body), io.BytesIO()
        (h.do_POST if post else h.do_GET)()
        headers, body = h.wfile.getvalue().split(b"\r\n\r\n", 1)
        status, fields = headers.split(b"\r\n", 1)
        return int(status.split()[1]), email.message_from_bytes(fields).get("ETag"), body

    def test_poll_headers_library_and_post(self):
        self.s = self.server()
        h = self.s.house
        h.look = lambda **_: {"tables": {"queue": []}, "library": h.library()}
        h.front = lambda apps: {"tables": {"queue": []}, "question": bool(h.library())}
        seen_apps = []
        h.choices = lambda apps=None: seen_apps.append(apps) or {"settings": True}
        trio.append(self.root / "library.jsonl", dict(id="one", path="plot", study="Plot", title="Grid", note="An entry"))
        self.assertEqual(self.request("/library?poll=1", key="wrong")[0], 403)
        self.assertEqual(json.loads(self.request("/front?settings=1")[2]), {"settings": True})
        self.assertEqual(len(seen_apps), 1)
        self.assertIsInstance(seen_apps[0], dict)
        tags = {}
        for path in ("/front", "/home", "/library"):
            status, tags[path], body = self.request(path + "?poll=1")
            self.assertEqual(status, 200)
            self.assertEqual(self.request(path + "?poll=1", tags[path]), (304, tags[path], b""))
        summary = json.loads(self.request("/home?poll=1")[2])
        self.assertEqual(summary["library"], {"length": 1, "tag": tags["/library"]})
        summary["library"] = json.loads(body)
        self.assertEqual(summary, json.loads(self.request("/home")[2]))
        self.assertEqual(self.request("/do", post={"do": "library-out", "id": "one"})[0], 200)
        for path, tag in tags.items():
            status, changed, body = self.request(path + "?poll=1", tag)
            self.assertEqual(status, 200)
            self.assertNotEqual(tag, changed)
        self.assertEqual(json.loads(body), [])
        self.assertEqual(self.request("/do", post={"do": "library-in", "id": "one"})[0], 200)
        self.assertEqual(self.request("/library?poll=1")[1], tags["/library"])

    def test_study_address_without_cards(self):
        self.s = self.server()
        self.s.house.look = mock.Mock(side_effect=AssertionError("should not read cards"))
        path = str(self.root / "plot")
        trio.write_json(self.root / "studies.json", [dict(name="Plot", path=path)])
        one = trio.study_id(path)
        self.assertIn(f'"{one} {one}".split', self.request("/studies")[2].decode())
        trio.write_json(self.root / "studies.json", [dict(name="Plot", path=path), dict(name="Lot", path=path+"2")])
        self.assertIn(f'"all {one} ', self.request("/studies")[2].decode())

    def test_front_skips_unused_home_work_for_idle_studies(self):
        sdir = self.root / "pebbles"
        trio.init(sdir, None)
        s = trio.Study(sdir)
        (s.meta / "rounds").mkdir(exist_ok=True)
        (sdir / "BRIEF.md").write_text("# Brief\n\n## Question\nDoes light speed sprouting?\n")
        trio.write_json(s.meta / "rounds" / "001.json", {
            "round": 1, "lead": "claude", "passed": True, "accepted": False, "rules": 2, "rule": "full",
            "began": 100.0, "commit": s.head(), "proposals": [{"by": "claude", "proposal": {"title": "First", "plan": "x"}}],
            "audits": [{"gpt": {"verdict": "pass", "blocking": [], "minor": [], "checked": ["code"]}}],
            "summary": {"did": "Checked trays.", "plain_summary": "Checked trays.", "answer": "", "findings": [], "experiments": []},
            "problems": [],
        })
        (s.meta / "feed.jsonl").write_text(json.dumps({"who": "trio", "t": 100, "at": "12:00", "text": "round 1: passed"}) + "\n")
        s.state["round"] = 1
        s.save()
        trio.write_json(self.root / "studies.json", [{"name": "Pebbles", "path": str(sdir)}])
        house = trio.Home(None)
        with mock.patch.object(house, "read_memory", return_value={"use": "Quiet."}), \
                mock.patch.object(house, "work", side_effect=AssertionError("Home.front should not call Home.work")), \
                mock.patch.object(house, "times", side_effect=AssertionError("Home.front should not read all feeds")), \
                mock.patch.object(trio.idle, "preview", side_effect=AssertionError("Home.front should not preview cleanups")), \
                mock.patch.object(trio.Page, "follow", side_effect=AssertionError("Idle passed study should not parse cold feed")):
            out = house.front({})
        self.assertEqual([x["name"] for x in out["studies"]], ["Pebbles"])


if __name__ == "__main__":
    unittest.main()
