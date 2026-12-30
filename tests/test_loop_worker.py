"""No external programs. Drive the normal Studio service with in-memory programs."""
import io
import json
from pathlib import Path
import shutil
import struct
import unittest
from unittest.mock import patch
import wave

import test_loop
import temporary
import draft
import loop
import media
import studio
from test_production import answer, fault


PNG = b"\x89PNG\r\n\x1a\n" + bytes(4) + b"IHDR" + struct.pack(">II", 300, 180) + b"IEND" + bytes(4)
MP4 = bytes(4) + b"ftyp" + b"mvhd" + bytes(12) + struct.pack(">II", 1000, 4000) + bytes(80)
wav = io.BytesIO()
with wave.open(wav, "wb") as w:
    w.setparams((1, 2, 8000, 0, "NONE", "NONE"))
    w.writeframes(bytes(16000))
WAV = wav.getvalue()


class FilmService(unittest.TestCase):
    service = test_loop.Worker.service
    turn = test_loop.Worker.turn
    start = test_loop.Worker.start
    control = test_loop.Worker.control
    budget = test_loop.Worker.budget
    result = test_loop.Worker.result
    unexpected = test_loop.Worker.unexpected

    def setUp(self):
        test_loop.Worker.setUp(self)
        self.spent = self.held = self.releases = 0
        self.orders, self.joins, self.sent = [], [], []
        self.after = lambda *a: None
        self.change = lambda *a: None
        self.stop_local = False
        self.tools = {"comfyui", "chatterbox", "kokoro", "whisper", "acestep"}
        self.setup_service()
        self.enterContext(patch.object(studio.pc, "Program", self.program))
        self.enterContext(patch.object(draft, "ffmpeg", self.ff))
        self.enterContext(patch.object(media, "even", return_value=(None, "")))

    def setup_service(self):
        self.s.card = self.card
        self.s.has = lambda tool: tool in self.tools
        self.s.call = self.call

    def card(self):
        test = self
        class Card:
            def take(self):
                test.assertFalse(test.held)
                test.held = 1

            def fds(self):
                return ()

            def wanted(self):
                return False

            def leave(self):
                test.held = 0
                test.releases += 1
        return Card()

    def program(self, tool, place, folder, cache, fds):
        test = self
        class Program:
            p = self
            def wait(self, *args): pass
            def close(self): pass
            def make(self, data, check):
                test.assertEqual(test.held, 1)
                test.orders.append(tool)
                if test.stop_local:
                    test.stop_local = False
                    test.control("stop")
                    check()
                if tool == "whisper":
                    return {"words": [[test_loop.HOSTILE, 0, .8]]}
                target = folder / data["to"]
                target.write_bytes({".png": PNG, ".mp4": MP4, ".wav": WAV}[target.suffix])
        return Program()

    def poll(self):
        return None

    def ff(self, args, folder, check, *rest):
        check()
        if args[-1] == "frame.png":
            (folder / "frame.png").write_bytes(PNG)
        if "levels.txt" in str(args):
            (folder / "levels.txt").write_text("lavfi.astats.Overall.RMS_level=-10.5\n")
        if args[-1] == "film.mp4":
            self.joins.append((folder / "film.txt").read_text())
            (folder / "film.mp4").write_bytes(MP4)
        return '{"input_i":"-16"}'

    def ask(self, ai, cfg, directory, prompt, field, minutes, poll, rules, **extra):
        d = self.s.loop.data
        phase = d["requests"][-1]["phase"]
        self.assertTrue(self.inside)
        self.assertFalse(self.held)
        ctx = json.loads(prompt.rsplit("\n", 1)[-1])
        if "frames" in ctx.get("evidence", {}):
            self.assertNotEqual(ai, "gemini")
            self.assertEqual(len(list((directory / "_trio").glob("*.png"))), len(ctx["evidence"]["frames"]))
            self.assertEqual("stills" in extra, ai == "gpt")
        self.calls.append((ai, phase, ctx))
        result = answer(prompt, phase)
        self.change(phase, result, ctx)
        self.after(phase, ai)
        return result

    def call(self, ai, folder, prompt, stop, apps):
        self.assertTrue(self.inside)
        self.assertEqual(self.s.loop.data["orders"][-1]["state"], "sent")
        self.sent.append(ai)
        self.after("media", ai)
        if ai == "gemini":
            (folder / "picture.jpg").write_bytes(PNG)
        return []


class Films(FilmService):
    def test_picture_wish_reaches_sound_maker_without_changing_script(self):
        def wish(phase, raw, ctx):
            if phase == "compare" and ctx["piece"] == "1-picture":
                raw.update(about="sound", target="1-sound", change="Softer wind")
        self.change = wish
        with patch.object(self.s, "call", return_value=[]) as sound:
            self.start(make=True)
            d = self.result()
        sound.assert_called_once()
        self.assertIn("Softer wind", sound.call_args.args[2])
        self.assertNotIn("wishes", d["pieces"]["1-clip"])
        self.assertEqual(d["pieces"]["1-voice-en"]["wording"], "Go!")

    def test_whole_film_and_two(self):
        for n in (3, 2):
            self.p = self.s.do({"do": "create", "film": test_loop.film(n)})["film"]
            self.ident = self.q["id"] = self.p["id"]
            self.start(make=True)
            d = self.result()
            self.assertEqual(d["status"], "your turn", d["reason"])
            self.assertEqual(d["step"], 6)
            self.assertEqual(len(loop.best(d)["vote"]), n)
            self.assertEqual(d["pieces"]["1-moving"]["state"], "needs")
            self.assertIn("MP4", d["pieces"]["1-moving"]["bring"])
            self.assertEqual(d["pieces"]["1-picture"]["state"], "kept")
            self.assertEqual(self.s.get(dict(id=self.ident, media=loop.best(d)["film"]))[0], MP4)
            self.assertIn("tpad", self.joins[-1])
            self.assertTrue(self.releases)
            self.assertFalse(self.held)
            self.assertEqual(self.s.get({"id": self.ident})["film"], self.p)
            self.assertEqual(self.s.get({"id": self.ident})["media"], [])
            self.assertEqual(self.service(False).get({"id": self.ident})["media"], [])
            packet = loop.best(d)["evidence"]
            self.assertEqual(packet["words"], [[test_loop.HOSTILE, .2, 1.]])
            self.assertEqual(packet["levels"], [-10.5])
            self.assertEqual(len(packet["viewers"]), len(set(d["authors"].values()) - {"gemini"}))

    def test_hand_card_and_upload_new_turn_and_finish(self):
        self.tools.clear()
        self.s.call = None
        self.start(make=True)
        old = self.result()
        self.assertIn("color=", self.joins[0])
        self.assertIn("title card", loop.best(old)["notes"])
        self.assertTrue(all(p["bring"] for p in old["pieces"].values()))
        q = dict(id=self.ident, loop=old["run"], piece="1-picture", name="sky.png")
        with self.assertRaises(ValueError):
            self.s.put(q | {"piece": "1-voice-en"}, PNG)
        x = self.s.put(q, PNG)["made"]
        self.start("loop-nudge", round=old["run"], text="  Use mine ", message="b"*16)
        d = self.result()
        self.assertEqual(d["status"], "your turn", d["reason"])
        self.assertEqual(d["pieces"]["1-picture"]["take"], x["id"])
        self.assertIn("zoompan", self.joins[-1])
        self.assertEqual([ctx["messages"][0]["text"] for _, phase, ctx in self.calls if phase == "route"],
                         ["  Use mine "]*3)
        info = self.s.get(dict(id=self.ident, loop=old["run"]))
        self.assertEqual(info["loop"], old)
        self.assertEqual(len(info["runs"]), 2)
        self.assertGreater(info["bytes"], len(MP4))
        self.control("loop-done", version=1)
        self.assertEqual(self.result()["status"], "done")

    def test_version_one_and_paid_never_opened(self):
        self.start()
        d = self.result()
        d.update(version=1)
        for k in ("through", "orders", "settled"):
            d.pop(k)
        d["table"]["1-clip"].update(tool="google-clip-360p", runs="pc")
        self.s.google.key = "fake"
        self.s.google.limit(10)
        self.s.google.send = self.unexpected
        studio.write(self.s.loop.path(self.ident, d["run"]), d)
        self.start("loop-resume", round=d["run"])
        d = self.result()
        self.assertEqual((d["version"], d["step"]), (2, 6))
        self.assertEqual(d["pieces"]["1-clip"]["state"], "needs")
        self.assertEqual(self.s.google.state()["spent"], 0)
        self.assertEqual(sum(p == "propose" for _, p, _ in self.calls), 3)
        self.assertFalse(any(o["maker"].startswith("google") for o in d["orders"]))

    def test_stop_local_and_resume(self):
        self.stop_local = True
        self.start(make=True)
        d = self.result()
        self.assertEqual(d["status"], "stopped")
        self.s = self.service()
        self.setup_service()
        self.start("loop-resume", round=d["run"])
        d = self.result()
        self.assertEqual(d["step"], 6)
        self.assertEqual(d["orders"][0]["state"], "interrupted")
        self.assertEqual(len(d["pieces"]["1-picture"]["versions"]), 1)

    def test_unknown_compare_watch_vote_and_media(self):
        for where in ("compare", "watch", "vote", "media"):
            self.calls.clear()
            self.sent.clear()
            self.tools.clear()
            def change(phase, raw, ctx):
                if phase == "table":
                    raw["rows"]["1-picture"] = test_loop.row(self.s.loop.data["tool_ids"]["gemini-picture"])
            self.change = change
            def stop(phase, ai):
                if phase == where:
                    self.control("stop")
                    raise RuntimeError
            self.after = stop
            self.start(make=True)
            d = self.result()
            self.assertEqual(d["status"], "stopped", where)
            self.after = lambda *a: None
            self.s = self.service()
            self.setup_service()
            self.start("loop-resume", round=d["run"])
            d = self.result()
            self.assertEqual(d["status"], "your turn", d["reason"])
            self.assertEqual(self.sent.count("gemini"), 1)
            if where == "media":
                self.assertEqual(d["orders"][0]["state"], "unknown")
            else:
                calls = [ai for ai, phase, _ in self.calls if phase == where]
                self.assertEqual(len(calls), len(set(calls)))
                self.assertEqual(sum(r["state"] == "unknown" for r in d["requests"]), 1)

    def test_saved_pending_requests_on_restart(self):
        for where in ("compare", "watch", "vote", "media"):
            self.tools.clear()
            self.sent.clear()
            self.calls.clear()
            saved = []
            def change(phase, raw, ctx):
                if phase == "table":
                    raw["rows"]["1-picture"] = test_loop.row(self.s.loop.data["tool_ids"]["gemini-picture"])
            def capture(phase, ai):
                if phase == where and not saved:
                    saved.append(self.s.get(dict(id=self.ident, loop="latest"))["loop"])
            self.change, self.after = change, capture
            self.start(make=True)
            self.result()
            d, = saved
            if where == "media":
                # Power loss between send and confirmation. No media entry.
                d["orders"][-1]["id"] = "e"*16
            studio.write(self.s.loop.path(self.ident, d["run"]), d)
            studio.write(self.s.kept, dict(id=self.ident, round=d["run"], loop=True))
            self.s = self.service()
            self.setup_service()
            self.calls.clear()
            before = self.sent.count("gemini")
            self.s.resume()
            after = self.result()
            self.assertEqual(after["step"], 6)
            self.assertEqual(self.sent.count("gemini"), before)
            if where == "media":
                self.assertEqual(after["orders"][0]["state"], "unknown")
            else:
                ai = d["authors"][d["requests"][-1]["by"]]
                self.assertFalse(any((a, p) == (ai, where) for a, p, _ in self.calls))
                self.assertTrue(any(r["state"] == "unknown" for r in after["requests"]))

    def test_ten_seconds_three_shots_three_watches(self):
        self.tools = {"comfyui"}
        self.s.call = None
        self.p = self.s.do({"do": "create", "film": test_loop.film() | {"seconds": 10}})["film"]
        self.ident = self.q["id"] = self.p["id"]
        def change(phase, raw, ctx):
            if phase in ("propose", "reply", "decide"):
                raw["cut"].update(music="Silence", shots=[
                    dict(shot=name, seconds=n, voice="", fx="") for name, n in zip(("Blue", "Red", "Gold"), (3, 4, 3))])
                if phase == "decide":
                    raw["moving"] = {}
            if phase == "watch" and self.s.loop.data["requests"][-1]["by"] == "A":
                raw["faults"] = [fault(action="cut", seconds=4 if len(self.joins) == 1 else 3)]
        self.change = change
        self.start(make=True)
        d = self.result()
        self.assertEqual(d["step"], 6)
        self.assertEqual(len(self.joins), 3)
        self.assertEqual(len(d["orders"]), 6)
        self.assertEqual(sum(r["phase"] == "watch" for r in d["requests"]), 9)
        self.assertEqual(len(d["requests"]), 17 + 6 + 18)
        self.assertEqual([sum(s["seconds"] for s in w["cut"]["shots"]) for w in d["watches"]], [10]*3)
        old = d["watches"][0]
        self.start("loop-nudge", round=d["run"], film=old["film"], text="One more", step=5, message="c"*16)
        branch = self.result()
        self.assertEqual(branch["previous"]["film"], old["film"])
        self.assertEqual(branch["watches"][0]["film"], old["film"])
        calls = len(self.calls)
        self.start("loop-nudge", round=d["run"], film=old["film"], text="One more", step=5, message="c"*16)
        self.assertEqual(self.run_id, branch["run"])
        self.assertEqual(len(self.calls), calls)

    def test_writer_and_sealed_scene_are_separate_orders(self):
        self.tools = {"remotion"}
        self.assertIsNotNone(self.s.call)
        ask = self.s.ask
        def write(ai, cfg, directory, prompt, field, minutes, poll, rules, **extra):
            if field == "code":
                self.assertEqual(rules, studio.scenes.RULES)
                self.assertEqual(self.s.loop.data["orders"][-1]["state"], "sent")
                return dict(about="Title", code="export default function Title() { return null }")
            return ask(ai, cfg, directory, prompt, field, minutes, poll, rules, **extra)
        self.s.ask = write
        def sealed(tool, place, folder, progress):
            program = self.program(tool, place, folder, None, ())
            def draw(data, check):
                self.assertEqual(tool, "remotion")
                self.assertIn("export default", data["code"])
                self.assertFalse(self.held)
                (folder / data["to"]).write_bytes(MP4)
            program.make = draw
            return program
        with patch.object(studio.scenes, "Program", side_effect=sealed) as protected:
            self.start(make=True)
            d = self.result()
            self.assertEqual(protected.call_count, 1)
        self.assertEqual(d["step"], 6)
        writer, draw = [o for o in d["orders"] if o["piece"] == "1-moving"]
        self.assertEqual(writer["id"], draw["scene"])
        v, = d["pieces"]["1-moving"]["versions"]
        self.assertNotEqual(writer["by"], v["comparisons"][0]["by"])
        self.assertIn("overlay", self.joins[0])

    def test_no_protected_area_no_scene(self):
        self.start()
        d = self.result()
        d["table"]["1-moving"].update(tool="remotion-clip", runs="pc")
        studio.write(self.s.loop.path(self.ident, d["run"]), d)
        with patch.object(studio.scenes, "Program", side_effect=AssertionError) as sealed:
            self.start("loop-resume", round=d["run"])
            d = self.result()
            self.assertFalse(sealed.called)
        self.assertIn("bring", d["pieces"]["1-moving"])
        self.assertEqual(d["step"], 6)

    def test_limits_at_each_stage_and_nudge(self):
        for where in ("propose", "table", "compare", "watch"):
            def spend(phase, ai):
                if phase == where:
                    self.remaining[ai] -= 4
            self.after = spend
            self.start(make=True)
            d = self.result()
            self.assertEqual(d["status"], "limit", where)
            self.assertEqual(self.calls[-1][1], where)
            if where == "watch":
                self.assertTrue(loop.best(d))
        self.after = lambda *a: None
        self.start("loop-resume", round=d["run"], week=8)
        d = self.result()
        self.assertEqual(d["step"], 6)
        self.after = lambda phase, ai: self.blocked.update({ai: "Keep it."})
        self.start("loop-nudge", round=d["run"], week=8, message="e"*16, text="Watch")
        after = self.result()
        self.assertEqual(after["status"], "limit")
        self.assertEqual(loop.best(after)["film"], loop.best(d)["film"])
        self.assertEqual(len(after["requests"]), 1)

    def test_limit_after_open_releases_card_before_piece(self):
        open_tool = self.s.open
        def reserve(*args):
            self.blocked["gpt"] = "Keep your share."
            open_tool(*args)
        with patch.object(self.s, "open", side_effect=reserve):
            self.start(make=True)
            d = self.result()
        self.assertEqual(d["status"], "limit")
        self.assertEqual(d["reason"], "Keep your share.")
        self.assertFalse(self.orders or self.held)
        self.assertEqual(self.releases, 1)
        self.blocked.clear()
        self.start("loop-resume", round=d["run"])
        self.assertEqual(self.result()["status"], "your turn")

    def test_too_little_time_for_measured_work(self):
        studio.write(self.s.root / "times.json", {"picture": 70})
        self.start(make=True, minutes=1)
        d = self.result()
        self.assertEqual((d["step"], d["status"]), (4, "limit"))
        self.assertFalse(self.orders)
        self.assertIn("measured", d["reason"])

    def test_fork_cannot_resend_a_lost_order_or_recover_spent_week(self):
        self.tools.clear()
        def change(phase, raw, ctx):
            if phase == "table":
                raw["rows"]["1-picture"] = test_loop.row(self.s.loop.data["tool_ids"]["gemini-picture"])
        self.change = change
        self.start(make=True)
        d = self.result()
        self.assertEqual(self.sent.count("gemini"), 1)
        def fail(phase, ai):
            if phase == "media" and ai == "gemini":
                self.remaining[ai] -= 1
                raise RuntimeError
        self.after = fail
        self.start("loop-nudge", round=d["run"], message="b"*16, text="Blue")
        first = self.result()
        self.assertEqual(first["orders"][0]["state"], "unknown")
        self.after = lambda *a: None
        self.start("loop-nudge", round=d["run"], message="a"*16, text="Blue again")
        second = self.result()
        self.assertEqual(second["step"], 6)
        self.assertIn("unknown", second["pieces"]["1-picture"]["objection"])
        self.assertEqual(self.sent.count("gemini"), 2)
        self.assertGreaterEqual(second["elapsed"], first["elapsed"])
        a = next(a for a, ai in d["authors"].items() if ai == "gemini")
        self.assertEqual(second["usage"][a]["used"], 1)

    def test_no_agreement_on_own_work_and_pause_during_watch(self):
        def change(phase, raw, ctx):
            if phase == "watch" and self.s.loop.data["requests"][-1]["by"] == "A":
                raw["faults"] = [fault()]
            if phase == "vote":
                for v in raw["votes"].values():
                    v.update(agree=False, why=test_loop.HOSTILE)
        def pause(phase, ai):
            if phase == "watch":
                self.s.do(dict(id=self.ident, do="loop-pause", round=self.s.loop.data["run"]))
        self.after, self.change = pause, change
        self.start(make=True)
        d = self.result()
        self.assertEqual(d["status"], "paused")
        self.after = lambda *a: None
        self.start("loop-resume", round=d["run"])
        d = self.result()
        self.assertEqual(d["step"], 6)
        self.assertEqual(len(self.joins), 1)
        self.assertEqual(len([1 for _, phase, _ in self.calls if phase == "watch"]), 3)
        self.assertEqual(loop.faults(loop.best(d))["A1"]["disagree"], dict.fromkeys("BC", test_loop.HOSTILE))

    def test_gpt_stills_are_arguments_and_hostile_text_is_data(self):
        import trio
        (self.root / "_trio").mkdir()
        cfg = {"model": "demo", "effort": "high"}
        def fake(ai, cmd, folder, env, minutes, last, poll, **kwargs):
            self.assertIn("features.shell_tool=false", cmd)
            self.assertEqual(cmd[cmd.index("--image")+1], "_trio/still-0.png")
            self.assertNotIn(test_loop.HOSTILE, " ".join(cmd))
            self.assertIn(test_loop.HOSTILE, kwargs["input_text"])
            return {"error": "", "reply": '{"faults":[]}'}, None
        with patch.object(studio, "LOOP", True), patch.object(trio, "run_cli", side_effect=fake), patch.object(trio, "nests", return_value=False):
            self.assertEqual(trio.studio_ask("gpt", cfg, self.root, test_loop.HOSTILE, "faults", 1,
                                             rules=studio.RULES, stills=["_trio/still-0.png"]), {"faults": []})


class Join(unittest.TestCase):
    @unittest.skipUnless(shutil.which("ffmpeg"), "FFmpeg is unavailable")
    def test_silent_title_card(self):
        film = test_loop.film() | {"loop": True}
        film["cut"]["shots"] = [dict(id="f"*16, seconds=1, shot="Sky", fx="", voice="")]
        film["cut"]["music"] = "Silence"
        with temporary.directory(area="local", tests=True) as tmp:
            path = Path(tmp)
            name, notes = draft.join(film, [], "en", True, path, self.fail, lambda: None)
            self.assertIn("title card", notes[0])
            self.assertAlmostEqual(media.video((path / name).read_bytes())["seconds"], 1, delta=.15)


if __name__ == "__main__":
    unittest.main()
