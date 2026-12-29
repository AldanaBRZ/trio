"""Both variants of the Studio page, assembled offline."""
from html.parser import HTMLParser
import re
import unittest
from unittest.mock import patch

import test_loop
import studio


class Page(unittest.TestCase):
    def test_estimate_before_confirmation_and_draft_report(self):
        js = (test_loop.ROOT / "studio_loop.js").read_text()
        start = js.split("startButton.onclick", 1)[1].split('$("pausePlan").onclick', 1)[0]
        self.assertLess(start.index("info.estimate"), start.index("confirmAction"))
        self.assertIn('estimate+terms(limits,info.loop?.status==="limit")', start)
        self.assertLess(start.index("confirmAction"), start.index("included_only:true"))
        for word in ("Draft", "Time spent", "Before continuing", "What is missing or still open"):
            self.assertIn(word, js)

    def test_only_the_enabled_page_has_production(self):
        import workspaces
        old = workspaces.pages(test_loop.ROOT)["/studio"]
        with patch.object(studio, "LOOP", True):
            page = workspaces.pages(test_loop.ROOT)["/studio"]
        for label in ("What is new", "Where they disagree", "What it used", "It is done",
                      "loop-nudge", "loop-done", "loopTakes", "loopRoute", "loopCuts"):
            self.assertNotIn(label, old)
            self.assertIn(label, page)
        self.assertIn("request(f,{id:saved.id,name:f.name,loop:record.run,piece:k})", page)
        self.assertNotIn("data instanceof File", old)
        for variant in (page, old):
            self.assertNotRegex(variant, r"{{[#/]LOOP}}")
        self.assertIn("asset({id})", page)
        self.assertLess(page.index('id="loopPlayer"'), page.index('id="loopReport"'))
        self.assertLess(page.index('id="loopReport"'), page.index('id="loopTell"'))

    def test_controls_exist_once_and_share_studio_security(self):
        import workspaces
        class Elements(HTMLParser):
            def __init__(self):
                super().__init__()
                self.ids = []

            def handle_starttag(self, tag, attrs):
                if ident := dict(attrs).get("id"):
                    self.ids.append(ident)

        with patch.object(studio, "LOOP", True):
            page = workspaces.pages(test_loop.ROOT)["/studio"]
        html = Elements()
        html.feed(page)
        js = (test_loop.ROOT / "studio_loop.js").read_text()
        for ident in set(re.findall(r'\$\("([A-Za-z]+)"\)', js)):
            self.assertEqual(html.ids.count(ident), 1, ident)
        self.assertIn('text:words.value', js)
        self.assertNotIn('text:words.value.trim()', js)
        self.assertNotRegex(js, r'\.innerHTML|\.outerHTML|document.write|\beval\(|\bfetch\(')
        self.assertIn('x.textContent = value', page)
        upload = page.split("async function request", 1)[1].split("const fail", 1)[0]
        self.assertIn('"/api/studio/file?"', upload)
        self.assertIn('"X-Trio-Key": KEY', upload)
        self.assertIn('body:data instanceof File ? data', upload)


if __name__ == "__main__":
    unittest.main()
