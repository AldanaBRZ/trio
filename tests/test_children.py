"""What reaches the programs that Trio starts. Record names only."""
import json, os, subprocess, sys, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import temporary
import children, draft, media, trio
from makers import pc

STAND_IN = r'''
import json, os, sys
from pathlib import Path
tool = Path(__file__).name
with open(Path(__file__).with_name("seen"), "a") as f:
    print(json.dumps([tool, sorted(os.environ)]), file=f)
if "app-server" in sys.argv:
    for line in sys.stdin:
        d = json.loads(line)
        if "id" in d:
            print(json.dumps({"id": d["id"], "result": {}}), flush=True)
elif tool == "ffmpeg":
    print('{"input_i": "-25"}', file=sys.stderr)
    print("x" * 600)
elif tool == "codex":
    print(os.environ["HTTPS_PROXY"], file=sys.stderr)
    sys.exit(1)
else:
    print('{"type":"result","result":"{}"}')
'''


class Children(unittest.TestCase):
    def setUp(self):
        self.root = self.enterContext(temporary.directory(tests=True))
        self.seen = self.root / "seen"
        self.common = {"PATH": str(self.root), "HOME": str(self.root), "USER": "someone", "LANG": "C.UTF-8",
                       "TMPDIR": str(self.root), "TERM": "dumb", "LD_LIBRARY_PATH": str(self.root)}
        self.auth = dict.fromkeys(("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_RUNTIME_DIR",
                                   "SSL_CERT_FILE", "NODE_EXTRA_CA_CERTS", "DBUS_SESSION_BUS_ADDRESS"), str(self.root))
        self.auth["HTTPS_PROXY"] = "http://someone:invented@proxy:8080"
        self.own = {"claude": "CLAUDE_CONFIG_DIR", "codex": "CODEX_HOME", "agy": "AGY_CONFIG_DIR"}
        self.env = self.common | self.auth | dict.fromkeys(self.own.values(), str(self.root)) | {
            "TRIO_HOME": str(self.root / "trio"), "WSL_DISTRO_NAME": "Linux", "WSLENV": "USER", "WSL_INTEROP": "wsl",
            "CUDA_VISIBLE_DEVICES": "0", "HF_HOME": "models", "PYTHONPATH": str(self.root), "FLOWERS": "private", "NEW_API_KEY": "key"} | dict.fromkeys(trio.KEYS, "key")
        self.enterContext(mock.patch.dict(os.environ, self.env, clear=True))
        for tool in (*self.own, "ffmpeg", "python", "experiment"):
            (self.root / tool).write_text(f"#!{sys.executable}\n" + STAND_IN)
            (self.root / tool).chmod(0o700)

    def check(self, tools):
        seen = [json.loads(x) for x in self.seen.read_text().splitlines()]
        self.assertEqual([x[0] for x in seen], tools)
        for tool, names in seen:
            got = set(names)
            self.assertFalse(got & {*trio.KEYS, "FLOWERS", "NEW_API_KEY", "TRIO_HOME"})
            self.assertTrue(self.common.keys() <= got)
            if tool in self.own:
                self.assertEqual(got & set(self.own.values()), {self.own[tool]})
                self.assertTrue(self.auth.keys() | {"WSLENV", "WSL_INTEROP", "WSL_DISTRO_NAME"} <= got)
                if tool != "claude":
                    self.assertNotIn("CLAUDE_CODE_TMPDIR", got)
            else:
                self.assertFalse(got & (self.auth.keys() - {"SSL_CERT_FILE"} | set(self.own.values())))
                self.assertTrue({"CUDA_VISIBLE_DEVICES", "HF_HOME"} <= got)
                job = tool == "experiment"
                self.assertEqual(got & {"SSL_CERT_FILE", "PYTHONPATH"}, {"SSL_CERT_FILE", "PYTHONPATH"} if job else set())
                self.assertEqual(got & {"WSLENV", "WSL_INTEROP"}, set() if job else {"WSLENV", "WSL_INTEROP"})

    def test_steps_studio_and_reports(self):
        (self.root / "_trio").mkdir()
        with mock.patch.object(trio, "NESTS", [False]):
            for ai in trio.AIS:
                with self.assertRaises(trio.Unavailable) as failed:
                    trio.ask_ai(ai, {"model": "m", "effort": "low"}, self.root, "ask", "missing", 1, rules="")
                if ai == "gpt":
                    self.assertNotIn("invented", str(failed.exception))
        trio.studio_call("gemini", self.root, "draw", lambda: False)
        with trio.codex_server() as ask:
            self.assertEqual(ask("account/read"), {})
        limits = trio.Limits()
        limits.listed = dict.fromkeys(trio.AIS, float("inf"))
        limits.fetch("claude")
        limits.fetch("gemini")
        self.check(["claude", "codex", "agy", "agy", "codex", "claude", "agy"])
        self.assertFalse(set(children.environment("credit")) & {*trio.KEYS, *self.own.values(), "FLOWERS"})

    def test_limits_timeout_ends_the_child_holding_the_pipe(self):
        # The child keeps stdout open even after the server itself is gone.
        (self.root / "codex").write_text(f"#!{sys.executable}\n" + """
import json, os, sys, time
from pathlib import Path
for line in sys.stdin:
    msg = json.loads(line)
    if "id" in msg:
        reply = json.dumps({"id": msg["id"], "result": {"rateLimits": {}}})
        if msg["id"] == 3:
            print(reply, end="", flush=True)  # only EOF would finish this line
            break
        print(reply, flush=True)
if not os.fork():
    Path(__file__).with_name("child").touch()
    time.sleep(3)
    Path(__file__).with_name("survived").touch()
else:
    time.sleep(3)
""")
        timer = trio.threading.Timer
        def short(seconds, stop):
            self.assertEqual(seconds, 40)
            return timer(.5, stop)
        limits = trio.Limits()
        limits.listed["gpt"] = float("inf")
        with mock.patch.object(trio.threading, "Timer", short), mock.patch.object(trio.time, "sleep"):
            self.assertTrue(limits.fetch("gpt")["failed"])
        self.assertTrue((self.root / "child").exists())
        self.assertFalse((self.root / "survived").exists())

    def test_proxy_addresses_in_every_spelling(self):
        env = children.environment("gpt")
        for text in ("http://someone:invented@proxy:8080 failed", "http:\\/\\/someone:invented@proxy:8080", "to someone:invented@proxy:8080/"):
            self.assertNotIn("invented", children.hide_proxies(text, env))

    def test_experiments_and_media(self):
        for terminal in (self.env, {}):
            with mock.patch.object(trio, "terminal", return_value=terminal), mock.patch.object(os.path, "isdir", return_value=False):
                env, same = trio.surroundings(self.root)
            self.assertEqual((same, env["TRIO_OUT"]), (bool(terminal), str(self.root)))
            self.assertFalse({"WSLENV", "WSL_INTEROP"} & env.keys())
            subprocess.run([self.root / "experiment"], env=env, check=True, capture_output=True)
        with mock.patch.object(pc, "python", return_value=self.root / "python"):
            pc.Program("kokoro", self.root, self.root, self.root).close()
        draft.ffmpeg([], self.root, lambda: None)
        self.assertTrue(media.even(b"sound")[0])
        self.check(["experiment", "experiment", "python", "ffmpeg", "ffmpeg", "ffmpeg"])


if __name__ == "__main__":
    unittest.main()
