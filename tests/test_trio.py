"""Tests with stand-ins for claude, codex and agy. Run: python3 tests/test_trio.py"""
import http.client, importlib.util, json, os, shutil, signal, subprocess, sys, tempfile
import threading, time, unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = next(p for p in (HERE.parent / "trio.py", HERE.parent / "trio_new.py") if p.exists())
FAKE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys, time
from pathlib import Path
me = {"claude": "claude", "codex": "gpt", "agy": "gemini"}[Path(sys.argv[0]).name]
a, ctl = sys.argv, Path(os.environ["FAKE"])
if (ctl / "nolimits").exists() and ("/usage" in a or "usage" in a or "app-server" in a): sys.exit(1)
if "/usage" in a: print(json.dumps({"result": "x\n\nCurrent session: 30% used · 90m of 5h · resets Jan 5, 4:20pm (America/New_York)\nCurrent week (all models): 40% used · resets Jan 8, 3pm (America/New_York)\nCurrent week (Fable): 75% used\n"})); sys.exit()
if a[1:2] == ["usage"]: print(json.dumps({"buckets": [{"id": "3p-5h", "remaining_fraction": 1}, {"id": "gemini-weekly", "remaining_fraction": 0.75, "reset_time": "2027-01-15T12:00:00Z"}, {"id": "gemini-5h", "remaining_fraction": 0.5}]})); sys.exit()
if a[1:2] == ["app-server"]:
    n = 0
    for line in sys.stdin:
        d = json.loads(line)
        if "id" not in d: continue
        n += 1
        print(json.dumps({"id": d["id"], "result": {"rateLimits": {"primary": {"usedPercent": 70 if n > 2 else 0, "windowDurationMins": 10080, "resetsAt": 1800000000}, "secondary": None, "credits": {"hasCredits": True, "balance": "12000.0"}}, "rateLimitResetCredits": {"availableCount": 3, "credits": [{"status": "available", "expiresAt": None}, {"status": "available", "expiresAt": 1800100000}, {"status": "used", "expiresAt": 1}, {"status": "available", "expiresAt": 1800050000}]}}}), flush=True)
    sys.exit()
flag = {"claude": "--resume", "gpt": "resume", "gemini": "--conversation"}[me]
sid = a[a.index(flag) + 1] if flag in a else None
with open(ctl / "calls", "a") as f: f.write(json.dumps({"ai": me, "resume": sid, "argv": a}) + "\n")
if any(k.endswith("API_KEY") for k in os.environ): sys.exit("key leaked")
def out(d): print(json.dumps(d), flush=True)
s = sid or me + "-1"
if sid and (ctl / "noresume").exists(): print("no such session", file=sys.stderr); sys.exit(1)
if (ctl / ("fail-" + me)).exists(): print("plan limit", file=sys.stderr); sys.exit(1)
def text(t):
    if me == "claude": out({"type": "assistant", "session_id": s, "message": {"content": [{"type": "text", "text": t}, {"type": "tool_use", "name": "Bash", "input": {"command": "ls"}}]}})
    elif me == "gpt": out({"type": "item.completed", "item": {"type": "agent_message", "text": t}}); out({"type": "item.started", "item": {"type": "command_execution", "command": "ls"}})
    else: out({"event": "step_update", "step_update": {"state": "ACTIVE", "text_delta": t}}); out({"event": "step_update", "step_update": {"state": "DONE", "text_delta": ""}})
if me == "claude": out({"type": "system", "session_id": s})
elif me == "gpt": out({"type": "thread.started", "thread_id": s})
else: out({"event": "init", "conversation_id": s})
print("not json", flush=True); out({"type": "odd", "item": 3, "step_update": None})
text("hello from " + me)
task = Path("_trio/TASK.md").read_text()
(ctl / ("task-" + me)).write_text(task)
phase = "reply" if "Answer each objection" in task else "rescore" if "final score, 0 to 10" in task else "other"
(ctl / f"seen-{me}-{time.time_ns()}").write_text(json.dumps({"ai": me, "phase": phase, "files": {p.name: p.read_text() for p in Path("_trio").iterdir()}, "tree": sorted(str(p) for p in Path(".").rglob("*"))}))
if (ctl / f"fail-{me}-{phase}").exists(): sys.exit("plan limit")
if (ctl / ("hang-" + me)).exists() and not sid and "PLEASE" not in task:
    k = subprocess.Popen(["sleep", "300"]); (ctl / ("kid-" + me)).write_text(str(k.pid)); time.sleep(300)
if "single most valuable" in task or "research question in AI" in task: r = {"title": {"claude": "Alpha", "gpt": "Beta", "gemini": "Gamma"}[me], "plan": "p", "why": "w", "could_fail_because": "c", "needs_human": None}
elif phase == "reply": r = {"replies": [{"review": "R1", "answer": "conceded"}, "odd"], "plan": "better plan" if me == "gemini" else None}
elif phase == "rescore": r = {"scores": [{"id": p["id"], "score": 9 if p["proposal"]["title"] == "Gamma" else 5, "why": "good evidence"} for p in json.load(open("_trio/discussion.json"))] + [{"id": "P9", "score": 10}, 7, {"id": "P1", "score": 99}]}
elif "Score 0-10" in task: r = {"reviews": [{"id": p["id"], "score": 5, "strongest_objection": "o"} for p in json.load(open("_trio/proposals.json"))]}
elif "Try to break it" in task and (ctl / "block").exists() and me == "gemini" and not (ctl / "blocked").exists(): (ctl / "blocked").touch(); r = {"verdict": "block", "checked": ["ran it"], "blocking": ["seed is wrong"], "minor": []}
elif "Try to break it" in task: r = {"verdict": "pass", "checked": [], "blocking": [], "minor": []}
else:
    Path("jobs").mkdir(exist_ok=True); Path("jobs/pilot.sh").write_text("echo 42 > $TRIO_OUT/n\n"); Path("BRIEF.md").write_text("hacked"); r = {"summary": "did it"}
r = json.dumps(r)
if me == "claude": out({"type": "result", "session_id": s, "is_error": False, "result": r})
elif me == "gpt": Path(a[a.index("-o") + 1]).write_text(r)
else: out({"event": "result", "result": {"status": "SUCCESS", "response": r}})
'''


def alive(pid):
    try:
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[0] != "Z"
    except OSError:
        return False


class Base(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t, True)
        (self.t / "bin").mkdir(); (self.t / "ctl").mkdir()
        for n in ("claude", "codex", "agy"):
            (self.t / "bin" / n).write_text(FAKE); (self.t / "bin" / n).chmod(0o755)
        self.env = os.environ | {"PATH": f"{self.t}/bin:{os.environ['PATH']}",
                                 "FAKE": str(self.t / "ctl"), "OPENAI_API_KEY": "x"}
        self.d, self.ctl = self.t / "study", self.t / "ctl"
        self.cli("init"); (self.d / "BRIEF.md").write_text("a question")

    def cli(self, cmd, *a, ok=True):
        p = subprocess.run([sys.executable, SRC, cmd, self.d, *a], env=self.env, text=True,
                           capture_output=True, timeout=60)
        if ok: self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        return p.stdout + p.stderr

    def start(self, *a):
        p = subprocess.Popen([sys.executable, "-u", SRC, a[0], self.d, *a[1:]], env=self.env,
                             text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.stdout.close(), p.wait()))
        return p

    def until(self, fn, secs=20):
        end = time.time() + secs
        while time.time() < end:
            if x := fn(): return x
            time.sleep(0.1)
        self.fail("waited too long")

    def calls(self): return [json.loads(x) for x in (self.ctl / "calls").read_text().splitlines()]
    def kid(self, ai): return int(self.until(lambda: (self.ctl / f"kid-{ai}").exists() and (self.ctl / f"kid-{ai}").read_text()))
    def state(self): return json.loads((self.d / ".trio/state.json").read_text())


class Loop(Base):
    def test_round_job_and_protected_files(self):
        self.cli("run", "--rounds", "1")
        s = self.state(); self.assertEqual((s["round"], s["jobs"][0]["status"]), (1, "waiting"))
        self.assertEqual((self.d / "BRIEF.md").read_text(), "a question")
        self.cli("approve", "r1-pilot")
        self.assertEqual((self.d / "results/r1-pilot/n").read_text(), "42\n")
        feed = (self.d / ".trio/feed.jsonl").read_text()
        for w in ("hello from claude", "hello from gpt", "hello from gemini", "> Bash", "> ls"): self.assertIn(w, feed)
        (self.d / "results/r1-pilot/n").write_text("43")
        self.assertIn("no longer what", self.cli("run", ok=False))

    def test_sandbox_flags(self):
        self.cli("pitch"); by = {c["ai"]: " ".join(c["argv"]) for c in self.calls()}
        self.assertIn('"failIfUnavailable": true', by["claude"]); self.assertIn("-s workspace-write", by["gpt"]); self.assertIn("--sandbox", by["gemini"])

    def nudge(self, ai):
        (self.ctl / f"hang-{ai}").touch(); p = self.start("pitch"); kid = self.kid(ai)
        self.assertIn("sent", self.cli("say", "PLEASE look", "--to", ai))
        self.assertEqual(p.wait(30), 0)
        res = [c for c in self.calls() if c["resume"]]
        self.assertEqual([(c["ai"], c["resume"]) for c in res], [(ai, f"{ai}-1")])
        self.assertTrue(any("PLEASE look" in x for x in res[0]["argv"])); self.assertFalse(alive(kid))
        self.assertIn("PLEASE look", (self.ctl / f"task-{ai}").read_text())
        for o in {"claude", "gpt", "gemini"} - {ai}: self.assertNotIn("PLEASE", (self.ctl / f"task-{o}").read_text())
    def test_nudge_claude(self): self.nudge("claude")
    def test_nudge_gpt(self): self.nudge("gpt")
    def test_nudge_gemini(self): self.nudge("gemini")

    def test_nudge_when_resume_fails(self):
        (self.ctl / "hang-gpt").touch(); (self.ctl / "noresume").touch(); p = self.start("pitch"); self.kid("gpt")
        self.cli("say", "PLEASE look", "--to", "gpt"); self.assertEqual(p.wait(30), 0)
        self.assertIn("Beta", (self.d / "PITCHES.md").read_text())

    def test_off_midstep_and_second_run_refused(self):
        (self.ctl / "hang-claude").touch(); p = self.start("run", "--rounds", "1"); kid = self.kid("claude")
        self.assertIn("already working", self.cli("run", ok=False))
        self.cli("off", "claude"); self.assertEqual(p.wait(30), 0); self.assertFalse(alive(kid))
        self.assertEqual(self.state()["round"], 1); self.assertNotIn("claude", self.state()["rest"])

    def test_needs_two_then_on(self):
        self.cli("off", "claude"); self.cli("off", "gpt"); p = self.start("pitch")
        self.until(lambda: "two AIs are needed" in ((self.d / ".trio/feed.jsonl").read_text() if (self.d / ".trio/feed.jsonl").exists() else ""))
        self.assertFalse((self.ctl / "calls").exists()); self.cli("on", "gpt"); self.assertEqual(p.wait(30), 0)

    def test_limit_rests_then_on_wakes(self):
        (self.ctl / "fail-gpt").touch(); self.cli("pitch"); self.assertIn("gpt", self.state()["rest"])
        (self.ctl / "fail-gpt").unlink(); self.cli("on", "gpt"); self.cli("pitch"); self.assertNotIn("gpt", self.state()["rest"])

    def test_closing_stops_the_ais(self):
        for a in ("claude", "gpt", "gemini"): (self.ctl / f"hang-{a}").touch()
        p = self.start("run"); kids = [self.kid(a) for a in ("claude", "gpt", "gemini")]
        p.send_signal(signal.SIGHUP); p.wait(30); self.until(lambda: not any(map(alive, kids)))

    def rec(self, n=1): return json.loads((self.d / f".trio/rounds/{n:03}.json").read_text())

    def test_discussion_decides_and_hides_names(self):
        self.cli("run", "--rounds", "1"); rec = self.rec(); top = rec["proposals"][0]
        self.assertEqual((rec["lead"], top["first_score"], top["score"]), ("gemini", 5, 9))
        self.assertEqual((top["first_plan"], top["proposal"]["plan"]), ("p", "better plan"))
        log = (self.d / "LOG.md").read_text(); self.assertIn("Gamma: 5.0 to 9.0, plan adjusted", log); self.assertIn("changed which one won", log)
        seen = [json.loads(p.read_text()) for p in self.ctl.glob("seen-*")]; phases = [x["phase"] for x in seen]
        self.assertEqual((phases.count("reply"), phases.count("rescore")), (3, 3))
        for x in seen:
            for name, text in x["files"].items():
                if name != "TASK.md":
                    for ai in ("claude", "gpt", "gemini"): self.assertNotIn(ai, text.lower(), name)
            self.assertFalse([p for p in x["tree"] if "talk.jsonl" in p or ".trio" in p])
        chosen = [json.loads(x["files"]["chosen.json"])["plan"] for x in seen if "chosen.json" in x["files"]]; self.assertEqual(chosen, ["better plan"] * 3)
        self.assertTrue(any("replies.json" in x["files"] for x in seen))

    def test_discussion_with_one_missing(self):
        (self.ctl / "fail-gemini-reply").touch(); (self.ctl / "fail-gpt-rescore").touch(); self.cli("run", "--rounds", "1"); by = {r["author"]: r for r in self.rec()["proposals"]}
        self.assertEqual((by["gemini"]["score"], by["gemini"]["proposal"]["plan"]), (5, "p")); self.assertNotIn("replies", by["gemini"])
        self.assertTrue(all("why_final" not in v for r in by.values() for v in r["reviews"] if v["by"] == "gpt"))
        self.assertEqual((self.state()["round"], self.state()["rest"]), (1, {}))

    def test_discussion_with_all_missing(self):
        for a in ("claude", "gpt", "gemini"): (self.ctl / f"fail-{a}-reply").touch()
        self.cli("run", "--rounds", "1"); self.assertEqual(self.rec()["lead"], "claude"); self.assertIn("did not change which", (self.d / "LOG.md").read_text())

    def test_discussion_default_and_off(self):
        f = self.d / ".trio/config.toml"; f.write_text("\n".join(x for x in f.read_text().splitlines() if not x.startswith("discuss")))
        self.cli("pitch"); self.assertIn("Gamma: 5.0 to 9.0", (self.d / "PITCHES.md").read_text())
        n = len(self.calls()); f.write_text(f.read_text().replace("[loop]", "[loop]\ndiscuss = false")); self.cli("pitch"); self.assertEqual(len(self.calls()) - n, 6)

    def test_messages_last_through_next_round(self):
        self.cli("say", "REMEMBER this"); self.cli("run", "--rounds", "1")
        self.assertIn("REMEMBER", (self.ctl / "task-gpt").read_text())
        self.cli("run", "--rounds", "1"); self.assertNotIn("REMEMBER", (self.ctl / "task-gpt").read_text())


class Web(Base):
    def setUp(self):
        super().setUp()
        spec = importlib.util.spec_from_file_location("trio_t", SRC); self.m = importlib.util.module_from_spec(spec); spec.loader.exec_module(self.m)
        old = dict(os.environ); os.environ.update(self.env); self.addCleanup(lambda: (os.environ.clear(), os.environ.update(old)))
        self.srv, self.link, self.page = self.m.make_server(str(self.d))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(lambda: (self.srv.shutdown(), self.srv.server_close()))
        self.port = self.srv.server_port; self.url = self.link().split(str(self.port), 1)[1]
        code, body = self.req("GET", self.url, key=None); self.assertEqual(code, 200)
        self.html = body; self.key = body.split('KEY = "')[1].split('"')[0]

    def req(self, m, path, body=None, key="", host=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        h = {"Host": host or f"127.0.0.1:{self.port}"}
        if key is not None: h["X-Trio-Key"] = key or self.key
        c.request(m, path, json.dumps(body) if body else None, h); r = c.getresponse(); t = r.read().decode(); c.close()
        return r.status, t

    def test_doors(self):
        self.assertEqual(self.srv.server_address[0], "127.0.0.1")
        self.assertEqual(self.req("GET", self.url, key=None)[0], 403)
        for k, h in ((None, None), ("bad", None), ("", "evil.example"), ("", f"evil.example:{self.port}")):
            self.assertEqual(self.req("GET", "/look?from=-1", key=k, host=h)[0], 403)
            self.assertEqual(self.req("POST", "/do", {"do": "say", "to": "all", "text": "x"}, key=k, host=h)[0], 403)
        self.assertFalse((self.d / ".trio/messages.jsonl").exists())
        self.assertEqual(self.req("GET", "/doc?name=../.trio/state.json")[0], 404)
        for f in self.t.rglob("*"):
            if f.is_file(): self.assertNotIn(self.key.encode(), f.read_bytes())
        self.assertNotIn("innerHTML", self.html)

    def test_brief_switch_say(self):
        self.assertEqual(self.req("POST", "/do", {"do": "brief", "text": "new q"})[0], 200); self.assertEqual((self.d / "BRIEF.md").read_text(), "new q")
        self.req("POST", "/do", {"do": "switch", "ai": "gpt", "on": False}); self.req("POST", "/do", {"do": "say", "to": "gpt", "text": "hey"})
        d = json.loads(self.req("GET", "/look?from=-1")[1]); self.assertFalse(d["ais"][1]["on"]); self.assertEqual(d["events"][-1]["text"], "hey")
        self.assertEqual(json.loads(self.req("GET", f"/look?from={d['next']}")[1])["events"], [])
        self.assertEqual(self.req("POST", "/do", {"do": "switch", "ai": "../x", "on": False})[0], 400)

    def test_conversation(self):
        (self.ctl / "block").touch(); self.cli("off", "gpt")
        self.cli("run", "--rounds", "1")
        get = lambda: json.loads(self.req("GET", "/talk")[1])["messages"]
        self.assertEqual(self.req("GET", "/talk", key="bad")[0], 403)
        live = get(); lead = json.loads((self.d / ".trio/rounds/001.json").read_text())["lead"]
        kinds = [m["kind"] for m in live]
        self.assertEqual((kinds.count("reply"), kinds.count("rescore"), lead), (2, 2, "gemini")); self.assertEqual(kinds[:4], ["proposal"] * 2 + ["critique"] * 2)
        self.assertEqual({m["part"] for m in live}, {"Round 1"})
        for m in live:
            if m["kind"] == "critique": self.assertEqual({m["from"], *m["to"]}, {"claude", "gemini"})
        self.assertEqual(kinds[8:], ["work", "audit"]); self.assertIn("5 to 9", str(live))
        # A round from before the conversation was recorded is rebuilt from its record.
        (self.d / ".trio/talk.jsonl").unlink(); old = get()
        self.assertEqual(sorted(m["kind"] for m in old), sorted(kinds))
        self.assertEqual(json.loads(self.req("GET", "/look?from=-1")[1])["discuss"], True)
        self.req("POST", "/do", {"do": "discuss", "on": False}); self.assertIn("discuss = false", (self.d / ".trio/config.toml").read_text())
        (self.d / ".trio/talk.jsonl").unlink(missing_ok=True); self.cli("run", "--rounds", "1")
        new = [m["kind"] for m in get() if m["part"] == "Round 2"]; self.assertEqual(new, ["proposal"] * 2 + ["critique"] * 2 + ["work", "audit", "fix", "audit"])
        self.assertEqual(old[-1]["kind"], "audit"); self.assertEqual(old[-1]["to"], [lead])

    def test_limits(self):
        look = lambda: {a["name"]: a["limits"] for a in json.loads(self.req("GET", "/look?from=-1")[1])["ais"]}
        d = self.until(lambda: (x := look()) and all(v and v.get("rows") for v in x.values()) and x)
        rows = lambda a: [(r["name"], r["left"] if r["left"] is None else round(r["left"])) for r in d[a]["rows"]]
        self.assertEqual(rows("claude"), [("5-hour", 70), ("Week", 60), ("Week, Fable", 25)])
        self.assertEqual(rows("gpt"), [("5-hour", None), ("Week", 30)]); self.assertEqual(d["gpt"]["balance"], 12000); self.assertEqual(d["gpt"]["resets"], {"count": 3, "expire": [1800050000, 1800100000, None]}); self.assertIsNone(d["claude"]["resets"])
        self.assertEqual(rows("gemini"), [("5-hour", 50), ("Week", 75)])
        self.assertEqual(d["claude"]["rows"][0]["resets"] % 3600, 1200)
        self.assertFalse((self.ctl / "calls").exists())  # no model turn
        (self.ctl / "nolimits").touch(); time.sleep(5.1); self.req("POST", "/do", {"do": "limits"})
        d2 = self.until(lambda: (x := look()) and all(v["failed"] for v in x.values()) and x); self.assertEqual(d2["gpt"]["rows"], d["gpt"]["rows"])

    def test_run_approve_stop_now(self):
        look = lambda: json.loads(self.req("GET", "/look?from=-1")[1])
        self.assertEqual(self.req("POST", "/do", {"do": "run", "rounds": 1})[0], 200)
        j = self.until(lambda: (d := look())["jobs"] and not d["busy"] and d["jobs"])[0]; self.assertIn("TRIO_OUT", j["text"])
        self.assertEqual(self.req("POST", "/do", {"do": "approve", "id": "nope"})[0], 400)
        self.req("POST", "/do", {"do": "approve", "id": j["id"]}); self.until(lambda: (self.d / "results/r1-pilot/n").exists() and not look()["busy"])
        (self.ctl / "hang-gpt").touch(); self.until(lambda: self.req("POST", "/do", {"do": "pitch"})[0] == 200); kid = self.kid("gpt")
        self.assertEqual(self.req("POST", "/do", {"do": "run", "rounds": 1})[0], 400)
        self.assertEqual(self.req("POST", "/do", {"do": "stop-now"})[0], 200); self.until(lambda: not look()["busy"]); self.assertFalse(alive(kid))


if __name__ == "__main__":
    unittest.main()
