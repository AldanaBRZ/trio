"""Small invented films. Exercise the actual request handler without opening a port."""
import concurrent.futures
import http.client
import io
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import threading
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from test_studio import film, ROOT
from video_cases import ENTRIES, FILES, PAIRS
import hand
import studio
import studio_video as video
import temporary
import trio


def mp4(seconds=8):
    return b"\0\0\0\x18ftypisom" + bytes(12) + b"mvhd" + bytes(12) + struct.pack(">II", 1000, seconds * 1000) + bytes(90)


class SearchMatches(unittest.TestCase):
    def picks(self, films, files, previous="", auto=False):
        # Newest first, as in Search.find. Use the paths as ids to check the UI's first choice.
        videos = [dict(id=name, file=name, seconds=10, ns=len(files) - i) for i, name in enumerate(files)]
        saved = {f["id"]: [dict(id=previous, file=previous, ns=0)] if previous else [] for f in films}
        return video.suggestions(films, videos, saved, auto, lambda: None)

    def test_paths_stay_visible_for_both_searches(self):
        for title, language, paths in (
                ("04 Lantern", "English", ["es-AR/04_Lantern.mp4", "en-US/04_Lantern.mp4"]),
                ("04 DE NOCHE (cut)", "", ["DE/04_DE_NOCHE_cut.mp4", "ES/v2/04_DE_NOCHE_cut.mp4"]),
                ("04 IT", "", ["EN/It_final.mp4"]),
                ("01 En el Mar de Papel", "Spanish", ["ES/01_En_el_Mar_final.mp4", "ES/01_En_el_Mar_1080p.mp4"]),
                ("04 French Press Guide", "English", ["EN/04_French_Press_final.mp4"])):
            f = film(title) | dict(id="film", languages=language)
            for auto in (False, True):
                with self.subTest(title=title, auto=auto):
                    pick, = self.picks([f], paths, "old.mp4", auto)
                    self.assertFalse(pick["clear"])
                    self.assertCountEqual([pick["media"], *pick["older"]], paths)

    def test_capitalized_title_words_do_not_choose_between_folders(self):
        for title, own, other in (("01 DE NOCHE", "ES", "DE"), ("04b IT MOVES", "EN", "IT"),
                                  ("WATCH IT", "EN", "IT"), ("01 EN EL MAR", "ES", "EN")):
            f = film(title) | dict(id="film", languages="")
            name = title.replace(" ", "_") + ".mp4"
            old, new = f"{own}/{name}", f"{own}/v2/{name}"
            with self.subTest(title=title, search="manual"):
                pick, = self.picks([f], [f"{other}/{name}", old])
                self.assertFalse(pick["clear"])
            with self.subTest(title=title, search="automatic"):
                offers = self.picks([f], [new, old], old, auto=True)
                self.assertEqual([(p["media"], p["clear"]) for p in offers], [(new, False)])

    def test_shortened_titles_still_match_saved_names(self):
        for title, lang, old in (("01 En el Mar de Papel", "Spanish", "ES/En_el_Mar_final.mp4"),
                                 ("04 French Press Guide", "English", "EN/French_Press_cut.mp4")):
            new = old.replace("/", "/v2/")
            f = film(title) | dict(id="film", languages=lang)
            offer, = self.picks([f], [new, old], old, auto=True)
            self.assertEqual((offer["media"], offer["older"]), (new, []))

    def test_new_exports_keep_language_words_in_the_title(self):
        for title, language, name in (
                ("01 En el Mar de Papel", "Spanish", "ES/new/En_el_Mar_de_Papel_v1.mp4"),
                ("01 En el Mar de Papel", "Spanish", "ES/01_En_el_Mar_v2.mp4"),
                ("01 En el Mar de Papel", "Spanish", "ES/01_En_el_Mar_v2_final.mp4"),
                ("01 En el Mar de Papel", "Spanish", "ES/01_En_el_Mar_2026-12-31.mp4"),
                ("01 De Noche (Part 1)", "Spanish", "ES/01_De_Noche_final.mp4"),
                ("02 English It Floats", "English", "EN/02_It_Floats_final.mp4"),
                ("01 De Noche", "Spanish", "ES/new/De_Noche_v1.mp4"),
                ("01 De Noche", "Spanish", "new/De_Noche_v1.mp4"),
                ("01 It Moves", "English", "EN/new/It_Moves_v1.mp4"),
                ("01 It Moves", "English", "new/It_Moves_v1.mp4"),
                ("04 French Press", "English", "EN/new/French_Press_v1.mp4"),
                ("02 EN It Floats", "English", "EN/02_It_Floats_v2.mp4"),
                ("02 ES En el Mar de Papel", "Spanish", "ES/02_En_el_Mar_de_Papel_v2.mp4")):
            with self.subTest(title=title, file=name):
                f = film(title) | dict(id="film", languages=language)
                offers = self.picks([f], [name], "old.mp4", auto=True)
                self.assertEqual([(p["media"], p["clear"]) for p in offers], [(name, False)])

    def test_bilingual_folder_does_not_choose_a_language(self):
        films = [film("04 Lantern") | dict(id=lang, languages=lang) for lang in ("English", "Spanish")]
        for folder in ("EN-ES", "ES-EN", "EN_ES"):
            with self.subTest(folder=folder, title="shared"):
                picks = self.picks(films, [f"{folder}/04_Lantern.mp4"])
                self.assertEqual({p["film"]: p["clear"] for p in picks}, {"English": False, "Spanish": False})
            tagged = [f | dict(title=f"04 {code} Lantern") for f, code in zip(films, ("EN", "ES"))]
            files = [f"{folder}/04_{code}_Lantern.mp4" for code in ("EN", "ES")]
            with self.subTest(folder=folder, title="tagged"):
                picks = self.picks(tagged, files)
                self.assertEqual([(p["media"], p["clear"]) for p in picks], [(name, False) for name in files])
            with self.subTest(folder=folder, search="automatic"):
                new = f"{folder}/v2/04_ES_Lantern.mp4"
                offers = self.picks(tagged[1:], [new], files[1], auto=True)
                self.assertEqual([(p["media"], p["clear"]) for p in offers], [(new, False)])

    def test_named_and_linked_cuts_outrank_a_number_match(self):
        old, new, other = "EN/cut.mp4", "EN/v2/cut.mp4", "EN/04_Other.mp4"
        for notes, previous in (("Use cut.mp4", old), ("", old), ("Use cut.mp4", "EN/old.mp4")):
            f = film("04 Lantern") | dict(id="film", languages="", notes=notes)
            with self.subTest(notes=notes, previous=previous, search="manual"):
                for files, first in (([other, old], old), ([other, new, old], new)):
                    pick, = self.picks([f], files, previous)
                    self.assertEqual((pick["media"], pick["clear"]), (first, False))
            with self.subTest(notes=notes, previous=previous, search="automatic"):
                offer, = self.picks([f], [other, new, old], previous, auto=True)
                self.assertEqual((offer["media"], offer["clear"]), (new, False))


class Offline:
    server_port = 8746

    def __init__(self, address, handler):
        self.handler = handler

    def request(self, path, headers, body=b"", send=None):
        out = io.BytesIO()

        class Wire:
            def makefile(self, mode, *args):
                return io.BytesIO(raw)

            def sendall(self, data):
                (send or out.write)(bytes(data))

        method = "POST" if body else "GET"
        head = {"Host": f"{trio.HOST}:{self.server_port}", "Content-Length": str(len(body))} | headers
        raw = (f"{method} {path} HTTP/1.0\r\n" + "".join(f"{k}: {v}\r\n" for k, v in head.items()) + "\r\n").encode() + body
        self.handler(Wire(), ("127.0.0.1", 1), self)
        if send:
            return
        meta, payload = out.getvalue().split(b"\r\n\r\n", 1)
        status, fields = meta.split(b"\r\n", 1)
        return int(status.split()[1]), http.client.parse_headers(io.BytesIO(fields)), payload


def offline():
    with patch.object(trio, "Server", Offline), patch.object(trio.credit_link, "Page"), patch.object(trio, "studio_goes_first", return_value=True):
        server, link, _ = trio.make_server(None)
    url = urlsplit(link())
    ticket = server.request(url.path + "?" + url.query, {})[1]["Set-Cookie"].split(";")[0]
    _, headers, page = server.request("/studio", {"Cookie": ticket})
    cookie = ticket + "; " + headers["Set-Cookie"].split(";")[0]
    key = page.split(b'KEY = "')[1].split(b'"')[0].decode()
    return server, cookie, {"X-Trio-Key": key}


class Videos(unittest.TestCase):
    def setUp(self):
        self.home = self.enterContext(temporary.directory(tests=True))
        self.enterContext(patch.dict(os.environ, TRIO_HOME=str(self.home)))
        self.server, self.cookie, self.auth = offline()
        self.s = self.server.apps["/api/studio"]
        self.addCleanup(self.s.close)
        self.pid = self.s.do(dict(do="project-new", name="Paper Skies"))["id"]
        self.f = self.add("04 EN Lantern", "Use ‘Sunset.mp4’")
        self.base = self.home / "releases"
        self.base.mkdir()
        self.file = self.base / "Sunset.mp4"
        self.file.write_bytes(mp4())

    def add(self, title, notes="", languages=""):
        return self.s.do(dict(do="create", film=film(title) | dict(seconds=8, languages=languages, notes=notes), project=self.pid))["film"]["id"]

    def find(self, auto=False):
        self.job = self.s.do(dict(do="video-find", id=self.pid, folder=None if auto else str(self.base)))
        self.s.search.thread.join(3)
        reply = self.s.get(self.job)
        self.assertIn("pairs", reply)
        return reply

    def confirm(self, pairs=None):
        if pairs is None:
            pairs = self.find()["pairs"]
        self.s.do(dict(do="video-confirm", pairs=pairs, **self.job))

    def assert_first_choices(self, expected):
        result = self.find()
        names = {v["media"]: v["name"] for v in result["files"]}
        self.assertFalse(any(p["clear"] for p in result["pairs"]))
        self.assertEqual({p["film"]: names[p["media"]] for p in result["pairs"]}, expected)
        return result["pairs"]

    def top(self):
        return self.s.get({"id": self.f})["video"]

    def url(self, ident):
        return f"/api/studio/video?id={self.f}&media={ident}"

    def test_matching_order_language_numbers_length_and_work(self):
        es = self.add("04 ES Lantern")
        self.add("05 EN Lantern")
        for file in ("04 EN Lantern.mp4", "04_ES_Lantern.MP4", "scene04.mp4", "shot-2.mp4", "preview.mp4", "work/temp.mp4", "cache/file.mp4"):
            path = self.base / file
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(mp4())
            os.utime(path, (100, 100))
        (self.base / "05 EN Lantern.mp4").write_bytes(mp4(30))
        d = self.find()
        self.assertEqual(len(d["files"]), 4)
        names = {x["media"]: x["name"] for x in d["files"]}
        pairs = {x["film"]: (names[x["media"]], x["clear"]) for x in d["pairs"]}
        self.assertEqual(pairs[self.f], ("Sunset.mp4", False))
        self.assertEqual(pairs[es], ("04_ES_Lantern.MP4", False))
        self.assertIn(("05 EN Lantern.mp4", False), pairs.values())
        self.assertEqual(hand.local_path(r'C:\Films\Out'), Path("/mnt/c/Films/Out"))
        self.assertEqual(hand.local_path("/mnt/c/Films/Out"), Path("/mnt/c/Films/Out"))

    def test_name_ranking(self):
        for title, field, files in FILES:
            f = film(title) | dict(languages=field)
            for stem, expected in files.items():
                with self.subTest(title=title[:40], field=field, file=stem):
                    v = dict(file=stem + ".mp4", seconds=10)
                    self.assertEqual(video.score(f, v, [])[0], expected)
                    self.assertEqual(video.score(f | dict(notes=f"Use ‘{v['file']}’"), v, [])[0], 4)
                    self.assertEqual(video.score(f, v, [dict(file="Other.mp4"), v])[0], 3)

    def test_number_and_language_of_an_entry(self):
        for title, field, number, language in ENTRIES:
            with self.subTest(title=title, field=field):
                self.assertEqual(video.identity(film(title) | dict(languages=field)), (number, language))

    def test_competing_names_are_all_available(self):
        self.file.unlink()
        ident = self.add("04 EN Lantern", languages="English")
        stems = ["04_Lantern_EN_final", "04_Lantern_EN_v2", "04_Lantern_ES_final"]
        for i, stem in enumerate(stems):
            (self.base / (stem + ".mp4")).write_bytes(mp4())
            os.utime(self.base / (stem + ".mp4"), (100 + i,) * 2)
        result = self.find()
        pick = next(p for p in result["pairs"] if p["film"] == ident)
        names = {v["media"]: v["name"][:-4] for v in result["files"]}
        self.assertFalse(pick["clear"])
        self.assertEqual([names[i] for i in [pick["media"], *pick["older"]]], [stems[1], stems[0], stems[2]])

    def test_exact_names_in_notes_and_refresh(self):
        self.s.do(dict(do="delete", id=self.f, version=1))
        self.file.unlink()
        (self.base / "new").mkdir()
        for stem in ("Sunset_v2", "Sunset_1080p", "2026-12-31_Lantern_EN", "04_ES_Lantern"):
            with self.subTest(file=stem):
                path = self.base / (stem + ".mp4")
                path.write_bytes(mp4())
                self.f = self.add("04 EN Lantern", "Use " + path.name, "English")
                pick, = self.find()["pairs"]
                self.assertFalse(pick["clear"])
                self.confirm([pick])
                # The next export must match on the saved name alone.
                current = self.s.get(dict(id=self.f))["film"]
                self.s.do(dict(do="save", film=current | {"notes": ""}, version=1, id=self.f))
                newer = self.base / "new" / path.name
                newer.write_bytes(mp4(11))
                os.utime(newer, (self.top()["time"] + 5,) * 2)
                offer, = self.find(True)["pairs"]
                self.assertEqual(self.top()["seconds"], 8)  # Nothing is replaced without a yes.
                self.confirm([offer])
                self.assertEqual(self.top()["seconds"], 11)
                self.s.do(dict(do="delete", id=self.f, version=2))
                newer.unlink()
                path.unlink()

    def test_manual_keeps_all_matches_and_auto_only_newer_ones(self):
        self.s.do(dict(do="delete", id=self.f, version=1))
        self.file.unlink()
        self.f = self.add("04 Lantern", languages="English")
        es = self.add("04 Farol", languages="Spanish")
        self.assertEqual({f["id"]: f["languages"] for f in self.s.get({})["films"]},
                         {self.f: "English", es: "Spanish"})
        for name, at in (("en-US/04_Lantern.mp4", 100), ("es-AR/04_Lantern.mp4", 200),
                         ("04_ES_Lantern.mp4", 100), ("04_Lantern.mp4", 50)):
            path = self.base / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(mp4())
            os.utime(path, (at, at))
        result = self.find()
        ids = {v["name"]: v["media"] for v in result["files"]}
        self.assertEqual({p["film"] for p in result["pairs"]}, {self.f, es})
        for p in result["pairs"]:
            self.assertFalse(p["clear"])
            self.assertCountEqual([p["media"], *p["older"]], ids.values())
        self.confirm([dict(film=self.f, media=ids["en-US/04_Lantern.mp4"])])
        result = self.find(True)
        names = {v["media"]: v["name"] for v in result["files"]}
        offer, = (p for p in result["pairs"] if p["film"] == self.f)
        self.assertEqual((names[offer["media"]], offer["older"]), ("es-AR/04_Lantern.mp4", []))
        self.assertEqual(self.top()["media"], ids["en-US/04_Lantern.mp4"])

    def test_folder_does_not_change_film_grouping(self):
        self.s.do(dict(do="delete", id=self.f, version=1))
        expected = {}
        for folder, title in (("EN", "04 EN AI Basics"), ("JA", "04 JA 桜"), ("EN", "SUNSET EN"), ("EN", "04 EN 2.05")):
            path = self.base / folder / (title + ".mp4")
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(mp4())
            expected[self.add(title)] = f"{folder}/{path.name}"
            self.assertEqual(video.identity(dict(title=title, languages=""))[1], "")
        self.assert_first_choices(expected)

    def test_searched_folder_name_does_not_hide_a_new_cut(self):
        self.base /= "English"
        self.base.mkdir()
        self.f = self.add("01 DE NOCHE", "Use cut.mp4", "English, Spanish")
        for name, at in (("cut.mp4", 100), ("v2/cut.mp4", 200), ("01_Other.mp4", 250)):
            path = self.base / name
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(mp4())
            os.utime(path, (at, at))
            if at == 100:
                self.confirm()
        for auto in (False, True):
            result = self.find(auto)
            pick, = result["pairs"]
            v = next(v for v in result["files"] if v["media"] == pick["media"])
            self.assertEqual((v["folder"], v["name"]), ("English" if auto else "", "v2/cut.mp4"))
            self.assertFalse(pick["clear"])

    def test_folder_does_not_change_name_rank(self):
        f = film("06 Bridge") | dict(languages="English")
        for folder in ("es-AR", "es_AR", "es-ES", "es-MX", "pt-BR", "Francais", "Portugues", "EN/ES"):
            with self.subTest(folder=folder):
                v = dict(file=f"{folder}/06_Bridge.mp4", seconds=10)
                self.assertEqual(video.score(f, v, [])[0], 2)
        other = dict(file="ES/Intro.mp4", seconds=10)
        self.assertEqual(video.score(f, other, [dict(file="EN/Intro.mp4")])[0], 3)
        self.assertEqual(video.score(f | dict(notes="Intro.mp4"), other, [])[0], 4)

    def test_number_suffix_and_language_used_for_suggestions_and_both_lists(self):
        self.s.do(dict(do="delete", id=self.f, version=1))
        for f in self.s.get({})["films"]:
            self.s.do(dict(do="delete", id=f["id"], version=1))
        self.file.unlink()
        expected = {}
        for title, field in PAIRS:
            number, language = video.identity(dict(title=title, languages=field))
            self.assertTrue(number and language)
            ident = self.add(title, languages=field)
            (self.base / (title.replace(" ", "_") + ".mp4")).write_bytes(mp4())
            expected[ident] = (title.replace(" ", "_") + ".mp4", number, language)
        self.confirm(self.assert_first_choices({i: name for i, (name, _, _) in expected.items()}))
        for rows in (self.s.get({})["films"], self.s.get(dict(project=self.pid))["ready"]):
            seen = {row["id"]: (row.get("video", row)["number"], row.get("video", row)["language"]) for row in rows}
            self.assertEqual(seen, {i: (n, lang) for i, (_, n, lang) in expected.items()})

    def test_ambiguity_and_changed_selection(self):
        self.add("Blue", "Sunset.mp4")
        (self.base / "Solo.mp4").write_bytes(mp4())
        d = self.find()
        self.assertFalse(any(x["clear"] for x in d["pairs"]))
        other = next(x["media"] for x in d["files"] if x["name"] == "Solo.mp4")
        path = self.url(other)
        self.assertEqual(self.server.request(path, self.auth)[0], 404)
        self.confirm([dict(film=self.f, media=other)])
        self.assertEqual(self.server.request(path, self.auth)[0], 200)
        self.assertNotIn("video", next(x for x in self.s.get({})["films"] if x["id"] != self.f))

    def test_same_name_newest_and_missing_never_falls_back(self):
        other = self.base / "old" / self.file.name
        other.parent.mkdir()
        other.write_bytes(mp4(7))
        os.utime(other, (100, 100))
        p, = self.find()["pairs"]
        self.assertFalse(p["clear"])
        self.assertEqual(len(p["older"]), 1)
        self.confirm([p, dict(film=self.f, media=p["older"][0])])
        self.assertEqual(self.top()["seconds"], 8)
        self.file.unlink()
        self.assertIn("missing", self.top()["problem"])
        self.assertFalse(self.s.get(dict(project=self.pid))["ready"])
        self.assertEqual(self.server.request(self.url(p["media"]), self.auth)[0], 404)
        self.assertFalse(self.s.get({})["films"][0].get("written"))

    def test_auto_refresh_and_replaced_file(self):
        self.confirm()
        old = self.top()
        newer = self.base / "new" / self.file.name
        newer.parent.mkdir()
        newer.write_bytes(mp4(10))
        os.utime(newer, (old["time"]+5, old["time"]+5))
        offer, = self.find(True)["pairs"]
        self.assertEqual(self.top()["media"], old["media"])
        self.confirm([offer])
        self.assertEqual(self.top()["older"][0]["media"], old["media"])
        self.assertEqual(self.top()["seconds"], 10)
        newer.write_bytes(mp4(11))
        os.utime(newer, (old["time"]+10, old["time"]+10))
        self.find(True)
        self.assertIn("changed", self.top()["problem"])
        self.assertEqual(self.server.request(self.url(self.top()["media"]), self.auth)[0], 404)

    def test_edit_before_a_yes_expires_search(self):
        self.confirm()
        old = self.top()
        copy = self.base / "new" / self.file.name
        copy.parent.mkdir()
        copy.write_bytes(mp4(9))
        os.utime(copy, (old["time"] + 5,) * 2)
        offer, = self.find(True)["pairs"]
        current = self.s.get(dict(id=self.f))["film"]
        self.s.do(dict(do="save", film=current | {"notes": "Changed"}, version=1, id=self.f))
        with self.assertRaises(ValueError):
            self.confirm([offer])
        self.assertEqual(self.top()["media"], old["media"])

    def test_auto_unknown_name_needs_yes_and_exact_note_takes_priority(self):
        self.confirm()
        old = self.top()
        new = self.base / "04 EN Lantern.mp4"
        new.write_bytes(mp4())
        os.utime(new, (old["time"]+5,)*2)
        p, = self.find(True)["pairs"]
        self.assertFalse(p["clear"])
        self.assertEqual(self.server.request(self.url(p["media"]), self.auth)[0], 404)
        self.assertEqual(self.top(), old)
        self.confirm([p])
        self.assertEqual(self.top()["media"], p["media"])
        named = self.base / "new" / self.file.name
        named.parent.mkdir()
        named.write_bytes(mp4(14))
        os.utime(named, (old["time"]+10,)*2)
        p, = self.find(True)["pairs"]
        self.confirm([p])
        self.assertEqual(self.top()["seconds"], 14)

    def test_changed_plan_or_film_in_another_project_needs_new_search(self):
        pair, = self.find()["pairs"]
        current = self.s.get(dict(id=self.f))["film"]
        self.s.do(dict(do="save", film=current | {"notes": ""}, version=1, id=self.f))
        with self.assertRaises(ValueError):
            self.confirm([pair])
        pair = dict(film=self.f, media=self.find()["files"][0]["media"])
        self.s.do(dict(do="film-move", id=self.f, project=""))
        with self.assertRaises(ValueError):
            self.confirm([pair])

    def test_index_after_video_and_finite_webm(self):
        large = 200000
        head = mp4()[:24] + struct.pack(">I", large) + b"mdat"
        self.file.write_bytes(head+bytes(large-8)+b"\0\0\0\x80moov"+mp4()[24:])
        self.assertEqual(video.inspect(str(self.base), self.file.name)["seconds"], 8)
        web = self.base / "04 EN Lantern.webm"
        web.write_bytes(b"\x1aE\xdf\xa3webm\x15\x49\xa9\x66\x44\x89\x88"+struct.pack(">d", 8000))
        self.assertEqual(video.inspect(str(self.base), web.name)["seconds"], 8)

    def test_home_and_lists_use_release_order_after_a_batch_import(self):
        later = self.add("05 EN Cloud", "Cloud.mp4")
        other = self.base / "Cloud.mp4"
        other.write_bytes(mp4())
        os.utime(other, (100, 100))
        self.confirm()
        self.assertEqual(self.s.front_light()["film"]["at"], self.f)
        self.assertEqual(self.s.get({})["order"], [self.f, later])
        self.assertEqual([x["id"] for x in self.s.get(dict(project=self.pid))["ready"]], [self.f, later])

    def test_pages_team_no_paths_and_unlink(self):
        before = self.s.get(dict(id=self.f))["film"]
        self.confirm()
        listing = self.s.get({})
        self.assertEqual(listing["projects"][0]["made"], 1)
        self.assertEqual(listing["films"][0]["state"], video.MADE)
        self.assertNotIn("written", listing["films"][0])
        self.assertEqual(self.s.front_light()["film"]["note"], video.MADE)
        ready, = self.s.get(dict(project=self.pid))["ready"]
        self.assertEqual(ready["media"], self.top()["media"])
        self.assertEqual(self.s.get(dict(id=self.f))["film"], before)
        snapshot = self.s.desk.snapshot(self.pid, *self.s.desk.project(self.pid), [], None)
        self.assertIn("made by the person", snapshot["films"][0]["available"])
        self.assertEqual(snapshot["ready"], [dict(self.s.same(self.f), title=before["title"])])
        for data in (self.s.same(self.f), snapshot["films"][0]):
            self.assertEqual(data["finished film"]["seconds"], 8)
            self.assertIn("older plan", data["finished film"])
        for obj in (listing, snapshot, ready, self.s.same(self.f), self.s.front_light()):
            self.assertNotIn(str(self.base), json.dumps(obj))
            self.assertNotIn(self.file.name, json.dumps(obj))
        self.s.do(dict(do="video-unlink", id=self.f, media=ready["media"]))
        self.assertEqual(self.server.request(self.url(ready["media"]), self.auth)[0], 404)
        self.assertTrue(self.s.get({})["films"][0]["written"])
        self.assertEqual(self.file.read_bytes(), mp4())

    def test_unplayable_links_are_not_counted_or_offered_to_team(self):
        self.confirm()
        self.file.write_bytes(mp4() + b"x")
        for problem in (video.CHANGED, video.MISSING):
            with self.subTest(problem=problem):
                listing = self.s.get({})
                self.assertEqual(listing["films"][0]["video"]["problem"], problem)
                self.assertEqual(listing["projects"][0]["made"], 0)
                snapshot = self.s.desk.snapshot(self.pid, *self.s.desk.project(self.pid), [], None)
                self.assertEqual(snapshot["ready"], [])
                self.assertIn(problem, snapshot["films"][0]["available"])
                self.assertIn(problem, self.s.same(self.f).values())
                self.assertNotIn(str(self.base), json.dumps(snapshot))
            self.file.unlink(missing_ok=True)

    def test_read_only_file_and_folder_links_and_stale_confirm(self):
        outside = self.home / "elsewhere"
        outside.mkdir()
        (outside / self.file.name).write_bytes(mp4())
        (self.base / "skip.mp4").symlink_to(self.file)
        (self.base / "escape").symlink_to(outside)
        os.mkfifo(self.base / "pipe.mp4")
        (self.base / "bad.mp4").write_bytes(b"not a movie")
        d = self.find()
        self.assertEqual(len(d["files"]), 1)
        self.file.write_bytes(mp4()+b"x")
        with self.assertRaises(ValueError):
            self.confirm(d["pairs"])
        self.confirm()
        top = self.top()
        self.base.rename(self.home / "old")
        self.base.symlink_to(outside)
        self.assertIn("problem", self.top())
        self.assertEqual(self.server.request(self.url(top["media"]), self.auth)[0], 404)
        self.assertNotIn(str(self.base), json.dumps(self.top()))

    def test_install_list_and_refuse_escape(self):
        path = self.s.root / "link-videos.json"
        def install(file):
            studio.write(path, [dict(film=self.f, folder=str(self.base), file=file)])
            return subprocess.run([sys.executable, ROOT / "trio.py", "link-videos"], capture_output=True, timeout=10)
        self.assertEqual(install(self.file.name).returncode, 0)
        self.assertEqual(self.top()["seconds"], 8)
        outside = self.home / "secret.mp4"
        outside.write_bytes(mp4())
        (self.base / "link.mp4").symlink_to(outside)
        for file in ("../secret.mp4", str(outside), "link.mp4"):
            p = install(file)
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn(b"secret", p.stderr+p.stdout)
            self.assertNotIn(str(self.home).encode(), p.stderr+p.stdout)

    def test_stop_and_limit(self):
        with patch.object(video, "MAX_ENTRIES", 0):
            self.assertTrue(self.find()["warning"])
        with patch.object(video, "MAX_SECONDS", 0):
            self.assertTrue(self.find()["warning"])
        started, go = threading.Event(), threading.Event()
        def wait(*args):
            started.set()
            go.wait(2)
            return []
        with patch.object(video.Search, "walk", wait):
            job = self.s.do(dict(do="video-find", id=self.pid, folder=str(self.base)))
            search = self.s.search
            self.assertTrue(started.wait(1))
            self.s.do(dict(do="video-stop", **job))
            go.set()
            search.thread.join(2)
            self.assertTrue(search.stop.is_set())
            with self.assertRaises(ValueError):
                self.s.get(job)

    def test_failed_subfolder_does_not_skip_later_siblings(self):
        for name in ("Amber", "Beryl", "Copper"):
            path = self.base / name
            path.mkdir()
            (path / "Light.mp4").write_bytes(mp4())
        directory = video.directory
        for error in (PermissionError, FileNotFoundError):
            with self.subTest(error=error):
                # Fail on the first child regardless of filesystem enumeration order.
                failed = []
                def open_folder(path):
                    if path.parent == self.base and not failed:
                        failed.append(path.name)
                        raise error
                    return directory(path)
                with patch.object(video, "directory", open_folder):
                    d = self.find()
                self.assertIn("could not be read", d["warning"])
                self.assertEqual({x["name"] for x in d["files"] if "/" in x["name"]},
                                 {f"{name}/Light.mp4" for name in ("Amber", "Beryl", "Copper") if name not in failed})

    def test_key_host_range_and_no_path(self):
        self.confirm()
        url = self.url(self.top()["media"])
        for hdr in ({}, {"Cookie": self.cookie, "X-Trio-Key": "wrong"}, self.auth | {"Host": "invalid"}):
            self.assertEqual(self.server.request(url, hdr)[0], 403)
        self.assertEqual(self.server.request(url+"&path=other", self.auth)[0], 404)
        data = self.file.read_bytes()
        for value, expected in (("4-7", b"ftyp"), ("10-", data[10:]), ("-3", data[-3:]), ("2-9999", data[2:])):
            status, h, body = self.server.request(url, {"Cookie": self.cookie, "Range": "bytes="+value})
            self.assertEqual((status, body), (206, expected))
            self.assertEqual(h["Accept-Ranges"], "bytes")
            self.assertEqual(int(h["Content-Length"]), len(expected))
        for value in ("-0", "9999-", "6-4", "1-2,4-5", "-"):
            status, h, body = self.server.request(url, self.auth | {"Range": "bytes="+value})
            self.assertEqual((status, h["Content-Range"], body), (416, f"bytes */{len(data)}", b""))

    def test_studio_takes_share_the_player_and_range_route(self):
        media = self.s.folder(self.f) / "media"
        media.mkdir()
        ident = "a"*16
        (media / (ident+".mp4")).write_bytes(mp4())
        self.s.note(self.f, dict(id=ident, time=1, makes="film", kind="mp4", state="done"))
        self.assertEqual(self.s.get(dict(project=self.pid))["ready"][0]["media"], ident)
        response = self.server.request(self.url(ident), self.auth | {"Range": "bytes=4-7"})
        self.assertEqual((response[0], response[2]), (206, b"ftyp"))
        self.confirm()
        self.file.unlink()
        self.assertEqual(self.s.get(dict(project=self.pid))["ready"], [])

    def test_linked_studio_root_allows_takes_but_not_linked_media(self):
        root = self.s.root.rename(self.home / "shelves")
        self.s.root.symlink_to(root)
        media = self.s.folder(self.f) / "media"
        media.mkdir()
        ident = "a"*16
        (media / (ident+".mp4")).write_bytes(mp4())
        self.s.note(self.f, dict(id=ident, time=1, makes="film", kind="mp4", state="done"))
        self.assertEqual(self.s.get(dict(id=self.f, media=ident))[0], mp4())
        self.assertEqual(self.server.request(self.url(ident), self.auth)[2], mp4())
        media.symlink_to(media.rename(self.home / "copies"))
        self.assertEqual(self.server.request(self.url(ident), self.auth)[0], 404)

    def test_truncated_stream_closes_connection(self):
        self.confirm()
        handler = Mock(headers=http.client.HTTPMessage(), close_connection=False)
        handler.end_headers.side_effect = lambda: self.file.write_bytes(b"")
        video.serve(handler, self.s, dict(id=self.f, media=self.top()["media"]))
        self.assertTrue(handler.close_connection)

    def test_two_readers_and_early_leave(self):
        payload = mp4() + bytes(range(256))*2048
        self.file.write_bytes(payload)
        self.confirm()
        url = self.url(self.top()["media"])
        barrier = threading.Barrier(2)
        def reader(start):
            pieces = []
            def put(data):
                if len(pieces) == 1:
                    barrier.wait(2)
                self.assertLessEqual(len(data), 128*1024)
                pieces.append(data)
            self.server.request(url, self.auth | {"Range": f"bytes={start}-"}, send=put)
            self.assertEqual(b"".join(pieces[1:]), payload[start:])
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            list(pool.map(reader, (0, 128)))
        def gone(data):
            raise BrokenPipeError
        self.server.request(url, self.auth, send=gone)
        self.assertEqual(self.server.request(url, self.auth)[2], payload)
