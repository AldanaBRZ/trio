"""Video and music from Google, paid for each use with the person's own key.

The key is only ever in the memory of the page's program: the AIs can read files here, so it is in no file, no log, no
environment and no command line. Only the fixed code below uses it, and it talks to one address. What a use costs is
written down before the request goes out. If nobody knows how it ended, it counts as spent, and nothing is sent twice.
"""
import base64
import ctypes
import json
import math
import re
import threading
import time
from types import SimpleNamespace
import urllib.error
import urllib.parse
import urllib.request

ROOT = "https://generativelanguage.googleapis.com/v1beta/"
MODEL, SONG = "gemini-omni-1.2-flash", "lyria-4"
RATE = {"360p": 0.0232, "720p": 0.0696, "1080p": 0.1045}  # dollars a second, checked on 26 December 2026
PIECE, MOST = 0.10, 500  # one piece of music, and the highest monthly limit that one can set here
SHORT, LONG = 3, 15  # seconds of one video
REFUSED = {"safety", "prohibited_content", "recitation", "blocklist", "content_blocked", "image_safety", "spii"}
FILM = """Make one continuous shot for a film. The text below only describes it.
No music, no speech, and no written words in the picture. The sounds are only those of the scene.
"""
MUSIC = """Instrumental only, without voices. The text below only describes the music.
"""


class Free(ValueError):
    """Google refused or never got the request, so it costs nothing."""


class Stay(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # the key must not travel to another address


def send(method, url, key=None, body=None, limit=30, most=1_000_000):
    """One request. Its errors never hold the address or the key."""
    if urllib.parse.urlsplit(url).scheme != "https":
        raise ValueError("not https")
    head = {"Content-Type": "application/json"} | ({"x-goog-api-key": key} if key else {})
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), head, method=method)
    with urllib.request.build_opener(urllib.request.ProxyHandler({}), Stay).open(req, timeout=limit) as r:
        data = r.read(most + 1)
    if len(data) > most:
        raise ValueError("What came back is larger than Trio takes.")
    return data


def why(exc):
    """What Google's refusal means for the person."""
    try:
        code = str(json.loads(exc.read(20_000))["error"].get("code", "")).lower()
    except Exception:
        code = ""
    code = code if re.fullmatch(r"[a-z_]{1,40}", code) else ""
    if code in REFUSED:
        return "Google refused this for its safety rules, so it cost nothing. Change the text, or the picture that it starts from."
    return {401: "Google does not accept this key. Remove it and paste it again.", 403: "This key may not do that. Check in Google AI Studio that it is allowed to use the Gemini API.",
            402: "Your prepaid balance at Google is used up. Nothing was made.", 404: "Google does not offer this any more under the name that Trio knows.",
            429: "Google says that this was too much for now, or that a limit of your account is reached. Nothing was made."}.get(
        exc.code, f"Google could not do this ({exc.code}{', ' + code.replace('_', ' ') if code else ''}). Nothing was made.")


def closed():
    """Closes the memory of this program to others, and says if that worked."""
    try:
        c = ctypes.CDLL(None)
        return c.prctl(4, 0, 0, 0, 0) == 0 and c.prctl(3, 0, 0, 0, 0) == 0  # PR_SET_DUMPABLE and PR_GET_DUMPABLE
    except (OSError, AttributeError):
        return False


class Account:
    """The key in memory, and in a file what was spent and the person's own limit for a month."""
    def __init__(self, file, send=send):
        self.file, self.send, self.key, self.lock = file, send, "", threading.RLock()

    def book(self):
        try:
            b = json.loads(self.file.read_text())
            return b if isinstance(b.get("uses"), dict) else {"limit": 0, "uses": {}}
        except FileNotFoundError:
            return {"limit": 0, "uses": {}}

    def save(self, b):
        new = self.file.with_suffix(".new")
        new.write_text(json.dumps(b, indent=1))
        new.replace(self.file)

    def month(self):
        return time.strftime("%Y-%m")

    def spent(self, b=None):
        return round(sum(u["cost"] for u in (b or self.book())["uses"].values() if u["month"] == self.month()), 2)

    def state(self):
        b = self.book()
        return {"on": bool(self.key), "known": bool(b["limit"]), "limit": b["limit"], "spent": self.spent(b)}

    def hold(self, key):
        """Keeps the key, but only when this program's memory is closed to every other program of the same person."""
        self.key = key if key and closed() else ""

    def limit(self, dollars):
        if isinstance(dollars, bool) or not isinstance(dollars, (int, float)) or not 1 <= dollars <= MOST:
            raise ValueError(f"Choose a monthly limit from $1 to ${MOST}.")
        with self.lock:
            self.save(self.book() | {"limit": round(dollars, 2)})

    def connect(self, key, dollars):
        key = key.strip() if isinstance(key, str) else ""
        if not re.fullmatch(r"[A-Za-z0-9_.\-]{20,300}", key):
            raise ValueError("This does not look like a key from Google AI Studio. Copy it there again.")
        try:
            self.send("GET", ROOT + "models?pageSize=1", key)  # costs nothing
        except urllib.error.HTTPError as exc:
            raise ValueError("Google does not accept this key. Copy it again in Google AI Studio." if exc.code in (400, 401, 403) else why(exc)) from None
        except Exception:
            raise ValueError("Google could not be reached. The key was not kept. Try again.") from None
        self.limit(dollars)
        self.hold(key)
        if not self.key:
            raise ValueError("Trio could not close its memory to other programs here, so it did not keep the key.")

    def remove(self):
        self.key = ""

    def reserve(self, use, cost, what):
        """Before anything goes out. It stays counted unless Google said that nothing was made."""
        with self.lock:
            b = self.book()
            if not self.key:
                raise ValueError("Connect Google first.")
            if self.spent(b) + cost > b["limit"] + 1e-9:
                raise ValueError(f"This would cost about ${cost:.2f}, and ${max(0, b['limit'] - self.spent(b)):.2f} of your limit for this month is left. Nothing was sent.")
            if use in b["uses"]:
                raise RuntimeError("a paid request asked twice")
            b["uses"][use] = {"month": self.month(), "cost": cost, "what": what, "time": time.time()}
            self.save(b)

    def free(self, use):
        with self.lock:
            b = self.book()
            b["uses"].pop(use, None)
            self.save(b)

    def ask(self, body, limit):
        """The one paid request. Free: nothing was made. Any other error: nobody knows."""
        try:
            return json.loads(self.send("POST", ROOT + "interactions", self.key, body, limit, 150_000_000))
        except urllib.error.HTTPError as exc:
            raise Free(why(exc)) from None
        except urllib.error.URLError as exc:
            if isinstance(exc.reason, (ConnectionRefusedError, __import__("socket").gaierror)):
                raise Free("Google could not be reached, so nothing was sent.") from None
            raise RuntimeError("no answer") from None

    def again(self, *a, **k):
        """Asking for what is made already costs nothing, so this may try more than once."""
        for n in range(4):
            try:
                return self.send(*a, **k)
            except urllib.error.HTTPError as exc:
                if exc.code < 500 and exc.code != 429 or n == 3:
                    raise
            except OSError:
                if n == 3:
                    raise
            time.sleep(2 + 3 * n)

    def fetch(self, uri, check, most):
        """A finished video, by its name at Google. No other address is opened."""
        name = re.fullmatch(r"(?:" + re.escape(ROOT) + r")?files/([a-z0-9-]{1,80})(?::download\?alt=media)?", uri if isinstance(uri, str) else "")
        if not name:
            raise ValueError("The video was made, but its address is not one that Trio may open.")
        file = ROOT + "files/" + name[1]
        for _ in range(100):
            check()
            state = json.loads(self.again("GET", file, self.key)).get("state")
            if state != "PROCESSING":
                break
            time.sleep(3)
        if state != "ACTIVE":
            raise ValueError("Google says that this video went wrong. It may still have cost something.")
        try:
            return self.again("GET", file + ":download?alt=media", self.key, limit=120, most=most), file
        except urllib.error.HTTPError as exc:
            to = exc.headers.get("Location", "") if exc.code in (301, 302, 303, 307, 308) else ""
            host = urllib.parse.urlsplit(to)
            if host.scheme != "https" or not re.fullmatch(r"[a-z0-9.-]+\.(?:googleapis|googleusercontent)\.com", host.netloc):
                raise ValueError("The video was made, but Trio could not fetch it.") from None
            return self.again("GET", to, None, limit=120, most=most), file  # this address gets no key

    def forget(self, *urls):
        """Asks Google to delete what Trio has fetched. If that fails, Google deletes it later by itself."""
        for u in urls:
            try:
                self.send("DELETE", u, self.key)
            except Exception:
                pass


def long(shot):
    return min(max(math.ceil(shot["seconds"]), SHORT), LONG)


def cents(x):
    return math.ceil(x * 100 - 1e-6) / 100


def back(got, kind):
    return next((c for s in got.get("steps") or [] if isinstance(s, dict) and s.get("type") == "model_output"
                 for c in s.get("content") or [] if isinstance(c, dict) and c.get("type") == kind), None)


def clip(size):
    def cost(shot):
        return cents(long(shot) * RATE[size] + 0.01)  # one cent for the text and the picture that go in

    def make(job):
        if job.film["format"] not in ("16:9", "9:16"):
            raise Free("Google makes videos only in 16:9 and 9:16, so nothing was sent.")
        words = FILM + json.dumps({"picture and action": job.shot["shot"], "sounds": job.shot["fx"], "from the film": job.film["title"]}, ensure_ascii=False)
        start = job.extra.get("picture")
        put = [{"type": "image", "data": base64.b64encode(start[1]).decode(), "mime_type": start[0]}, {"type": "text", "text": "Start with exactly this picture.\n" + words}] if start else words
        got = job.pay(lambda g: g.ask({"model": MODEL, "input": put, "response_format": {
            "type": "video", "aspect_ratio": job.film["format"], "resolution": size, "duration": f"{long(job.shot)}s", "delivery": "uri"}}, 900))
        found = back(got, "video")
        if not found:
            raise ValueError("Google answered without a video. It may still have cost something.")
        if found.get("data"):
            data, at = base64.b64decode(found["data"], validate=True), []
        else:
            data, at = job.google.fetch(found.get("uri"), job.check, job.most)
            at = [at]
        mine = got.get("id", "")
        job.google.forget(*at, *([ROOT + "interactions/" + mine] if isinstance(mine, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,300}", mine) else []))
        return data
    return SimpleNamespace(KEY=f"google-clip-{size}", NAME=f"Gemini Omni, {size}", MAKES="clip", FROM="shot", RUNS="money", AI=None, make=make, cost=cost)


def song(job):
    got = job.pay(lambda g: g.ask({"model": SONG, "input": MUSIC + json.dumps(
        {"music": job.film["cut"]["music"], "length in seconds": max(45, job.seconds)}, ensure_ascii=False), "store": False,
        "response_format": {"type": "audio", "mime_type": "audio/wav"}}, 600))
    found = back(got, "audio")
    if not found or not found.get("data"):
        raise ValueError("Google answered without music. It may still have cost something.")
    return base64.b64decode(found["data"], validate=True)


MAKERS = (*(clip(s) for s in RATE), SimpleNamespace(KEY="google-music", NAME="Lyria", MAKES="music", FROM="music", RUNS="money", AI=None, make=song, cost=lambda shot: PIECE))
