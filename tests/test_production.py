"""Small films made entirely of invented orders, evidence and answers."""
import json
import unittest

from test_loop import HOSTILE, LIMITS, SAME, fake, film, options
import loop


def fault(**over):
    return dict(shot=1, piece="1-picture", wrong=HOSTILE, action="remake", about="appearance",
                weight=4, basis="plan", change="Blue sky") | over


def answer(prompt, phase, **over):
    ctx = json.loads(prompt.rsplit("\n", 1)[1])
    if phase == "vote":
        return {"votes": {k: dict(agree=True) for k in ctx["faults"]}}
    if phase == "watch":
        return dict(faults=[])
    if phase == "compare":
        return dict(verdict="fits", score=9)
    if phase == "route":
        return dict(step=4, changes={"1-picture": "Blue"})
    return fake(prompt)


class Process(unittest.TestCase):
    def play(self, n=3, change=lambda *args: None, start=None):
        d = start or loop.new(film(n), SAME, LIMITS | {"make": True})
        self.prompts = []
        for i in range(150):
            d = json.loads(json.dumps(d))
            turn = loop.next_turn(d)
            if not turn:
                self.assertEqual(d["status"], "your turn")
                return d
            phase, who = turn
            take = f"{i:016x}"
            if phase == "make":
                self.assertNotEqual(d["table"][who]["runs"], "money")
                loop.made(d, who, take, "Local")
            elif phase == "inspect":
                p = d["pieces"][who]
                info = (dict(viewers=loop.team(d), frames=[0]) if p["kind"] in loop.VISUAL
                        else dict(seconds=1, levels=[-20]))
                loop.current(d)["evidence"] = loop.evidence(p, info, [[HOSTILE, 0, 1]])
            elif phase == "join":
                loop.joined(d, take)
            elif phase == "sample":
                d["watches"][-1]["evidence"] = dict(viewers=["A"], frames=[1])
            else:
                tools = options(d)
                prompt, field = loop.begin(d, turn, tools)
                self.prompts.append((phase, who, json.loads(prompt.rsplit("\n", 1)[1])))
                self.assertNotRegex(prompt.replace("Keep Gemini!", "").lower(), "gpt|gemini|claude|private note")
                reply = answer(prompt, phase)
                change(d, phase, who, reply)
                self.assertIn(field, reply)
                loop.finish(d, reply, tools)
                self.assertEqual(d["requests"][-1]["state"], "done")
        self.fail("Did not finish")

    def test_from_wish_with_two_and_three(self):
        for n in (2, 3):
            d = self.play(n)
            self.assertEqual(d["step"], 6)
            self.assertEqual(len(d["requests"]), 7*n + 2 + 7)
            for k, p in d["pieces"].items():
                v, = p["versions"]
                self.assertNotEqual(v["comparisons"][0]["by"], v["chooser"])
                self.assertEqual(loop.best(d)["takes"][k], v["take"])
                if p["lang"]:
                    self.assertEqual(v["evidence"]["word_check"], "Different from script")
                    self.assertEqual(v["evidence"]["words"][0][0], HOSTILE)
            self.assertEqual(loop.evidence({"kind": "voice", "direction": "¡Vamos!"}, {},
                                           [["vamos", 0, .3]])["word_check"], "Match")

    def test_best_of_three_and_no_fourth(self):
        def change(d, phase, who, reply):
            if phase == "compare":
                i = d["pieces"][d["checking"]]["attempts"]
                reply.update(verdict="remake", about="appearance", change="Try "+str(i), score=[2, 7, 5][i-1])
        d = self.play(change=change)
        for p in d["pieces"].values():
            a, b, c = p["versions"]
            self.assertEqual((p["take"], p["objection"][-5:], c["wording"]), (b["take"], "Try 2", "Try 2"))

    def test_only_appearance_can_send_a_picture_back(self):
        for reason in ("movement", "timing", "sound"):
            def change(d, phase, who, reply):
                if phase == "compare" and d["checking"] == "1-picture":
                    reply.update(verdict="fits" if reason == "sound" else "remake", change="Wait until later")
                    if reason:
                        reply["about"] = reason
            d = self.play(change=change)
            self.assertEqual(d["pieces"]["1-picture"]["attempts"], 1)
            picture, clip = [ctx for phase, _, ctx in self.prompts if phase == "compare"][:2]
            self.assertIn("moment", picture)
            if reason == "sound":
                self.assertNotIn("wishes for the finished clip", clip)
                self.assertEqual(d["pieces"]["1-sound"]["wishes"][0]["change"], "Wait until later")
                self.assertNotIn("wishes", d["pieces"]["1-voice-en"])
                self.assertEqual(d["pieces"]["1-voice-en"]["wording"], "Go!")
            else:
                self.assertEqual(clip["wishes for the finished clip"][0]["change"], "Wait until later")

    def test_independent_watch_then_votes(self):
        def change(d, phase, who, reply):
            if phase == "watch" and who == "A":
                reply.update(faults=[fault(basis="frame", weight=5)] * 6)
        for n in (2, 3):
            d = self.play(n, change)
            self.assertEqual(len(d["watches"]), 3)
            for w in d["watches"]:
                self.assertEqual(len(loop.faults(w)), 5)
                first = loop.faults(w)["A1"]
                self.assertEqual(first["only"], "Seen by one AI only")
                self.assertEqual(first["wrong"], HOSTILE)
                self.assertEqual(len(first["agree"]), n-1)
            for phase, a, data in self.prompts:
                if phase == "watch":
                    self.assertNotIn("faults", data)
                    self.assertEqual(a == "A", "frames" in data["evidence"])
            self.assertEqual(len(d["pieces"]["1-picture"]["versions"]), 3)

    def test_picture_change_retries_once_on_compare_and_watch(self):
        for phase in ("compare", "watch"):
            for correction in ("appearance", "appearence", None):
                d = self.play()
                d.update(status="working", step=4)
                if phase == "compare":
                    loop.made(d, "1-picture", "a"*16, "Local", evidence=dict(viewers=["B", "C"]))
                    bad = dict(verdict="remake", change="Blue sky", score=3)
                else:
                    loop.joined(d, "a"*16, evidence=dict(viewers=["A"]))
                    bad = fault()
                    del bad["about"]
                turn = loop.next_turn(d)
                self.assertEqual(turn[0], phase)
                for attempt in range(2):
                    prompt, _ = loop.begin(d, turn)
                    self.assertIn('"about":"appearance"', prompt)
                    if attempt:
                        self.assertIn("Try once more", prompt)
                        bad["about"] = correction
                    loop.finish(d, bad if phase == "compare" else dict(faults=[bad]), unknown=attempt and correction is None)
                    if not attempt:
                        self.assertEqual(loop.next_turn(d), turn)
                self.assertNotEqual(loop.next_turn(d), turn)
                self.assertNotIn("wishes", d["pieces"]["1-clip"])
                if phase == "compare":
                    p = d["pieces"]["1-picture"]
                    self.assertTrue(p["objection"])
                    self.assertEqual(p["state"], "todo" if correction == "appearance" else "kept")
                else:
                    faults = d["watches"][-1]["watch"]["A"]
                    self.assertEqual([x["piece"] for x in faults], ["1-picture"] if correction == "appearance" else [])

    def test_watch_retry_directs_sound_to_audio(self):
        d = self.play()
        d.update(status="working")
        loop.joined(d, "a"*16, evidence={})
        turn = loop.next_turn(d)
        loop.begin(d, turn)
        loop.finish(d, dict(faults=[fault(about="sound")]))
        self.assertEqual(loop.next_turn(d), turn)
        prompt, _ = loop.begin(d, turn)
        retry = prompt.split("Try once more", 1)[1].split("Everything below")[0]
        self.assertNotIn('"sound"', retry)
        for word in ("appearance", "clip", "audio"):
            self.assertIn(word, retry)
        loop.finish(d, dict(faults=[fault(piece="1-sound", about="sound")]))
        self.assertEqual(d["watches"][-1]["watch"]["A"][0]["piece"], "1-sound")

    def test_chooser_can_see_another_writers_picture(self):
        for n in (2, 3):
            d = self.play(n)
            d.update(status="working", step=4)
            loop.made(d, "1-picture", "a"*16, "Local", by="B", evidence=dict(viewers=["A", "B"]))
            self.assertEqual(loop.next_turn(d), ("compare", "A"))
            loop.begin(d, ("compare", "A"))
            loop.finish(d, unknown=True)
            self.assertEqual(loop.next_turn(d)[0], "join")

    def test_remake_waits_with_original_objection(self):
        d = self.play()
        d.update(status="working", step=4, pace=dict(remakes=0, skip={}))
        p = d["pieces"]["1-clip"]
        p.update(state="todo", objection="Move more smoothly")
        self.assertEqual(loop.next_turn(d)[0], "join")
        self.assertIn("1-clip", d["pace"]["skip"])
        self.assertEqual((p["state"], p["objection"]), ("todo", "Move more smoothly"))
        d["pace"].update(remakes=1, skip={})
        self.assertEqual(loop.next_turn(d), ("make", "1-clip"))

    def test_fuller_cut_before_votes(self):
        d = self.play()
        old = loop.best(d)
        old["takes"]["1-clip"] = None
        loop.joined(d, "a"*16)
        self.assertEqual(loop.best(d)["film"], "a"*16)
        self.assertIs(loop.best(d), d["watches"][-1])

    def test_gaps_for_missing_left_out_and_moving_text(self):
        d = self.play()
        for p in d["pieces"].values():
            p.pop("take", None)
        loop.missing(d, "1-picture", "The draw failed.")
        lines = loop.gaps(d)
        self.assertIn("Shot 1 has no picture.", lines)
        self.assertIn("Shot 1 · picture · The draw failed.", lines)
        loop.joined(d, "b"*16, included=[])
        w = d["watches"][-1]
        self.assertIn("Shot 1 was left out.", loop.gaps(d, w))
        self.assertNotIn("has no", str(loop.gaps(d, w)))
        w["included"] = [1]
        w["takes"]["1-moving"] = "c"*16
        self.assertNotIn("no clip", str(loop.gaps(d, w)))

    def test_branch_drops_early_planning_notice(self):
        old = self.play()
        old.update(shorten=True, shortened=True)
        branch = loop.branch(old, dict(message="e"*16, text="New idea", step=2))
        self.assertNotIn("shorten", branch)
        self.assertNotIn("shortened", branch)
        d = self.play(start=branch)
        self.assertNotIn("Planning ended early.", loop.gaps(d, loop.best(d)))

    def test_timing_at_screening_cannot_remake_the_picture(self):
        def change(d, phase, who, reply):
            if phase == "watch" and who == "A" and len(d["watches"]) == 1:
                reply["faults"] = [fault(about="timing", change="Move later")]
        d = self.play(change=change)
        self.assertEqual(len(d["pieces"]["1-picture"]["versions"]), 1)
        self.assertEqual(d["pieces"]["1-clip"]["versions"][-1]["wording"], "Move later")

    def test_weight_order_and_disagreement(self):
        def change(d, phase, who, reply):
            if phase == "watch" and who == "A":
                reply.update(faults=[fault(), fault(weight=5, change="Heavy")])
            if phase == "vote" and who == "B":
                reply["votes"] = {k: dict(agree=False, why=HOSTILE) for k in reply["votes"]}
        self.assertEqual(len(self.play(2, change)["watches"]), 1)
        d = self.play(3, change)
        self.assertEqual(d["pieces"]["1-picture"]["versions"][1]["wording"], "Heavy")
        self.assertEqual(loop.faults(loop.best(d))["A1"]["disagree"], {"B": HOSTILE})

    def test_nudge_routes_and_parent_unchanged(self):
        old = self.play()
        before = json.dumps(old)
        for step in (2, 3, 4, 5):
            def change(d, phase, who, reply):
                if phase == "route":
                    reply.update(step=step if who != "A" else 2)
            d = self.play(change=change, start=loop.branch(old, dict(message="f"*16, text="   Keep Gemini! ")))
            self.assertEqual(d["nudges"][-1]["step"], step)
            self.assertEqual(len([1 for phase, _, data in self.prompts if phase == "route"
                                  and data["messages"][0]["text"] == "   Keep Gemini! "]), 3)
            self.assertEqual(sum(r["phase"] == "compare" for r in d["requests"]), int(step != 5))
            self.assertEqual(d["pieces"]["1-sound"]["take"], old["pieces"]["1-sound"]["take"])
            self.assertEqual(json.dumps(old), before)

    def test_heaviest_fault_made_first(self):
        def change(d, phase, who, reply):
            if phase == "watch" and who == "A" and len(d["watches"]) == 1:
                reply.update(faults=[fault(), fault(piece="1-sound", weight=5)])
        d = self.play(change=change)
        checks = [r["piece"] for r in d["requests"] if r["phase"] == "compare"]
        self.assertEqual(checks[-2:], ["1-sound", "1-picture"])

    def test_recut_and_change_plan(self):
        def change(d, phase, who, reply):
            if phase == "decide":
                shot, = reply["cut"]["shots"]
                reply["cut"]["shots"] = [dict(shot, seconds=2), dict(shot, seconds=2, shot="Night")]
            if phase == "watch" and who == "A" and len(d["watches"]) == 1:
                reply.update(faults=[fault(action="cut", seconds=3),
                                     fault(piece="2-picture", shot=2, action="plan")])
        d = self.play(change=change)
        first, last = d["watches"]
        self.assertEqual([x["seconds"] for x in first["cut"]["shots"]], [2, 2])
        self.assertEqual([x["seconds"] for x in last["cut"]["shots"]], [3, 1])
        self.assertEqual(last["cut"]["shots"][1]["shot"], "Blue sky")
        self.assertEqual(first["takes"]["1-picture"], last["takes"]["1-picture"])

    def test_no_self_review_even_for_an_old_table(self):
        d = self.play(2)
        d.update(status="working", step=4)
        loop.made(d, "1-picture", "a"*16, "Other maker", by="B", evidence={})
        self.assertIsNone(loop.reviewer(d))
        self.assertEqual(loop.next_turn(d)[0], "join")
        self.assertIn("independent", d["pieces"]["1-picture"]["objection"])

    def test_split_vote_and_override(self):
        old = self.play(2)
        def change(d, phase, who, reply):
            if phase == "route":
                reply["step"] = 5 if who == "A" else 3
        for forced in (None, 4):
            q = dict(message="e"*16, text="Once", step=forced)
            d = self.play(change=change, start=loop.branch(old, q))
            self.assertEqual(d["nudges"][-1]["step"], forced or 3)

    def test_blind_comparison_cannot_invent_a_visual_fault(self):
        d = self.play()
        d.update(step=4, status="working")
        loop.made(d, "1-picture", "a"*16, "Local", evidence={})
        self.assertEqual(loop.next_turn(d)[0], "join")
        p = d["pieces"]["1-picture"]
        self.assertEqual(p["state"], "kept")
        self.assertIn("No independent reviewer had pictures", p["objection"])
        self.assertIsNone(p["versions"][-1]["comparisons"][0]["by"])

    def test_scoped_debate_keeps_unrelated_directions_and_versions(self):
        old = self.play()
        def change(d, phase, who, reply):
            if phase == "decide":
                reply["cut"]["shots"][0].update(shot="Blue", fx="New", voice="")
                reply["moving"] = {}
                reply["cut"]["music"] = "Silence"
        d = self.play(change=change, start=loop.branch(old, dict(message="f"*16, text="Blue", step=2)))
        self.assertEqual(d["affected"], ["1-picture"])
        self.assertEqual(d["cut"]["shots"][0]["fx"], "Wind")
        self.assertEqual(d["cut"]["music"], "Flute")
        self.assertEqual(d["pieces"]["1-moving"]["versions"], old["pieces"]["1-moving"]["versions"])

    def test_replacing_a_source_picture_updates_only_its_dependent_clip(self):
        old = self.play()
        old["pieces"]["1-clip"]["versions"][0]["of"] = old["pieces"]["1-picture"]["take"]
        d = self.play(start=loop.branch(old, dict(message="a"*16, text="Blue")))
        self.assertEqual(d["affected"], ["1-picture", "1-clip"])
        self.assertEqual([r["piece"] for r in d["requests"] if r["phase"] == "compare"], d["affected"])

    def test_three_distinct_routes_take_earliest_and_weak_faults_do_nothing(self):
        old = self.play()
        def change(d, phase, who, reply):
            if phase == "route":
                reply["step"] = {"A": 5, "B": 4, "C": 3}[who]
            if phase == "watch":
                reply["faults"] = [fault(weight=3)]
        d = self.play(change=change, start=loop.branch(old, dict(message="d"*16, text="New sky")))
        self.assertEqual(d["nudges"][-1]["step"], 3)
        self.assertEqual(len(d["watches"]), 1)

    def test_an_unknown_vote_is_no_agreement(self):
        d = self.play(2)
        d.update(status="working", step=5)
        w = d["watches"][0]
        w.update(watch={"A": [fault(id="A1")], "B": []}, vote={"A": {}})
        loop.begin(d, loop.next_turn(d))
        loop.finish(d, unknown=True)
        self.assertIsNone(loop.next_turn(d))
        self.assertEqual(loop.faults(w)["A1"]["agree"], [])
        self.assertEqual(d["status"], "your turn")


if __name__ == "__main__":
    unittest.main()
