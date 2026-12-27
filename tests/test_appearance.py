"""Appearance must be shared, local, and faithful to the reported progress."""
import unittest
from pathlib import Path

import app
import front
import workspaces


class Appearance(unittest.TestCase):
    def test_assets_and_headers(self):
        for name in app.LANDSCAPES:
            self.assertIn(name, workspaces.FILES)
            data, kind = app.public("/" + name, {})
            self.assertEqual((kind, data[8:12]), ("image/webp", b"WEBP"))
        self.assertIsNone(app.public("/icons/other.webp", {}))
        self.assertIsNone(app.public("/icons/../icons/journal.webp", {}))
        for page in workspaces.pages(Path(__file__).resolve().parents[1]).values():
            self.assertEqual(page.count('id="appearance"'), 1)
            self.assertIn("root.dataset.theme", page.split("</head>")[0])
            self.assertNotIn("{{THEMES}}", page)
            self.assertNotIn("{{MODE}}", page)
            for name in app.LANDSCAPES:
                self.assertIn("/" + name, page)
            for tag in ("script", "style"):
                self.assertEqual(page.count("<" + tag), page.count("<" + tag + ' nonce="{{NONCE}}"'))

    def test_experiment_count(self):
        for n in (0, 8, 24):
            self.assertEqual(front.signal(None, {"done": n, "total": 24}), {"done": n, "total": 24})
        for done, total in ((9, 0), (None, 21), (3, None), (43, 42), (-1, 23)):
            self.assertIsNone(front.signal(None, {"done": done, "total": total}))

    def test_round_progress(self):
        def row(story, live=()):
            study = dict(id="a", name="One", color=0, working=True, turn=True, story=story,
                         live=live, needs=[], events=[])
            return front.research({"work": {"how": "turns"}, "studies": [study]}, {})["rows"][0]

        marks = ["done", "skipped", "now", "todo"]
        steps = [dict(mark=m, label="Work") for m in marks]
        story = dict(steps=steps, plain=True, part="Round 1", phase="work", ends=None, lead="claude")
        self.assertEqual(row(story)["signal"], {"marks": marks, "step": 3})
        self.assertTrue(row(story)["active"])
        self.assertTrue(row(dict(story, who="Claude"))["active"])
        hold = row(dict(steps=[], limit="Waits for GPT"))
        self.assertFalse(hold["active"])
        self.assertIsNone(hold["signal"])
        self.assertEqual(hold["now"], "Waits for GPT")
        self.assertIsNone(row({}, [dict(state="stuck", done=7, total=9)])["signal"])
        self.assertEqual(row({}, [dict(state="running", done=7, total=9)])["signal"], dict(done=7, total=9))
