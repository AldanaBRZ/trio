"""Appearance must be shared, local, and faithful to the reported progress."""
import re, sys, unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import app
import front
import workspaces


class Appearance(unittest.TestCase):
    def test_who_works_can_be_read(self):
        """The names on the coloured labels: at least 4.5 to 1 in both looks."""
        css = (ROOT / "themes.css").read_text(encoding="utf-8")
        self.assertIn('[data-theme="day"] .nowai span{color:#fff;background:color-mix(in srgb,var(--me) 90%,#000)}', css)
        def light(rgb):
            r, g, b = (x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in rgb)
            return 0.2126 * r + 0.7152 * g + 0.0722 * b
        looks = re.findall(r"--claude:#(\w{6});--gpt:#(\w{6});--gemini:#(\w{6})", css)
        self.assertEqual(len(looks), 2)
        for tones, text, part in ((looks[0], "ffffff", 0.9), (looks[1], "0d0e16", 1)):
            for tone in tones:
                a, b = (light([int(c[i:i + 2], 16) / 255 * p for i in (0, 2, 4)]) for c, p in ((tone, part), (text, 1)))
                self.assertGreaterEqual((max(a, b) + 0.05) / (min(a, b) + 0.05), 4.5, tone)

    def test_assets_and_headers(self):
        for name in app.LANDSCAPES:
            self.assertIn(name, workspaces.FILES)
            data, kind = app.public("/" + name, {})
            self.assertEqual((kind, data[8:12]), ("image/webp", b"WEBP"))
        self.assertIsNone(app.public("/icons/other.webp", {}))
        self.assertIsNone(app.public("/icons/../icons/journal.webp", {}))

        class Nonces(HTMLParser):
            def handle_starttag(parser, tag, attrs):
                if tag in ("script", "style"):  # Ignore the offline result template inside the script.
                    self.assertEqual([v for k, v in attrs if k == "nonce"], ["{{NONCE}}"], parser.get_starttag_text())

        for page in workspaces.pages(ROOT).values():
            self.assertEqual(page.count('id="appearance"'), 1)
            self.assertIn("root.dataset.theme", page.split("</head>")[0])
            self.assertNotIn("{{THEMES}}", page)
            self.assertNotIn("{{MODE}}", page)
            for name in app.LANDSCAPES:
                self.assertIn("/" + name, page)
            Nonces().feed(page)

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


if __name__ == "__main__":
    unittest.main()
