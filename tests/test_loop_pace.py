"""The real loop with a shared pretend clock, writers, renderers and cutter."""
from collections import Counter
import json
import threading
from unittest.mock import patch

import test_loop
from test_loop_worker import FilmService, MP4, PNG, WAV
import film_time
import loop
import studio


class Pace(FilmService):
    def setUp(self):
        super().setUp()
        self.now = 10000
        self.enterContext(patch("time.time", lambda: self.now))
        self.tools = {"blender"}
        self.enterContext(patch.object(studio.scenes, "Program", self.sealed))
        self.scene_calls, self.draws, self.compares = [], [], []
        self.test_mode = ""
        self.change = self.choices
        self.wave = threading.Barrier(3, timeout=3, action=self.spend_wave)
        self.p = self.s.do({"do": "create", "film": test_loop.film() | {"seconds": 20}})["film"]
        self.ident = self.q["id"] = self.p["id"]
        self.q["minutes"] = 60

    def choices(self, phase, raw, ctx):
        if phase in ("propose", "reply", "decide"):
            raw["cut"].update(music="Silence", shots=[
                dict(shot=f"Shape {i}", seconds=5, voice="", fx="") for i in range(1, 5)])
            if phase == "decide":
                raw["moving"] = {}
        if phase == "compare" and ctx["piece"].endswith("-picture"):
            raw.update(verdict="remake", about="timing", change="Move at the end")

    def spend_wave(self):
        self.now += 480 if self.test_mode == "slow" else 360
        if self.test_mode == "stop":
            self.control("stop")
        if self.test_mode == "crash":
            self.before_crash = self.s.get(dict(id=self.ident, loop="latest"))["loop"]
        if self.test_mode == "week":
            for ai in studio.TEAM:
                self.remaining[ai] -= 3

    def ask(self, ai, cfg, directory, prompt, field, minutes, poll, rules, **extra):
        if field == "code":
            data = json.loads(prompt.splitlines()[-1])
            n = int(data["shot"].split()[1])
            self.scene_calls.append((n, ai, data, minutes))
            if n == 1:
                self.now += 360
            elif self.test_mode != "serial":
                self.wave.wait()
                if self.test_mode == "stop" and poll(False):
                    raise InterruptedError
                if self.test_mode == "fail" and n == 3:
                    raise RuntimeError
            code = f"import bpy\nshape_number = {n}"
            if "remotion" in self.tools:
                code = f"export default function Shape() {{ return {n} }}"
            return {"about": "Shape", "code": code}
        phase = self.s.loop.data["requests"][-1]["phase"]
        if phase in loop.DEBATE or phase == "decide":
            self.now += 3600 if self.test_mode == "planning" else 1080/13
        elif phase in loop.TOOLS:
            self.now += 15
        else:
            self.now += 40
        result = super().ask(ai, cfg, directory, prompt, field, minutes, poll, rules, **extra)
        if phase == "compare":
            self.compares.append((ai, self.calls[-1][-1], minutes))
        return result

    def sealed(self, tool, place, folder, progress):
        program = self.program(tool, place, folder, None, ())
        def draw(data, check):
            self.draws.append((tool, self.held, data))
            self.now += 60 if data["clip"] else 17
            if self.test_mode == "long draw" and data["clip"]:
                self.now += self.s.loop.left() + 1
            check()
            (folder / data["to"]).write_bytes(MP4 if data["clip"] else PNG)
        program.make = draw
        return program

    def ff(self, args, folder, check, *rest):
        if self.test_mode == "bad mix" and args[-1] == "mix.wav":
            raise ValueError("No sound mix.")
        if args[-1] == "film.mp4":
            self.now += 12
        return super().ff(args, folder, check, *rest)

    def play(self, mode=""):
        self.test_mode = mode
        self.start(make=True)
        return self.result()

    def test_four_scenes_in_an_hour(self):
        d = self.play()
        self.assertEqual(d["status"], "your turn", d["reason"])
        self.assertEqual(len(self.joins), 1)
        self.assertLessEqual(d["elapsed"], 3600)
        self.assertEqual({n for n, *_ in self.scene_calls}, {1, 2, 3, 4})
        self.assertEqual(len(self.scene_calls), 4)
        self.assertEqual({ai for _, ai, *_ in self.scene_calls[1:]}, set(studio.TEAM))
        self.assertEqual(len(self.draws), 8)
        self.assertEqual(len(self.compares), 8)
        for i, (n, ai, data, minutes) in enumerate(self.scene_calls):
            if i:
                self.assertIn("shape_number = 1", data["accepted scene"])
            self.assertLessEqual(minutes, 8)
            picture, clip = [d["pieces"][f"{n}-{kind}"]["versions"][0] for kind in ("picture", "clip")]
            self.assertEqual(picture["scene"], clip["scene"])
            for v in (picture, clip):
                self.assertEqual(d["authors"][v["by"]], ai)
                self.assertNotEqual(v["by"], v["comparisons"][0]["by"])
            self.assertIn("Move at the end", clip["sent_text"])
        for i, (tool, held, data) in enumerate(self.draws):
            self.assertEqual((tool, held, data["clip"]), ("blender", 1, bool(i % 2)))
            if i % 2 == 0:
                self.assertEqual(data["at"], 0)
                self.assertEqual(data["code"], self.draws[i+1][2]["code"])
                self.assertEqual(self.compares[i][2], 2)
                self.assertIn("First frame", self.compares[i][1]["moment"])
                self.assertIn("wishes for the finished clip", self.compares[i+1][1])
        self.assertAlmostEqual(d["spent"]["plan"], 1140)
        self.assertEqual(d["spent"]["cut"], 12)
        self.assertEqual(d["spent"]["review"], 240)
        self.assertAlmostEqual(sum(d["spent"].values()), d["elapsed"])

    def test_remotion_pair(self):
        self.tools = {"remotion"}
        d = self.play()
        self.assertEqual(d["status"], "your turn")
        self.assertEqual(len(self.scene_calls), 4)
        self.assertEqual(len(self.draws), 8)
        self.assertTrue(all(tool == "remotion" and not held for tool, held, _ in self.draws))

    def test_failed_mix_still_leaves_a_silent_draft(self):
        d = self.play("bad mix")
        w = loop.best(d)
        self.assertIn("pictures only", w["notes"])
        self.assertEqual(self.joins[0].count("zoompan"), 4)
        self.assertTrue(d["pieces"]["1-clip"]["take"])
        self.assertFalse(w["takes"]["1-clip"])

    def test_one_slow_writer(self):
        d = self.play("slow")
        self.assertEqual(len(self.scene_calls), 4)
        self.assertEqual(len(self.draws), 8)
        self.assertTrue(loop.best(d)["draft"])
        self.assertLessEqual(d["elapsed"], 3600)

    def test_one_failed_writer(self):
        d = self.play("fail")
        self.assertLessEqual(d["elapsed"], 3600)
        self.assertEqual(len(self.scene_calls), 4)
        self.assertTrue(loop.best(d)["draft"])
        self.assertEqual(len(self.draws), 6)
        self.assertIn("unknown", d["pieces"]["3-clip"]["objection"])
        self.assertEqual(sum(o["state"] == "unknown" for o in d["orders"]), 1)

    def test_only_the_two_switched_on_writers(self):
        self.s.desk.switched = lambda: ["gpt", "claude"]
        self.wave = threading.Barrier(2, timeout=3, action=self.spend_wave)
        # Two writers for the middle shots, then one for the last.
        original = self.s.ask
        def ask(*args, **kwargs):
            if args[4] == "code" and "Shape 4" in args[3]:
                self.test_mode = "serial"
            return original(*args, **kwargs)
        self.s.ask = ask
        d = self.play()
        self.assertEqual(d["status"], "your turn")
        self.assertEqual({ai for _, ai, *_ in self.scene_calls[1:3]}, {"gpt", "claude"})
        self.assertNotIn("gemini", [ai for _, ai, *_ in self.scene_calls])
        self.assertNotIn("gemini", [ai for ai, *_ in self.calls])

    def test_stop_every_writer_and_continue_without_replaying(self):
        d = self.play("stop")
        self.assertEqual(d["status"], "stopped")
        self.assertEqual(sum(o["state"] == "unknown" for o in d["orders"]), 3)
        self.assertFalse(self.joins)
        self.start("loop-resume", round=d["run"])
        new = self.result()
        self.assertEqual(len(self.scene_calls), 4)
        self.assertEqual(new["status"], "your turn")
        self.assertTrue(loop.best(new)["draft"])
        self.assertEqual(len(self.draws), 2)

    def test_restart_after_three_sends_keeps_known_sibling(self):
        self.play("crash")
        d = self.before_crash
        siblings = [o for o in d["orders"] if o["state"] == "sent"]
        self.assertEqual(len(siblings), 3)
        for i, o in enumerate(siblings[1:], 1):
            o["id"] = str(i) * 16  # no receipt after the crash
        studio.write(self.s.loop.path(self.ident, d["run"]), d)
        studio.write(self.s.kept, dict(id=self.ident, round=d["run"], loop=True))
        self.s.resume()
        after = self.result()
        self.assertEqual(after["status"], "your turn")
        self.assertEqual(len(self.scene_calls), 4)
        self.assertEqual(sum(o["state"] == "unknown" for o in after["orders"]), 2)
        self.assertEqual(after["pieces"]["2-clip"]["versions"][0]["scene"], siblings[0]["id"])

    def test_slow_draw_leaves_a_cut_and_a_review(self):
        d = self.play("long draw")
        self.assertEqual(d["status"], "limit", d["reason"])
        self.assertLessEqual(d["elapsed"], 3600)
        self.assertEqual(loop.best(d)["included"], [1])
        self.assertEqual(len(loop.best(d)["vote"]), 3)
        self.assertIn("zoompan", self.joins[0])
        gaps = "\n".join(loop.gaps(d, loop.best(d)))
        self.assertIn("Shot 2 was left out", gaps)
        self.assertIn("Move at the end", gaps)
        self.assertIn("slow move", gaps)

    def test_shorten_in_order_then_finish_from_the_four_pictures(self):
        self.q["minutes"] = 40
        d = self.play()
        self.assertEqual(d["status"], "limit", d["reason"])
        self.assertEqual(d["pace"]["remakes"], 0)
        self.assertEqual(len(d["pace"]["skip"]), 4)
        self.assertEqual(self.joins[0].count("zoompan"), 4)
        self.assertLessEqual(d["elapsed"], 2400)
        self.start("loop-resume", round=d["run"], minutes=1)
        self.assertEqual(self.result()["status"], "limit")
        self.assertEqual(len(self.joins), 1)
        self.start("loop-resume", round=d["run"])
        new = self.result()
        self.assertEqual(new["status"], "your turn", new["reason"])
        self.assertEqual(len(self.scene_calls), 4)
        self.assertEqual(len(self.draws), 8)
        self.assertNotIn("zoompan", self.joins[-1])
        self.assertEqual(len(new["watches"]), 2)
        self.assertIn("slow move", str(loop.gaps(new, new["watches"][0])))

    def test_fewer_shots_keep_the_full_list_and_leave_sound_gaps(self):
        self.q["minutes"] = 41
        self.s.call = None
        studio.write(self.s.root / "times.json", {"blender-picture": 120})
        def voice(phase, raw, ctx):
            self.choices(phase, raw, ctx)
            if phase == "decide":
                raw["cut"]["shots"][0].update(voice="EN - Stop", fx="Wind")
        self.change = voice
        d = self.play("serial")
        self.assertEqual(d["status"], "limit", d["reason"])
        w = loop.best(d)
        self.assertEqual(len(d["cut"]["shots"]), 4)
        self.assertEqual(w["included"], [1, 2])
        self.assertEqual(self.joins[0].count("zoompan"), 2)
        report = " ".join(self.s.get(dict(id=self.ident, loop="latest"))["gaps"][w["film"]])
        for phrase in ("Shot 1 has no English voice", "Shot 1 has no sound", "Shot 3 was left out"):
            self.assertIn(phrase, report)

    def test_week_of_all_writers_and_resume(self):
        d = self.play("week")
        self.assertEqual(d["status"], "limit")
        self.assertEqual([u["used"] for u in d["usage"].values()], [3]*3)
        self.assertEqual(loop.best(d)["included"], [1])
        self.assertEqual(len(self.draws), 2)
        q = dict(do="loop-resume", round=d["run"], id=self.ident, version=1)
        for missing in (dict(minutes=10, week=3), dict(included_only=True)):
            with self.assertRaises(ValueError):
                self.s.do(q | missing)
        self.start("loop-resume", round=d["run"])
        after = self.result()
        self.assertEqual(after["status"], "your turn", after["reason"])
        self.assertEqual(len(self.scene_calls), 4)
        self.assertEqual(len(self.draws), 8)
        self.assertEqual(after["earlier"][0]["usage"], d["usage"])
        self.assertEqual(len(self.joins), 2)

    def test_all_time_in_planning(self):
        bounds = self.s.get(dict(id=self.ident, loop="estimate"))["estimate"]
        self.assertGreater(bounds[1], bounds[0])
        self.assertFalse(self.calls)
        d = self.play("planning")
        self.assertEqual(d["status"], "limit")
        self.assertFalse(self.scene_calls or self.draws or self.joins)
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(d["spent"]["plan"], 3600)

    def test_planning_deadline_uses_a_finished_proposal(self):
        self.q["minutes"] = 34
        d = self.play("serial")
        self.assertTrue(d["shortened"])
        self.assertTrue(d["cut"])
        self.assertTrue(self.joins)
        self.assertLessEqual(d["elapsed"], 34 * 60)
        self.assertFalse(any(o["runs"] == "money" for o in d["orders"]))

    def test_previous_version_stopped_with_only_shot_two_picture(self):
        # Invent the old v2 state directly. It has no new timing, wish or pairing fields.
        d = loop.new(self.p, {}, self.q | {"make": True})
        shots = [dict(id=str(i)*16, shot=f"Shape {i}", seconds=5, voice="", fx="") for i in range(1, 5)]
        shots[0]["voice"] = "EN - Now"
        d.update(cut=dict(shots=shots, hook="Shapes", question="Where?", music="Silence"),
                 settled=True, decision=dict(winner="A", proposer="A", totals={}, reasons={}, dissent={}),
                 status="limit", elapsed=3600, usage={"A": dict(used=3, left=87)})
        d["pieces"] = loop.pieces(d, {})
        d["table"] = {k: dict(tool="blender-"+p["kind"], name="Local", runs="pc", seconds=60)
                      for k, p in d["pieces"].items()}
        loop.prepare(d)
        folder = self.s.folder(self.ident)
        for i, k in enumerate(("1-picture", "1-clip", "2-picture"), 1):
            p = d["pieces"][k]
            scene, take = f"{i+50:016x}", f"{i:016x}"
            self.s.keep(self.ident, scene, "json", json.dumps(dict(code=f"import bpy\nold_shape = {i}")).encode())
            self.s.keep(self.ident, take, "png" if i != 2 else "mp4", PNG if i != 2 else MP4)
            self.s.note(self.ident, dict(id=take, shot=p["shot_id"], makes=p["kind"], scene=scene,
                                         state="done", kind="png" if i != 2 else "mp4", loop=d["run"], seconds=5))
            loop.made(d, k, take, "Local", "A", scene=scene, evidence=dict(viewers=["B"]))
            loop.compare(d, dict(by="B", score=9, verdict="fits", change=""))
        voice = "1-voice-en"
        take = "a"*16
        d["table"][voice]["tool"] = "chatterbox-voice"
        self.s.keep(self.ident, take, "wav", WAV)
        self.s.note(self.ident, dict(id=take, shot=shots[0]["id"], makes="voice", lang="en",
                                     state="done", kind="wav", loop=d["run"], seconds=1))
        loop.made(d, voice, take, "Local", evidence=dict(word_check="Match"))
        loop.compare(d, dict(by="B", score=9, verdict="fits", change=""))
        old = loop.selected(d)
        studio.write(self.s.loop.path(self.ident, d["run"]), d)
        before = self.s.get(dict(id=self.ident, loop="latest"))["estimate"]
        self.assertLess(before[0], before[1])
        self.assertGreater(before[0], 0)
        self.assertGreater(film_time.estimate(d, {"blender-clip": 100})[0], before[0])
        self.test_mode = "serial"
        self.start("loop-resume", round=d["run"], minutes=30)
        new = self.result()
        self.assertEqual(new["status"], "your turn", new["reason"])
        self.assertEqual([p["id"] for p in new["cut"]["shots"]], [p["id"] for p in shots])
        self.assertEqual(new["decision"], d["decision"])
        self.assertEqual(new["orders"][0]["piece"], "2-clip")
        self.assertIn("old_shape = 3", self.draws[0][2]["code"])
        self.assertEqual(Counter(n for n, *_ in self.scene_calls), {3: 1, 4: 1})
        self.assertEqual(len(self.draws), 5)
        self.assertTrue(all(loop.selected(new)[k] == take for k, take in old.items() if take))
        self.assertEqual(new["base_time"], 3600)
        self.assertEqual(new["earlier"][0]["usage"]["A"]["used"], 3)
        self.assertEqual(self.s.get(dict(id=self.ident, loop="latest"))["estimate"], [0, 0])
