"""Read-only links to finished films. Only videos.json and a live search know the paths."""
import contextlib
import os
from pathlib import Path
import re
import secrets
import stat
import struct
import threading
import time
import unicodedata

import hand
import media
import studio


ACTIONS = ("video-find", "video-confirm", "video-stop", "video-unlink")
TYPES = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm"}
WORK = re.compile(r"(?:^|[\W_])(?:scenes?|shots?|clips?|cache[sd]?|proxies|proxy|temp|tmp|work|wip|drafts?|previews?|parts?|chunks?|segments?|renders?[_ -]?cache|node_modules|media)\d*(?=$|[\W_])", re.I)
MAX_DEPTH, MAX_ENTRIES, MAX_VIDEOS, MAX_SECONDS = 5, 3000, 250, 8
CHANGED = "The video changed."
MISSING = "The video is missing or can’t be opened."
EXPIRED = "The search ended. Look again."
UNREADABLE = "Some folders could not be read."
MADE = "Made by you"


def links(folder):
    path = folder / "videos.json"
    return studio.read(path) if path.exists() else []


@contextlib.contextmanager
def directory(path):
    """Pin each directory as we go. Even a replaced parent may not redirect a read."""
    if not path.is_absolute() or ".." in path.parts:
        raise ValueError(MISSING)
    flags = os.O_DIRECTORY | os.O_NOFOLLOW
    fd = os.open("/", flags)
    try:
        for name in path.parts[1:]:
            old, fd = fd, os.open(name, flags, dir_fd=fd)
            os.close(old)
        yield fd
    finally:
        os.close(fd)


def movie(folder, file):
    rel = Path(file)
    if (rel.is_absolute() or ".." in rel.parts or rel.suffix.lower() not in TYPES
            or any(p.startswith(".") or WORK.search(p) for p in rel.parts)):
        raise ValueError(MISSING)
    with directory(Path(folder) / rel.parent) as fd:
        stream = os.fdopen(os.open(rel.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb")
    if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
        stream.close()
        raise ValueError(MISSING)
    return stream


def stamp(stream):
    st = os.fstat(stream.fileno())
    return st.st_size, st.st_mtime_ns, st.st_ino


def duration(stream, file):
    """Read bounded headers only. Jump over a large mdat when the MP4 index is at the end."""
    head = stream.read(65536)
    if file.lower().endswith(".webm"):
        if head.startswith(b"\x1aE\xdf\xa3") and b"webm" in head[:128]:
            info = head.partition(b"\x15\x49\xa9\x66")[2].split(b"\x1f\x43\xb6\x75")[0]
            scale = re.search(rb"\x2a\xd7\xb1([\x81-\x88])", info)
            unit = int.from_bytes(info[scale.end():scale.end()+scale[1][0]-128], "big") if scale else 1000000
            if val := re.search(rb"\x44\x89(?:\x84(.{4})|\x88(.{8}))", info, re.S):
                seconds = struct.unpack(">f" if val[1] else ">d", val[1] or val[2])[0] * unit / 1e9
                if 0 < seconds < 86400:
                    return round(seconds, 2)
        raise ValueError(MISSING)
    if b"mvhd" not in head and head[4:8] == b"ftyp":
        pos = 0
        for _ in range(32):
            stream.seek(pos)
            box = stream.read(16)
            size = int.from_bytes(box[:4], "big")
            if size == 1:
                size = int.from_bytes(box[8:], "big")
            if size < 8 or size > 1 << 50:
                break
            if box[4:8] == b"moov":
                head = head[:8] + box + stream.read(65536)
                break
            pos += size
    return media.video(head, most=86400)["seconds"]


def inspect(folder, file, known=()):
    with movie(folder, file) as stream:
        size, ns, inode = stamp(stream)
        for v in known:
            if (v["folder"], v["file"], v["size"], v["ns"], v["inode"]) == (folder, file, size, ns, inode):
                return v
        seconds = duration(stream, file)
        if stamp(stream) != (size, ns, inode):
            raise ValueError(CHANGED)
        return dict(id=secrets.token_hex(8), folder=folder, file=file, size=size, ns=ns, inode=inode, seconds=seconds)


def checked(v):
    try:
        stream = movie(v["folder"], v["file"])
    except OSError:
        raise ValueError(MISSING) from None
    if stamp(stream) != (v["size"], v["ns"], v["inode"]):
        stream.close()
        raise ValueError(CHANGED)
    return stream


def public(v):
    return dict(media=v["id"], seconds=v["seconds"], time=v["ns"]/1e9)


def status(folder, film):
    versions = links(folder)
    if not versions:
        return None

    def show(v):
        item = public(v)
        try:
            checked(v).close()
        except ValueError as e:
            item["problem"] = str(e)
        return item
    top = show(versions[0])
    number, language = identity(film)
    return dict(top, older=[show(v) for v in versions[1:]], number=number, language=language,
                older_plan=film["updated"] < top["time"])


def for_team(video):
    if video and video.get("problem"):
        return {"video problem": video["problem"]}
    return {"finished film": {"made by": "the person", "seconds": video["seconds"],
                              "older plan": video["older_plan"]}} if video else {}


def save(pairs):
    """Shared by the picker and the installer. Verify the entire selection before writing."""
    updates = {}
    for folder, v in pairs:
        checked(v).close()
        if folder not in updates:
            # An explicit replacement for a missing file can itself have an earlier date.
            previous = links(folder)
            updates[folder] = []
            for old in previous:
                with contextlib.suppress(ValueError):
                    checked(old).close()
                    updates[folder].append(old)
        rows = updates[folder]
        rows[:] = [x for x in rows if (x["folder"], x["file"]) != (v["folder"], v["file"])]
        rows.append(v)
    for folder, rows in updates.items():
        rows.sort(key=lambda x: x["ns"], reverse=True)
        if rows != links(folder):
            studio.write(folder / "videos.json", rows)


def install(root):
    rows = studio.read(root / "link-videos.json")
    if not isinstance(rows, list) or not 1 <= len(rows) <= MAX_VIDEOS:
        raise ValueError
    pairs = []
    for row in rows:
        if not isinstance(row, dict) or not all(isinstance(row.get(k), str) for k in ("film", "folder", "file")):
            raise ValueError
        folder = root / studio.key(row["film"])
        if folder.is_symlink() or studio.read(folder / "film.json")["id"] != folder.name:
            raise ValueError
        base = hand.place(row["folder"])
        name = hand.local_path(row["file"].replace("\\", "/"))
        if name.is_absolute():
            name = name.relative_to(base)
        pairs.append((folder, inspect(str(base), str(name), links(folder))))
    save(pairs)
    return len(pairs)


LANG = {name: code for code, names in dict(en="english", es="spanish español espanol", de="german deutsch",
        fr="french français", it="italian italiano", pt="portuguese português", nl="dutch", ja="japanese",
        pl="polish", zh="chinese", ru="russian", hi="hindi", ar="arabic").items() for name in [code, *names.split()]}
FOLDER_LANG = LANG | {"francais": "fr", "portugues": "pt"}


def plain(text):
    return unicodedata.normalize("NFC", text).casefold()


def name_words(text):
    """Whole words in small letters. A leading 04 and 4 agree, 04B and 04 do not."""
    words = "".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in plain(text)).split()
    return [re.sub(r"^0+(?=[0-9])", "", w) for w in words[:1]] + words[1:]


def spoken(words):
    return {LANG[w] for w in words if w in LANG}


def folder_languages(v):
    """Releases are often kept in one folder per language, with the same file names in each."""
    parts = (Path(v.get("folder", "")).name, *Path(v["file"]).parts[:-1])
    found = set()
    for label in map(plain, parts):
        if tag := re.fullmatch(r"([a-z]{2})[-_]([a-z]{2})", label):
            if tag[2] in LANG and tag[2] != tag[1]:
                continue  # EN-ES can hold both languages. es-ES and es-MX still mean Spanish.
            label = tag[1]
        if label in FOLDER_LANG:
            found.add(FOLDER_LANG[label])
    return found


def field_language(film):
    found = spoken(name_words(film["languages"]))
    return next(iter(found)) if len(found) == 1 else ""


def leading_number(words):
    return words[0] if words and re.fullmatch(r"[0-9]{1,3}[a-c]?", words[0]) else None


def identity(film, *, for_folder=False, exact_folders=()):
    """A folder can corroborate a title code that alone is too ambiguous to group films."""
    parts = re.findall(r"[^\W_]+", film["title"])
    number = leading_number(name_words(film["title"]))
    # Punctuation can be part of a number, as in 04-05, 1.5, 16:9 or 50%.
    # A separated four-digit title can follow an episode number, as in "04. 2001".
    if re.match(r"\s*\d+\s*(?:%|[-–—.](?!\s+\d{4}\b)\s*\d|[,:/]\s*\d)", film["title"]):
        number = None
    language = field_language(film)
    if not language and parts:
        places = {1 if number else 0, len(parts) - 1}
        codes = {i for i in places if i < len(parts) and re.fullmatch(r"[A-Z]{2}", parts[i]) and plain(parts[i]) in LANG}
        rest = [w for i, w in enumerate(parts) if i not in codes and w.isalpha()]
        if len(codes) == 1:
            code = LANG[plain(parts[codes.pop()])]
            lower = any(c.islower() for w in rest for c in w)
            caps = any(w.isupper() and len(w) > 1 for w in rest)
            # In all caps, IT may be a word. Only an unopposed exact copy can confirm it.
            supported = for_folder and not film["languages"] and (lower or not caps or exact_folders == {code})
            if lower and not caps or supported:
                language = code
    return number, language


def score(film, v, previous, exact_folders=()):
    """Rank, certain, words in common. Only the same name is certain. All else is a question."""
    path = Path(v["file"])
    name = plain(path.name)
    title, found, code = name_words(film["title"]), name_words(path.stem), field_language(film)
    full = title + [code] if code and code not in title else title
    same = bool(title) and sorted(found) in (sorted(title), sorted(full))
    close = abs(film["seconds"] - v["seconds"]) <= max(1, film["seconds"] * .05)
    linked = any(name == plain(Path(old["file"]).name) for old in previous)
    common = len(set(full) & set(found)) / (len(set(full) | set(found)) or 1)
    folders = folder_languages(v)
    named = re.search(r"(?<![\w.-])" + re.escape(name) + r"(?![\w-]|\.\w)", plain(film["notes"]))
    own = not folders or folders == {identity(film, for_folder=same, exact_folders=exact_folders)[1]}
    if named or linked or same:
        # A folder can support a named cut's priority without making it certain.
        if not own and folders != {identity(film, for_folder=True)[1]}:
            return 1, False, common
        rank = 4 if named else 3 if linked else 2
        return rank, own and (linked or close), common + 1
    number = leading_number(title)
    key = [w for w in title if w != number and w not in LANG] or title
    return int(number is not None and number == leading_number(found)
               or bool(key) and set(key) <= set(found)), False, common + own


def other_language(film, v):
    """A new export in another language is no news for this film."""
    folders = folder_languages(v)
    _, language = identity(film, for_folder=bool(folders))
    if not language:
        return False
    if folders - {language}:
        return True
    # A copy may omit the episode number or language tag. Adding v2 to a shortened
    # title doesn't turn "En" into a language either.
    parts = name_words(film["title"])
    title = set(parts)
    words = set(name_words(Path(v["file"]).stem))
    if title - {leading_number(parts), language} <= words or all(re.fullmatch(r"v\d+", w) for w in words - title):
        words -= title
    said = spoken(words)
    return bool(said and language not in said)


def suggestions(films, videos, saved, automatic, check):
    """A shared first choice or competing names require a decision, even with exact notes."""
    picks, owners = {}, {}
    linked = {x["id"] for versions in saved.values() for x in versions}
    by_name = {}
    if not automatic:
        for v in videos:
            key = tuple(sorted(name_words(Path(v["file"]).stem)))
            by_name.setdefault(key, set()).update(folder_languages(v))
    for f in films:
        check()
        ident = f["id"]
        previous = saved[ident]
        exact_folders = by_name.get(tuple(sorted(name_words(f["title"]))), ())
        # A known file must not hide a new, less certain candidate from the question.
        ranked = [(*score(f, v, previous, exact_folders), v) for v in videos
                  if not automatic or v["id"] not in linked and not other_language(f, v)
                  and (not previous or v["ns"] > previous[0]["ns"])]
        best = max((x[0] for x in ranked), default=0)
        if not best:
            continue
        ranked = sorted((x for x in ranked if x[0] == best), key=lambda x: -x[2])  # newest first among equals
        choices = [x[3] for x in ranked]
        for v in choices:
            owners.setdefault(v["id"], []).append((best, ident))
        picks[ident] = best, all(x[1] for x in ranked[:1]), choices
    rows = []
    for ident, (best, sure, choices) in picks.items():
        v = choices[0]
        shared = any(s >= best and i != ident for x in choices for s, i in owners[x["id"]])
        clear = sure and not automatic and not shared and len({plain(Path(x["file"]).name) for x in choices}) == 1
        rows.append(dict(film=ident, media=v["id"], clear=clear,
                         older=[x["id"] for x in choices[1:]]))
    return rows


class SearchExpired(ValueError):
    """The film or its links changed after the search started."""


class Search:
    def __init__(self, studio, project, folder):
        self.studio, self.project, self.folder = studio, project, folder
        self.id = secrets.token_hex(8)
        self.stop = threading.Event()
        self.result = {"looking": True}
        self.files = {}
        self.warning = ""
        self.thread = threading.Thread(target=self.run, daemon=True)

    def walk(self, path, rel=Path()):
        with directory(path / rel) as fd, os.scandir(fd) as entries:
            for entry in entries:
                self.check()
                self.count += 1
                if self.count > MAX_ENTRIES or len(self.files) >= MAX_VIDEOS:
                    raise TimeoutError
                if entry.name.startswith(".") or WORK.search(entry.name):
                    continue
                child = rel / entry.name
                try:
                    if entry.is_dir(follow_symlinks=False):
                        if len(child.parts) <= MAX_DEPTH:
                            yield from self.walk(path, child)
                    elif child.suffix.lower() in TYPES and entry.is_file(follow_symlinks=False):
                        yield str(child)
                except (InterruptedError, TimeoutError):
                    raise
                except OSError:
                    self.warning = UNREADABLE

    def check(self):
        if self.stop.is_set():
            raise InterruptedError
        if time.monotonic() > self.end:
            raise TimeoutError

    def run(self):
        try:
            self.count, self.end = 0, time.monotonic() + MAX_SECONDS
            self.find()
        except TimeoutError:
            self.result = {"pairs": [], "files": [], "warning": "Search limit reached. Try a smaller folder."}
        except SearchExpired:
            self.result = {"error": EXPIRED}
        except Exception:
            self.result = {"error": "Could not read the folder or videos. Check the folder and try again."}

    def find(self):
        s = self.studio
        automatic = self.folder is None
        films = [f for f, _ in s.desk.films(self.project, s.projects())]
        self.versions = {f["id"]: f["version"] for f in films}
        self.saved = {f["id"]: links(s.folder(f["id"])) for f in films}
        known = [v for group in self.saved.values() for v in group]
        roots = {v["folder"] for v in known} if automatic else {str(hand.place(self.folder))}
        for folder in sorted(roots):
            try:
                for file in self.walk(Path(folder)):
                    with contextlib.suppress(OSError, ValueError):
                        file.encode()
                        v = inspect(folder, file, known)
                        self.files[v["id"]] = v
            except InterruptedError:
                return
            except TimeoutError:
                self.warning = "Search limit reached. Try a smaller folder."
                break
            except OSError:
                self.warning = UNREADABLE
        videos = sorted(self.files.values(), key=lambda x: x["ns"], reverse=True)
        rows = suggestions(films, videos, self.saved, automatic, self.check)
        self.result = dict(pairs=rows, warning=self.warning,
                           files=[dict(public(v), name=v["file"]) for v in videos])

    def confirm(self, choices):
        if not isinstance(choices, list) or not 1 <= len(choices) <= MAX_VIDEOS:
            raise ValueError("Choose a film and video first.")
        s, pairs = self.studio, []
        owners = s.projects()["films"]
        for pair in choices:
            if not isinstance(pair, dict):
                raise ValueError(EXPIRED)
            ident, media_id = studio.key(pair.get("film")), studio.key(pair.get("media"))
            folder = s.folder(ident)
            if (owners.get(ident, "") != self.project or ident not in self.saved
                    or studio.read(folder / "film.json")["version"] != self.versions[ident]
                    or self.saved[ident] != links(folder) or media_id not in self.files):
                raise SearchExpired(EXPIRED)
            pairs.append((folder, self.files[media_id]))
        save(pairs)
        for folder, _ in pairs:
            self.saved[folder.name] = links(folder)
        return {}


def action(s, q):
    if q["do"] == "video-unlink":
        folder = s.folder(q.get("id"))
        versions = links(folder)
        if not versions or versions[0]["id"] != studio.key(q.get("media")):
            raise ValueError(CHANGED)
        (folder / "videos.json").unlink()
        return {}
    if q["do"] == "video-find":
        pid = q.get("id")
        if pid != "":
            s.desk.project(studio.key(pid))
        if s.search:
            s.search.stop.set()
        s.search = Search(s, pid, q.get("folder"))
        s.search.thread.start()
        return {"search": s.search.id}
    if not s.search or s.search.id != studio.key(q.get("search")):
        raise ValueError(EXPIRED)
    if q["do"] == "video-stop":
        s.search.stop.set()
        s.search = None
        return {}
    if s.search.result.get("looking") or "error" in s.search.result:
        raise ValueError(EXPIRED)
    return s.search.confirm(q.get("pairs"))


def serve(handler, service, query):
    """Stream from the checked descriptor. No Studio lock held during a transfer."""
    try:
        stream, kind = service.stream(query)
    except (OSError, ValueError, KeyError, TypeError):
        return handler.send(404, {"error": MISSING})
    with stream:
        size = os.fstat(stream.fileno()).st_size
        first, last = 0, size - 1
        ranges = handler.headers.get_all("Range")
        if ranges:
            match = re.fullmatch(r"bytes=(\d{0,20})-(\d{0,20})", ranges[0], re.I)
            if match:
                start, end = match.groups()
                if start:
                    first = int(start)
                    if end:
                        last = min(last, int(end))
                else:
                    first = max(0, size - int(end or 0))
            if len(ranges) != 1 or not match or first > last:
                return handler.send(416, b"", headers=(("Content-Range", f"bytes */{size}"),))
        left = last - first + 1
        handler.send_response(206 if ranges else 200)
        handler.send_header("Content-Type", kind)
        handler.send_header("Content-Length", str(left))
        handler.send_header("Accept-Ranges", "bytes")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("X-Content-Type-Options", "nosniff")
        handler.send_header("Cross-Origin-Resource-Policy", "same-origin")
        if ranges:
            handler.send_header("Content-Range", f"bytes {first}-{last}/{size}")
        try:
            handler.end_headers()
            stream.seek(first)
            while left and (chunk := stream.read(min(left, 128 * 1024))):
                handler.wfile.write(chunk)
                left -= len(chunk)
            if left:
                handler.close_connection = True
        except OSError:  # client closed or the drive went away
            handler.close_connection = True
