"""What a resting study waits for: an approved test asks for no second yes, and the next step is in today's words."""
import os, subprocess, sys, types, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import temporary, trio, upnext


def seen(now, request=None):
    if request not in (None, now):
        raise ValueError("This request changed.")
    return {"request": now}


def study(path, *jobs, number=3):
    (path / ".trio").mkdir(parents=True, exist_ok=True)
    return types.SimpleNamespace(dir=path, meta=path / ".trio", state={"round": number}, waiting=lambda: [dict(j) for j in jobs], approval=lambda j, request=None: seen(j["commit"], request))


class Upnext(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(temporary.directory(area="local", tests=True)))
        self.enterContext(mock.patch.dict(os.environ, TRIO_HOME=str(self.root / "home")))
        (self.root / "home").mkdir()
        self.studies = {}
        self.enterContext(mock.patch.object(trio, "Study", lambda p: self.studies[p]))
        self.a, self.b = self.make("A", {"id": "r1", "commit": "aa"}), self.make("B", {"id": "r2", "commit": "bb"}, {"id": "r3", "commit": "cc"})

    def make(self, name, *jobs):
        s = self.studies[str(self.root / name)] = study(self.root / name, *jobs)
        return s

    def test_places_follow_the_order_and_only_name_their_own_study(self):
        for s, j in ((self.b, "r2"), (self.a, "r1")):
            upnext.add(trio, s, j, {"r1": "aa", "r2": "bb"}[j])
        self.assertEqual(upnext.places(trio, self.a, self.a.waiting()), {"r1": (2, 2)})
        self.assertEqual(upnext.places(trio, self.b, self.b.waiting()), {"r2": (1, 2)})  # r3 has no yes, so it still asks
        self.assertEqual(upnext.says((2, 2)), "Approved for the graphics card (2 of 2 in the row). Start in Experiments")
        self.assertEqual(upnext.says((1, 1)), "Approved for the graphics card. Start in Experiments")

    def test_a_test_that_began_makes_room_and_a_changed_one_asks_again(self):
        for s, j in ((self.a, "r1"), (self.b, "r2")):
            upnext.add(trio, s, j, {"r1": "aa", "r2": "bb"}[j])
        self.a.waiting = lambda: []
        self.assertEqual(upnext.places(trio, self.b, self.b.waiting()), {"r2": (1, 1)})
        self.b.waiting = lambda: [{"id": "r2", "commit": "other"}]
        self.assertEqual(upnext.places(trio, self.b, self.b.waiting()), {})

    def test_added_twice_counts_once_and_unknown_is_refused(self):
        for _ in range(2):
            upnext.add(trio, self.a, "r1", "aa")
        self.assertEqual(len(upnext.read(trio)), 1)
        with self.assertRaises(ValueError):
            upnext.add(trio, self.a, "r9", "aa")
        for other in ("ab", "", None):  # the request changed after the yes, or nobody says what they saw
            with self.assertRaises(ValueError):
                upnext.add(trio, self.a, "r1", other)
        upnext.drop(trio, self.a, "r1")
        self.assertEqual(upnext.places(trio, self.a, self.a.waiting()), {})

    def test_a_yes_is_only_for_the_request_that_was_shown(self):
        upnext.add(trio, self.a, "r1", "aa")
        self.a.approval = lambda j, request=None: seen("it may read more now", request)
        self.assertEqual(upnext.places(trio, self.a, self.a.waiting()), {})

        self.a.approval = lambda j, request=None: seen("aa", request)
        self.assertEqual(upnext.places(trio, self.a, [{"id": "r1", "request": "the page shows more"}]), {})
        self.assertEqual(upnext.places(trio, self.a, [{"id": "r1", "request": "aa"}]), {"r1": (1, 1)})
        self.assertEqual(upnext.places(trio, self.a, [{"id": "r1", "error": "it could not be read"}]), {})

        def unreadable(j, request=None):
            raise ValueError("its record is damaged")
        self.a.approval = unreadable
        self.assertEqual(upnext.places(trio, self.a, self.a.waiting()), {})
        with self.assertRaises(ValueError):
            upnext.add(trio, self.a, "r1", "aa")

    def test_one_line_for_each_test_even_if_the_file_has_two(self):
        upnext.add(trio, self.a, "r1", "aa")
        rows = trio.read_json(upnext.path(trio), [])
        trio.write_json(upnext.path(trio), rows * 2)
        self.assertEqual(upnext.places(trio, self.a, self.a.waiting()), {"r1": (1, 1)})

    def test_a_strange_step_is_not_shown(self):
        for bad in ({"after": 3, "text": "x" * 201}, {"after": 3, "text": 7}, {"after": 3, "text": "  "}, {"after": True, "text": "no"}, [3]):
            trio.write_json(self.a.meta / "step.json", bad)
            self.a.state["round"] = 1 if isinstance(bad, dict) and bad["after"] is True else 3
            self.assertEqual(upnext.step(trio, self.a), "")

    def test_a_lost_study_or_a_broken_file_hides_nobody(self):
        for s, j in ((self.a, "r1"), (self.b, "r2")):
            upnext.add(trio, s, j, {"r1": "aa", "r2": "bb"}[j])
        del self.studies[str(self.a.dir)]
        self.assertEqual(upnext.places(trio, self.b, self.b.waiting()), {"r2": (1, 1)})
        for bad in ("{", "7", '[1, {"study": 2}]'):
            upnext.path(trio).write_text(bad)
            self.assertEqual(upnext.places(trio, self.b, self.b.waiting()), {})

    def test_the_next_step_ends_with_the_next_round(self):
        upnext.step(trio, self.a, "  Gemini checks the plan\non Saturday. ")
        self.assertEqual(upnext.step(trio, self.a), "Gemini checks the plan on Saturday.")
        (self.a.meta / "open.json").touch()
        self.assertEqual(upnext.step(trio, self.a), "")
        (self.a.meta / "open.json").unlink()
        self.a.state["round"] = 4
        self.assertEqual(upnext.step(trio, self.a), "")
        self.a.state["round"] = 3
        upnext.step(trio, self.a, "")
        self.assertEqual(upnext.step(trio, self.a), "")
        with self.assertRaises(ValueError):
            upnext.step(trio, self.a, "x" * 201)

    def test_next_short_form_and_60_char_limit(self):
        upnext.step(trio, self.a, "First sentence about soil. Second sentence adds detail.", short="Check soil moisture")
        self.assertEqual(upnext.note(trio, self.a)["short"], "Check soil moisture")
        with self.assertRaisesRegex(ValueError, "60 characters"):
            upnext.step(trio, self.a, "Valid text.", short="a" * 61)
        # CLI also accepts --short and refuses > 60 chars with a clear message
        trio.write_json(self.a.meta / "step.json", {"after": 3, "text": "Ok.", "short": "x" * 61})
        self.assertNotIn("short", upnext.note(trio, self.a))


class Shown(unittest.TestCase):
    """The real page on a real study."""
    def setUp(self):
        self.root = Path(self.enterContext(temporary.directory(area="local", tests=True)))
        self.enterContext(mock.patch.dict(os.environ, TRIO_HOME=str(self.root / "home")))
        (self.root / "home").mkdir()
        self.dir = self.root / "Rain"
        self.trio("init", self.dir)
        s = trio.Study(self.dir)
        (s.dir / "BRIEF.md").write_text("# Brief\n\n## Question\nDoes it rain?\n")
        s.pause()
        self.page = trio.Page(self.dir)
        self.page.limits.refresh = lambda *a: None

    def trio(self, *args):
        return subprocess.run([sys.executable, "-B", str(ROOT / "trio.py"), *map(str, args)], check=True, capture_output=True, text=True, timeout=50)

    def card(self):
        return self.page.card({"id": "x", "name": "Rain", "path": str(self.dir), "color": 0})

    def test_the_planned_step_replaces_nothing_planned(self):
        self.assertEqual(self.card()["now"], "Nothing planned")
        note = "Gemini checks the counts."
        self.trio("next", self.dir, note, "--nothing-planned")
        self.assertTrue(upnext.note(trio, trio.Study(self.dir))["nothing_planned"])
        study = self.page.look(0)
        self.assertEqual(self.card()["now"], "Nothing planned")
        self.assertEqual(study["story"]["now"], "Nothing planned")
        self.assertEqual(study["research"]["known"]["nothing_planned"], note)
        self.assertFalse(study["research"]["known"]["missing"])
        self.trio("next", self.dir, "Gemini checks the plan on Saturday.")
        got = self.card()
        self.assertEqual(got["now"], "Paused, the next step is planned")
        self.assertEqual(got["missing_step"], "Missing: Gemini checks the plan on Saturday.")
        self.assertEqual(self.page.look(0)["story"]["now"], got["now"])
        s = trio.Study(self.dir)
        trio.write_json(s.meta / "asks.json", {"after": s.state["round"], "read": 0, "text": "Which city?"})
        self.assertEqual(s.next_step(), "")  # a new round asks for something, which is newer
        s.tell("Lima")
        self.assertEqual(s.next_step(), "")  # also when a message came since
        trio.write_json(s.meta / "asks.json", {"after": s.state["round"], "text": "Which city?"})
        self.assertEqual(s.stuck(), "")  # a damaged note breaks nothing
        for bad in ({"after": s.state["round"], "read": 1}, {"after": s.state["round"], "read": 1, "text": None}, [1],
                    {"after": s.state["round"], "text": "Which city?"}, {"after": s.state["round"], "read": 1, "text": "  "}):
            trio.write_json(s.meta / "asks.json", bad)
            self.assertEqual((s.stuck(), self.card()["now"], s.next_step()), ("", got["now"], "Gemini checks the plan on Saturday."))

    def test_a_question_is_shown_even_if_the_log_lost_it(self):
        s = trio.Study(self.dir)
        trio.write_json(s.meta / "asks.json", {"after": s.state["round"], "read": len(s.messages()), "text": "Which city?"})
        for got in (self.card(), self.page.look(0)):
            self.assertEqual([n["text"].split("\n")[0] for n in got["needs"]], ["Which city?"])
            self.assertEqual((got.get("story") or got)["now"], "Next step waits for you")
        job = {"id": "r1-rain", "script": "jobs/rain.sh", "commit": "aa", "status": "waiting"}
        with mock.patch.object(trio.Study, "waiting", lambda s: [job]), mock.patch.object(trio.Study, "request_for", lambda s, j: (None, {"asks": "Does it rain?"})), \
                mock.patch.object(trio.CardStudy, "roles", lambda s, *a, **k: {"r1-rain": {"name": "Does it rain?", "kind": "", "state": "waiting", "step": 0, "role": "main", "first": False, "small": False}}):
            self.assertEqual([n["go"] for n in self.card()["needs"]], ["Experiments", "say"])  # beside a test that asks for a yes
        s.tell("Another thought")
        question, = self.card()["needs"]
        s.tell("The second one", answer=question["question_id"])
        self.assertEqual(self.card()["needs"], [])

    def test_an_approved_test_asks_for_no_second_yes(self):
        job = {"id": "r1-rain", "script": "jobs/rain.sh", "commit": "aa", "status": "waiting"}
        with mock.patch.object(trio.Study, "waiting", lambda s: [job]), mock.patch.object(trio.Study, "request_for", lambda s, j: (None, {"asks": "Does it rain?"})), \
                mock.patch.object(trio.Study, "approval", lambda s, j, r=None: {"request": "seen", "record": {}, "asked": {}, "most": 5}), \
                mock.patch.object(trio.CardStudy, "roles", lambda s, *a, **k: {"r1-rain": {"name": "Does it rain?", "kind": "", "state": "waiting", "step": 0, "role": "main", "first": False, "small": False}}):
            before = self.card()
            self.assertEqual((before["now"], [n["go"] for n in before["needs"]]), ("Waits for you", ["Experiments"]))
            upnext.add(trio, trio.Study(self.dir), "r1-rain", "seen")
            after = self.card()
            with mock.patch.object(upnext, "places", side_effect=KeyError("odd")), mock.patch.object(self.page, "odd"):
                self.assertEqual(self.card()["now"], before["now"])  # in doubt it asks again, whatever it showed before
            s = trio.Study(self.dir)
            trio.write_json(s.meta / "asks.json", {"after": s.state["round"], "read": 0, "job": "r1-rain"})
            self.assertIn("is approved and needs a start", s.stuck())
            with self.assertRaisesRegex(ValueError, "approved test waits"):
                s.end("Enough")
            (s.meta / "asks.json").unlink()
            with mock.patch.object(upnext, "drop", side_effect=OSError), self.assertRaises(OSError):
                s.decline("r1-rain")
            self.assertIsNone(s.declined("r1-rain"))  # it broke off, so there is no no and the yes stands
            self.assertEqual(self.card()["now"], after["now"])
            s.decline("r1-rain")
            (s.meta / "declined-r1-rain").unlink()
            self.assertEqual(self.card()["now"], before["now"])
            upnext.add(trio, s, "r1-rain", "seen")
            real = Path.mkdir

            def broken(path, *a, **k):  # the start breaks off right after the approval
                if path.name == "jobs":
                    raise InterruptedError
                return real(path, *a, **k)
            with mock.patch.object(trio, "FEED"), mock.patch.object(Path, "mkdir", broken), self.assertRaises(InterruptedError):
                s.run_job(job)
            self.assertEqual(self.card()["now"], before["now"])  # the start used up the yes
        self.assertEqual((after["now"], after["needs"]), ("Approved for the graphics card. Start in Experiments", []))
        self.assertIn("Approved for the graphics card. Start in Experiments", after["tests"][0])

    def test_cli_next_short_and_refusal(self):
        self.trio("next", self.dir, "First sentence. Second sentence.", "--short", "Short next step")
        self.assertEqual(upnext.note(trio, trio.Study(self.dir))["short"], "Short next step")
        bad = subprocess.run([sys.executable, "-B", str(ROOT / "trio.py"), "next", str(self.dir), "First sentence.", "--short", "z" * 61],
                             capture_output=True, text=True, timeout=30)
        self.assertNotEqual(bad.returncode, 0)
        self.assertIn("60 characters", bad.stderr)


if __name__ == "__main__":
    unittest.main()
