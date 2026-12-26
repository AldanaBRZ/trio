"""Offline Studio tests. No provider, account or real workspace is used."""
import contextlib
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import studio
import workspaces


def film(title="A film"):
    return dict(title=title, brief="Explain a clock", languages="EN and ES", audience="Students",
                seconds=10, format="9:16", team=list(studio.TEAM), notes="private screening note",
                cut=dict(hook="Time", shots=[dict(seconds=10, shot="Hands", voice="Tik", fx="Tock")],
                         music="Silence", question="What changed?"))


class StudioTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.calls = []
        self.checks = []
        self.service = studio.Studio(self.root / "studio", self.fake, dict.fromkeys(studio.TEAM, {"model": "demo"}),
                                     lambda _: contextlib.nullcontext(), lambda _: contextlib.nullcontext(),
                                     lambda team: self.checks.append(tuple(team)))
        self.addCleanup(self.service.close)
        self.p = self.service.do({"do": "create", "film": film()})["film"]
        self.ident = self.p["id"]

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
        self.assertIn("/", pages)
        self.assertIn("/studio", pages)
        for url, page in pages.items():
            self.assertEqual(page.count('aria-current="page"'), 1)
            self.assertIn('href="' + url + '"', page)
            self.assertIn("Trio Studio", page)
            self.assertIn("Trio Research", page)
            self.assertNotIn("{{SWITCHER}}", page)
            self.assertNotIn("{{LINKS}}", page)
        self.assertIn('id="surekeep"', pages["/"])
        self.assertIn('id="included"', pages["/studio"])


class Integration(unittest.TestCase):
    """Run on Trio's normal Linux or WSL2 host."""
    def setUp(self):
        import trio
        self.t = trio
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, TRIO_HOME=tmp.name)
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

    def test_fail_closed_before_work(self):
        t = self.t
        good = [{"name": "5-hour", "left": 85}, {"name": "Week", "left": 86}]
        data = {"rows": good}
        def refresh(obj, ai):
            obj.last[ai] = data
        with patch.object(t.Limits, "read", refresh):
            t.workspace_budget(["gemini"])
            for data in [{}, {"failed": True, "rows": good}, {"rows": good[:1]},
                         {"rows": [good[0], {"name":"Week","left":20}]}]:
                with self.assertRaises(ValueError):
                    t.workspace_budget(["gemini"])
            with patch.object(t.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, '{"authMethod":"api_key"}')):
                with self.assertRaises(ValueError):
                    t.workspace_budget(["claude"])
            with patch.object(t, "codex_server", return_value=contextlib.nullcontext(
                    lambda *a: {"account": {"type": "chatgpt"}})):
                for balance in [5, None]:
                    data = {"rows": good, "balance": balance}
                    with self.assertRaises(ValueError):
                        t.workspace_budget(["gpt"])
                data = {"rows": good, "balance": 0}
                t.workspace_budget(["gpt"])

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

    def test_same_login_separate_api(self):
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
        self.assertEqual(fetch("/api/studio", key | {"Host": "invalid"})[0], 403)
        reply = fetch("/api/studio", key, {"do": "create", "film": film()})
        self.assertEqual(reply[0], 200, reply[2])
        self.assertEqual(json.loads(fetch("/api/studio", key)[2])["films"][0]["title"], "A film")
        self.assertEqual(srv.house.listed(), [])
        self.assertEqual(fetch("/api/studio", key, {"do": "new-study"})[0], 400)
        self.assertEqual(fetch("/api/studio", key, {"do": "pitch", "id": "../"})[0], 400)


if __name__ == "__main__":
    unittest.main()
