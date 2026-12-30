"""The real loop with a shared pretend clock, writers, renderers and cutter."""
from collections import Counter
import json
import threading
from unittest.mock import patch

import test_loop
from test_loop_worker import FilmService, MP4, PNG, WAV
from test_production import fault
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
        if phase == "compare" and ctx["piece"] == "1-picture" and self.test_mode in ("wish", "long draw"):
            raw.update(verdict="remake", about="timing", change="Move at the end")
        if phase == "compare" and self.test_mode == "wish" and ctx["piece"] == "1-clip":
            raw.update(wishes_met=True)
        if phase == "compare" and self.test_mode == "remake" and ctx["piece"] == "1-clip" and len(self.draws) == 2:
            raw.update(verdict="remake", change="Shape 1 should move faster", score=3)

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
            if self.test_mode == "fast":
                self.now += 30
            elif n == 1 or n == 4 and len(loop.team(self.s.loop.data)) == 2 and self.test_mode != "resume":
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
            if "earlier program" in data:
                code += "\n// revised" if "remotion" in self.tools else "\n# revised"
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
            if self.test_mode == "broken" and len(self.draws) == 1:
                raise ValueError("This scene could not be drawn.")
            if self.test_mode == "long draw" and data["clip"]:
                self.now += self.s.loop.left() + 1
            check()
            (folder / data["to"]).write_bytes(MP4 if data["clip"] else PNG)
        program.make = draw
        return program

    def ff(self, args, folder, check, *rest):
        if self.test_mode == "fail cut" and args[-1] in ("mix.wav", "film.mp4"):
            raise ValueError("Could not join.")
        if self.test_mode == "bad mix" and args[-1] == "mix.wav":
            raise ValueError("No sound mix.")
        if args[-1] == "film.mp4":
            self.now += 12
        return super().ff(args, folder, check, *rest)

    def play(self, mode=""):
        self.test_mode = mode
        self.start(make=True)
        return self.result()

    def four_shots(self, size, resume):
        self.p = self.s.do({"do": "create", "film": test_loop.film(size) | {"seconds": 20}})["film"]
        self.ident = self.q["id"] = self.p["id"]
        self.wave = threading.Barrier(2 if resume else size, timeout=3, action=self.spend_wave)
        with patch("secrets.SystemRandom.shuffle", return_value=None):
            if resume:
                d = self.previous_run()
                studio.write(self.s.loop.path(self.ident, d["run"]), d)
                self.test_mode = "resume"
                self.start("loop-resume", round=d["run"], minutes=40)
                return self.result()
            return self.play()

    def test_six_minute_scenes_from_start_and_continue(self):
        for size in (2, 3):
            for resume in (False, True):
                with self.subTest(size=size, resume=resume):
                    self.scene_calls.clear()
                    self.compares.clear()
                    d = self.four_shots(size, resume)
                    self.assertEqual(d["status"], "your turn", d["reason"])
                    self.assertLessEqual(d["elapsed"], film_time.end(d))
                    self.assertEqual(len(self.scene_calls), 2 if resume else 4)
                    self.assertEqual(len(self.compares), 5 if resume else 8)
                    self.assertEqual(loop.gaps(d, loop.best(d)), [])
                    self.assertTrue(all(loop.best(d)["takes"].values()))
                    for p in d["pieces"].values():
                        v, = p["versions"]
                        a = v["comparisons"][0]["by"]
                        self.assertNotEqual(a, v["by"])
                        self.assertIn(a, v["evidence"]["viewers"])

    def test_nudge_back_to_debate_or_tools_has_time_to_plan(self):
        old = self.play("fast")
        for step in (2, 3):
            def slow_route(phase, ai):
                if step == 3 and phase == "route":
                    self.now += 30
            self.after = slow_route
            self.start("loop-nudge", round=old["run"], message=str(step)*16, text="Plan again", step=step, minutes=120)
            d = self.result()
            self.assertEqual(d["status"], "your turn", d["reason"])
            if step == 2:
                self.assertEqual(set(loop.answers(d, "propose")), set(loop.team(d)))
            self.assertTrue(loop.answers(d, "settle"))
            self.assertFalse(d.get("shortened"))

    def test_hard_limit_during_make_or_cut(self):
        for phase, extra in (("compare", -5), ("compare", 0), ("compare", 95), ("cut", 91)):
            with self.subTest(phase=phase, extra=extra):
                self.calls.clear()
                original = self.s.finish
                def expire(step, ai):
                    if phase != step or extra == 95 and not self.compares:
                        return
                    d = self.s.loop.data
                    self.now = d["since"] + film_time.end(d) - d["elapsed"] + extra
                def finish(*args):
                    if phase == "cut":
                        self.now += extra
                    original(*args)
                self.compares.clear()
                self.after = expire
                with patch.object(self.s, "finish", side_effect=finish):
                    d = self.play()
                self.assertEqual(d["status"], "limit", d["reason"])
                self.assertEqual(bool(d["watches"]), phase == "compare")
                self.assertFalse(any(step in ("watch", "vote") for _, step, _ in self.calls))
                if phase == "compare":
                    self.assertEqual(loop.best(d)["included"], [1])
                    self.assertEqual(bool(loop.best(d)["takes"]["1-clip"]), extra == 95)

    def late_wave(self):
        d = self.s.loop.data
        self.now = d["since"] + film_time.end(d) - d["elapsed"]
        for ai in studio.TEAM:
            self.remaining[ai] -= 5

    def test_weekly_drop_at_deadline_survives_keep(self):
        self.wave = threading.Barrier(3, timeout=3, action=self.late_wave)
        d = self.play()
        self.assertEqual(d["status"], "limit")
        self.control("loop-done", version=1)
        kept = self.result()
        self.assertEqual(kept["status"], "done")
        self.assertEqual([kept["usage"][a]["used"] for a in loop.team(d)], [5]*3)
        self.assertFalse(kept["unmeasured"])

    def test_weekly_drop_at_deadline_survives_continue(self):
        def one_unread():
            self.late_wave()
            self.remaining[self.s.loop.data["authors"]["A"]] = None
        self.wave = threading.Barrier(3, timeout=3, action=one_unread)
        d = self.play()
        self.assertEqual(d["status"], "limit")
        self.assertEqual(d["unmeasured"], ["A"])
        self.assertEqual(loop.best(d)["included"], [1])
        self.remaining[d["authors"]["A"]] = 85
        self.start("loop-resume", round=d["run"])
        after = self.result()
        self.assertEqual(after["status"], "your turn", after["reason"])
        self.assertEqual(len(self.scene_calls), 4)
        self.assertFalse(after["earlier"][0]["unmeasured"])
        for a in loop.team(d):
            self.assertEqual(after["usage"][a]["used"], 5)
            self.assertEqual(after["earlier"][0]["usage"][a]["used"], 5)
            self.assertEqual(after["base_week"][a], 5)

    def test_short_plan_keeps_two_and_tries_unmeasured_scene(self):
        self.s.desk.switched = lambda: ["gpt", "claude"]
        self.q["minutes"] = 10
        def short(step, ai):
            if step == "propose":
                self.now += self.s.loop.left() - 5
        self.after = short
        d = self.play("fast")
        self.assertTrue(d["shortened"])
        self.assertEqual(len(loop.team(d)), 2)
        self.assertEqual([phase for _, phase, _ in self.calls if phase in loop.DEBATE], ["propose"])
        self.assertTrue(self.scene_calls)
        self.assertLess(self.scene_calls[0][-1], 6)
        self.assertTrue(d["watches"])

    def test_planning_timeout_is_unknown_but_not_repeated(self):
        self.s.desk.switched = lambda: ["claude", "gpt"]
        self.q["minutes"] = 10
        def short(step, ai):
            if len(self.calls) == 2:
                self.now += self.s.loop.left()
                raise TimeoutError
        self.after = short
        d = self.play("fast")
        self.assertEqual(d["requests"][1]["state"], "unknown")
        self.assertEqual(len(loop.team(d)), 2)
        self.assertEqual(sum(r["phase"] == "propose" for r in d["requests"]), 2)
        self.assertTrue(d["watches"])

    def test_first_proposal_timeout_keeps_two_and_allows_continue(self):
        self.s.desk.switched = lambda: ["gpt", "claude"]
        for minutes in (8, 10):
            with self.subTest(minutes=minutes):
                self.q["minutes"] = minutes
                def timeout(step, ai):
                    self.now += self.s.loop.left()
                    raise TimeoutError
                self.after = timeout
                d = self.play("fast")
                self.assertEqual(d["status"], "limit", d["reason"])
                self.assertEqual(len(loop.team(d)), 2)
                first, = d["requests"]
                self.assertEqual(first["state"], "unknown")
                self.after = lambda *args: None
                self.start("loop-resume", round=d["run"], minutes=40)
                new = self.result()
                self.assertEqual(new["status"], "your turn", new["reason"])
                self.assertNotIn(first["by"], loop.answers(new, "propose"))

    def test_watch_has_own_retry_after_piece_time_runs_out(self):
        def unclear(phase, raw, ctx):
            self.choices(phase, raw, ctx)
            if phase == "compare":
                raw.update(change="Blue")
                self.now += self.s.loop.left() + 1
            if phase == "watch":
                raw.update(faults=[fault(about=None)])
        self.change = unclear
        with patch.object(self.s, "generate", wraps=self.s.generate) as generate:
            d = self.play("fast")
        prompts = [args[1] for args, _ in generate.call_args_list if args[2] == "faults"]
        self.assertNotIn("Try once more", prompts[0])
        self.assertIn("Try once more", prompts[1])
        self.assertEqual(len(prompts), 2 * len(loop.team(d)))

    def test_clip_uses_saved_picture_when_remake_is_deferred(self):
        d = self.previous_run()
        picture = d["pieces"]["2-picture"]
        picture.update(state="todo", objection="Darker")
        studio.write(self.s.loop.path(self.ident, d["run"]), d)
        self.test_mode = "fast"
        self.start("loop-resume", round=d["run"], minutes=24)
        new = self.result()
        self.assertIn("2-picture", new["pace"]["skip"])
        self.assertNotIn("2-clip", new["pace"]["skip"])
        self.assertTrue(loop.best(new)["takes"]["2-clip"])
        self.assertEqual(new["pieces"]["2-clip"]["versions"][0]["of"], picture["take"])

    def test_short_run_uses_first_scene_time(self):
        for minutes in (10, 15):
            with self.subTest(minutes=minutes):
                self.q["minutes"] = minutes
                start = self.now
                d = self.play("fast")
                self.assertGreater(len(loop.best(d)["included"]), 1)
                # The pretend reviewer always takes 40 seconds, even if given less.
                for r in d["requests"]:
                    self.assertLess(r["started"] - start, film_time.end(d))
                for o in d["orders"]:
                    self.assertLess(o["time"] - start, film_time.end(d))

    def test_short_plan_without_pc_uses_included_tools(self):
        self.tools.clear()
        self.s.card = None
        self.q["minutes"] = 12
        d = self.play()
        self.assertTrue(d["shortened"])
        self.assertEqual(d["table"]["1-picture"]["runs"], "plan")
        self.assertTrue(self.sent)
        self.assertFalse(any(o["runs"] == "money" for o in d["orders"]))

    def test_failed_picture_does_not_repeat_broken_scene(self):
        d = self.play("broken")
        self.assertEqual(len(self.draws), 7)
        self.assertNotIn("scene", d["pieces"]["1-picture"])
        p = d["pieces"]["1-clip"]
        self.assertEqual(p["state"], "needs")
        self.assertIn("could not be drawn", p["objection"])

    def test_failed_cut_clears_both_markers(self):
        d = self.play("fail cut")
        self.assertEqual(d["status"], "paused")
        self.assertNotIn("joining", d)
        self.assertNotIn("joining_details", d)

    def test_empty_reference_uses_five_second_shots(self):
        d = loop.new(self.p | dict(seconds=40), {}, self.q)
        blank = dict(shot="", seconds=40, voice="", fx="")
        d["brief"]["reference"] = dict(shots=[blank])
        estimate = film_time.estimate(d, {})
        d["brief"]["reference"]["shots"] = [dict(blank, shot="Blue", seconds=5)] * 8
        self.assertEqual(estimate, film_time.estimate(d, {}))
        d["brief"]["reference"]["shots"] = [dict(blank, shot="Blue")]
        self.assertLess(film_time.estimate(d, {})[1], estimate[1])

    def test_slow_extra_writer_does_not_cancel_fast_one(self):
        worker = self.s.loop
        worker.data = d = self.previous_run()
        worker.phase = "pieces"
        d.update(since=self.now, status="working", base_time=d["elapsed"],
                 pace=dict(pieces=d["elapsed"]+200, skip={}))
        for a, took in zip("AB", (60, 300)):
            d["orders"].append(dict(id=a.lower()*16, maker=d["authors"][a]+"-scene", took=took, state="done"))
        with patch.object(worker, "run_order") as send:
            worker.make("3-picture")
        send.assert_called_once()
        self.assertEqual(send.call_args.args[1]["piece"], "3-picture")
        self.assertEqual(d["status"], "working")
        self.assertEqual(len(d["orders"]), 3)

    def test_limit_cancels_sibling_writers(self):
        stops = []
        def expire():
            self.now += self.s.loop.left() + 1
            with self.assertRaises(InterruptedError):
                self.s.loop.check()
        self.wave = threading.Barrier(3, timeout=3, action=expire)
        ask = self.s.ask
        def writer(*args, **kwargs):
            answer = ask(*args, **kwargs)
            if args[4] == "code" and self.s.loop.data["status"] == "limit":
                stops.append(kwargs["poll"](False))
                raise InterruptedError
            return answer
        with patch.object(self.s, "ask", side_effect=writer):
            d = self.play()
        self.assertEqual(stops, [("off", "")]*3)
        self.assertEqual(sum(o["state"] == "unknown" for o in d["orders"]), 3)
        self.assertTrue(d["watches"])

    def test_stop_before_dispatch_clears_the_wave(self):
        one = self.s.one
        def stop(film, order, number):
            with self.s.guard:
                if len(self.scene_calls) == 1 and not self.s.cancel.is_set():
                    self.control("stop")
            return one(film, order, number)
        with patch.object(self.s, "one", side_effect=stop):
            d = self.play()
        self.assertEqual(d["status"], "stopped")
        self.assertEqual([o["state"] for o in d["orders"][-3:]], ["interrupted"]*3)
        self.assertEqual(len(self.scene_calls), 1)

    def test_timeout_before_send_does_not_block_piece(self):
        minutes = self.s.loop.minutes
        def expire(cap):
            if cap == 8:
                self.now += self.s.loop.left() + 1
            return minutes(cap)
        with patch.object(self.s.loop, "minutes", side_effect=expire):
            d = self.play()
        self.assertFalse(self.scene_calls)
        self.assertEqual(d["orders"][0]["state"], "interrupted")
        self.assertFalse(d["pieces"]["1-picture"].get("blocked"))
        self.start("loop-resume", round=d["run"])
        self.assertEqual(self.result()["status"], "your turn")
        self.assertEqual(len(self.scene_calls), 4)

    def test_deadline_while_saving_before_send(self):
        worker = self.s.loop
        save = worker.save
        for kind in ("scene", "compare"):
            self.scene_calls.clear()
            def slow_save():
                save()
                d = worker.data
                if (kind == "scene" and d["orders"] and d["orders"][-1]["state"] == "sent" or
                        kind == "compare" and d["requests"] and d["requests"][-1]["phase"] == "compare"
                        and d["requests"][-1]["state"] == "pending"):
                    self.now = d["since"] + film_time.end(d) - d["elapsed"]
            with patch.object(worker, "save", side_effect=slow_save):
                d = self.play()
            self.assertEqual(d["status"], "limit")
            self.assertFalse(d["unmeasured"])
            self.assertFalse(self.compares)
            if kind == "scene":
                self.assertEqual(d["orders"][0]["state"], "interrupted")
                self.assertFalse(self.scene_calls)
            else:
                self.assertEqual(loop.best(d)["included"], [1])

    def test_order_and_inspection_updates_hold_guard(self):
        held = []
        worker = self.s.loop
        order, inspect, sample = worker.order, worker.inspect, worker.sample
        guard = self.s.guard
        class Observed(dict):
            def update(self, *args, **fields):
                if "evidence" in fields:
                    held.append(guard._is_owned())
                super().update(*args, **fields)
        def observe(*args, **kwargs):
            held.append(guard._is_owned())
            return order(*args, **kwargs)
        def observe_evidence(*args):
            d = worker.data
            rows = d["pieces"][d["checking"]]["versions"] if d["checking"] else d["watches"]
            rows[-1] = Observed(rows[-1])
            return inspect(*args) if args else sample()
        with patch.object(worker, "order", side_effect=observe), patch.object(worker, "inspect", side_effect=observe_evidence), \
                patch.object(worker, "sample", side_effect=observe_evidence):
            d = self.play()
        self.assertEqual(d["status"], "your turn", d["reason"])
        self.assertEqual(len(held), 12 + 8 + 1)
        self.assertTrue(all(held))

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
                self.assertIn(v["comparisons"][0]["by"], v["evidence"]["viewers"])
        for i, (tool, held, data) in enumerate(self.draws):
            self.assertEqual((tool, held, data["clip"]), ("blender", 1, bool(i % 2)))
            if i % 2 == 0:
                self.assertEqual(data["at"], 0)
                self.assertEqual(data["code"], self.draws[i+1][2]["code"])
                self.assertEqual(self.compares[i][2], 2)
                self.assertIn("First frame", self.compares[i][1]["moment"])
        self.assertAlmostEqual(d["spent"]["plan"], 1140)
        self.assertEqual(d["spent"]["cut"], 12)
        self.assertEqual(d["spent"]["review"], 240)
        self.assertAlmostEqual(sum(d["spent"].values()), d["elapsed"])

    def test_paired_wish_edits_the_accepted_scene(self):
        for tool in ("blender", "remotion"):
            self.tools = {tool}
            self.scene_calls.clear()
            self.draws.clear()
            self.compares.clear()
            d = self.play("wish")
            self.assertEqual(d["status"], "your turn", d["reason"])
            self.assertEqual(len(self.scene_calls), 5)
            repair = self.scene_calls[1][2]
            self.assertEqual(repair["earlier program"]["program"], self.draws[0][2]["code"])
            self.assertIn("Move at the end", repair["shot"])
            self.assertIn("revised", self.draws[1][2]["code"])
            self.assertIn("Move at the end", d["pieces"]["1-clip"]["versions"][0]["sent_text"])
            self.assertIn("wishes for the finished clip", self.compares[1][1])
            self.assertEqual(loop.gaps(d, loop.best(d)), [])

    def test_remake_fits_and_edits_clip(self):
        d = self.play("remake")
        self.assertGreaterEqual(d["pace"]["remakes"], 1)
        self.assertEqual(d["pieces"]["1-clip"]["attempts"], 2)
        self.assertEqual(self.scene_calls[1][2]["earlier program"]["program"], self.draws[1][2]["code"])
        self.assertIn("faster", self.scene_calls[1][2]["shot"])
        self.assertIn("revised", self.draws[2][2]["code"])
        self.assertEqual(d["status"], "your turn", d["reason"])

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
        d = self.play()
        self.assertEqual(d["status"], "your turn")
        self.assertEqual({ai for _, ai, *_ in self.scene_calls[1:3]}, {"gpt", "claude"})
        self.assertNotIn("gemini", [ai for _, ai, *_ in self.scene_calls])
        self.assertNotIn("gemini", [ai for ai, *_ in self.calls])
        self.assertEqual(len(self.compares), 8)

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
        self.assertEqual(d["spent"]["cut"], 12)
        self.assertEqual(d["spent"]["review"], 240)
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

    def test_going_on_after_a_late_first_proposal_plans_again(self):
        self.p = self.s.do({"do": "create", "film": test_loop.film(2) | {"seconds": 20}})["film"]
        self.ident = self.q["id"] = self.p["id"]
        self.q["minutes"] = 5
        def late(phase, ai):
            self.now += 310
            raise TimeoutError
        self.after = late
        d = self.play("fast")
        self.assertEqual(d["status"], "limit")
        first, = d["requests"]
        self.assertEqual((first["phase"], first["state"]), ("propose", "unknown"))
        self.after = lambda *args: None
        self.start("loop-resume", round=d["run"], minutes=60)
        after = self.result()
        self.assertEqual(after["status"], "your turn", after["reason"])
        other, = set(loop.team(d)) - {first["by"]}
        self.assertEqual([(r["by"], r["state"]) for r in after["requests"] if r["phase"] == "propose"],
                         [(first["by"], "unknown"), (other, "done")])
        self.assertTrue(loop.best(after))

    def interrupt_plan(self, target, action, at):
        def interrupt(phase, ai):
            d = self.s.loop.data
            if target == "note" and phase == "settle":
                self.control("loop-tell", round=d["run"], message="d"*16, text="Remember the sky.")
            if phase == target:
                if action == "limit":
                    self.now += self.s.loop.left() + 1
                else:
                    self.now = d["requests"][-1]["started"] + at
                    self.control(action, round=d["run"])
                raise InterruptedError
        self.after = interrupt

    def continue_plan(self, target, action, status):
        d = self.result()
        self.assertEqual((d["status"], d["left_out"]), (status, {}), d["reason"])
        lost = d["requests"][-1]
        self.assertEqual((lost["phase"], lost["state"]), (target, "unknown"))
        if action == "loop-pause" and not d.get("through"):
            # Earlier plans have no deadline for planning or record of the shortcut.
            d["version"] = 1
            for key in ("through", "pace", "orders", "shorten"):
                d.pop(key, None)
            studio.write(self.s.loop.path(self.ident, d["run"]), d)
        self.after = lambda *args: None
        self.start("loop-resume", round=d["run"], minutes=120, make=False)
        after = self.result()
        self.assertEqual(after["authors"], d["authors"])
        self.assertFalse(after["left_out"])
        self.assertEqual([r for r in after["requests"] if r["phase"] == target and r["by"] == lost["by"]], [lost])
        return after

    def test_interrupted_planning_keeps_the_writers_and_finishes_only_the_plan(self):
        for size in (2, 3):
            self.p = self.s.do({"do": "create", "film": test_loop.film(size) | {"seconds": 20}})["film"]
            self.ident = self.q["id"] = self.p["id"]
            for target in (*loop.DEBATE, "decide", *loop.TOOLS, "note"):
                seconds = 180 if target in loop.TOOLS else 300
                for action, status in (("stop", "stopped"), ("loop-pause", "paused"), ("limit", "limit")):
                    for at in (0, seconds // 2, seconds - 1) if action != "limit" else (None,):
                        with self.subTest(size=size, phase=target, action=action, at=at):
                            self.interrupt_plan(target, action, at)
                            self.start()
                            after = self.continue_plan(target, action, status)
                            self.assertEqual(after["status"], "ready to make", after["reason"])
                            self.assertFalse(after.get("through") or self.orders or self.joins)
                            self.assertTrue(after["cut"] and after["table"])

    def test_stop_while_choosing_where_to_resume(self):
        for size in (2, 3):
            self.p = self.s.do({"do": "create", "film": test_loop.film(size) | {"seconds": 20}})["film"]
            self.ident = self.q["id"] = self.p["id"]
            old = self.play("fast")
            for at in (0, 90, 179):
                with self.subTest(size=size, at=at):
                    self.interrupt_plan("route", "stop", at)
                    self.start("loop-nudge", round=old["run"], message=f"{at:016x}", text="Plan again", step=2, minutes=120)
                    after = self.continue_plan("route", "stop", "stopped")
                    self.assertEqual(after["status"], "your turn", after["reason"])
                    self.assertTrue(loop.best(after))

    def test_request_limit_before_film_limit_keeps_both_writers(self):
        import trio
        self.p = self.s.do({"do": "create", "film": test_loop.film(2) | {"seconds": 20}})["film"]
        self.ident = self.q["id"] = self.p["id"]
        self.s.call = None
        self.tools.clear()
        for error in (trio.TimedOut("Time up"), trio.Unavailable("Quota exhausted")):
            with self.subTest(error=error):
                def limit(phase, ai):
                    if phase == "decide":
                        raise error
                self.after = limit
                self.start()
                after = self.continue_plan("decide", "limit", "limit")
                self.assertEqual(after["status"], "ready to make")
                self.assertEqual(set(after["pieces"]), set(after["table"]))
                self.assertEqual({row["runs"] for row in after["table"].values()}, {"hand"})

    def test_continue_never_repeats_a_lost_planning_question(self):
        for target in ("decide", "table", "object", "settle"):
            for action, status in (("stop", "stopped"), ("loop-pause", "paused"), ("limit", "limit")):
                with self.subTest(target=target, action=action):
                    def interrupt(phase, ai):
                        d = self.s.loop.data
                        # Quick replies leave time for another question after Continue.
                        self.now = d["requests"][-1]["started"] + 15
                        if phase == target:
                            if action == "limit":
                                self.now += 3601
                            else:
                                self.now += self.s.loop.left() + 1
                                self.s.loop.control(dict(do=action, id=self.ident, round=d["run"]))
                            raise TimeoutError
                    self.after = interrupt
                    d = self.play("fast")
                    self.assertEqual(d["status"], status, d["reason"])
                    lost = d["requests"][-1]
                    self.assertEqual((lost["phase"], lost["state"]), (target, "unknown"))
                    self.assertIn("will not be sent again", lost["reason"])
                    if action == "loop-pause":
                        # An earlier Continue could clear the flag before dispatch.
                        d.pop("shorten", None)
                        studio.write(self.s.loop.path(self.ident, d["run"]), d)
                    self.after = lambda *args: None
                    self.start("loop-resume", round=d["run"], minutes=120)
                    after = self.result()
                    self.assertEqual(after["status"], "your turn", after["reason"])
                    self.assertEqual([r for r in after["requests"] if r["phase"] == target and r["by"] == lost["by"]], [lost])

    def test_last_lost_proposal_ends_the_plan(self):
        self.s.desk.switched = lambda: ["gpt", "claude"]
        self.q["minutes"] = 10
        for whole in (False, True):
            with self.subTest(whole=whole):
                def late(phase, ai):
                    self.now += 601 if whole else self.s.loop.left() + 1
                    raise TimeoutError
                self.after = late
                d = self.play("fast")
                self.assertEqual(d["status"], "limit")
                self.start("loop-resume", round=d["run"])
                after = self.result()
                self.assertEqual([(r["by"], r["state"]) for r in after["requests"]],
                                 [(a, "unknown") for a in loop.team(d)])
                self.assertEqual(after["status"], "incomplete", after["reason"])
                saved = json.loads(self.s.loop.path(self.ident, d["run"]).read_text())
                self.assertEqual(saved["status"], "incomplete", saved["reason"])
                with self.assertRaisesRegex(ValueError, "cannot be continued"):
                    self.start("loop-resume", round=d["run"])

    def test_old_limit_with_no_writer_cannot_continue(self):
        d = loop.new(self.p, {}, self.q | {"make": True})
        loop.exclude(d, "C", "Unavailable")
        d.update(status="limit", requests=[dict(phase="propose", by=a, state="unknown") for a in "AB"])
        studio.write(self.s.loop.path(self.ident, d["run"]), d)
        saved = self.s.get(dict(id=self.ident, loop="latest"))["loop"]
        self.assertEqual(saved["status"], "incomplete")
        with self.assertRaisesRegex(ValueError, "cannot be continued"):
            self.start("loop-resume", round=d["run"])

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

    def previous_run(self, voice_track=False):
        # Invent the old v2 state directly. It has no new timing, wish or pairing fields.
        d = loop.new(self.p, {}, self.q | {"make": True})
        shots = [dict(id=str(i)*16, shot=f"Shape {i}", seconds=5, voice="", fx="") for i in range(1, 5)]
        if voice_track:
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
        return d

    def test_previous_version_stopped_with_only_shot_two_picture(self):
        d = self.previous_run(voice_track=True)
        shots = d["cut"]["shots"]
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
