"""What the person makes by hand on another website, and brings to a shot.

Trio opens a fixed address and copies the direction. The person makes and downloads the file there.
Meanwhile Trio looks for new files in the one folder that the person chose, and offers them. It reads nothing
from the website, and never opens or shows a file that was there before.
"""
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import temporary
import time

import draft
import media

SITES = {"flow": {"name": "Flow", "url": "https://flow.google.com/", "does": "Make in Flow", "from": "shot", "for": "shot"},
         "genie": {"name": "Project Genie", "url": "https://labs.google/fx/projectgenie", "does": "Record in Genie", "from": "shot", "for": "shot"},
         "music": {"name": "Flow Music", "url": "https://www.flowmusic.app/", "does": "Make in Flow Music", "from": "music", "for": "film"}}
KINDS = {"mp4": "clip", "png": "picture", "jpg": "picture", "jpeg": "picture", "wav": "sound", "mp3": "sound", "m4a": "sound"}
OPEN = 3 * 3600  # so long Trio waits for a file, in seconds
OURS = "trio-"  # what Studio itself saves there, such as the picture of a shot


def local_path(text):
    """The folder that the person named, also when they gave it as Windows shows it."""
    text = str(text).strip().strip('"').strip()
    if m := re.fullmatch(r"([A-Za-z]):[\\/](.*)", text):
        text = f"/mnt/{m[1].lower()}/" + m[2].replace("\\", "/")
    if not text or len(text) > 1024 or "\x00" in text:
        raise ValueError("Check the path.")
    return Path(text)


def place(text):
    path = local_path(text)
    if len(str(path)) > 500 or not path.is_absolute() or not path.is_dir():
        raise ValueError("This folder was not found. Copy its whole path, such as C:\\Users\\you\\Downloads.")
    path = path.resolve()
    if len(path.parts) < 3 or path.parts[1] == "mnt" and len(path.parts) < 4 or path == Path.home():
        raise ValueError("Choose the folder with your downloads, not a whole drive or home folder.")
    return path


def shown(path):
    """A folder as the person knows it."""
    m = re.fullmatch(r"/mnt/([a-z])/(.*)", str(path))
    return f"{m[1].upper()}:\\" + m[2].replace("/", "\\") if m else str(path)


def usual(find=shutil.which, run=subprocess.run):
    """Where browsers save downloads if nobody changed it, as a proposal. Nothing in there is looked at."""
    try:
        if exe := find("cmd.exe"):
            home = run([exe, "/d", "/c", "echo %USERPROFILE%"], capture_output=True, text=True, timeout=5, stdin=subprocess.DEVNULL,
                       cwd=Path(exe).parent).stdout.strip()
            return home + "\\Downloads" if re.fullmatch(r"[A-Za-z]:\\[^%\r\n]+", home) else ""
        return str(Path.home() / "Downloads") if (Path.home() / "Downloads").is_dir() else ""
    except (OSError, subprocess.SubprocessError):
        return ""


class Wait:
    """One click on "Make in ...": from now on, new files in this folder are offered for this shot."""
    def __init__(self, film, shot, site, folder):
        self.film, self.shot, self.site, self.folder = film, shot, site, folder
        self.since, self.sizes, self.files, self.not_these = time.time(), {}, {}, set()

    def over(self):
        return time.time() > self.since + OPEN

    def kinds(self):
        return {k for k, v in KINDS.items() if (v == "sound") == (SITES[self.site]["for"] == "film")}

    def look(self):
        """New files that are complete: they have the right ending, and the size that they had at the last look."""
        now, kinds = {}, self.kinds()
        try:
            with os.scandir(self.folder) as every:
                for e in every:
                    end = e.name.rpartition(".")[2].lower()
                    if end not in kinds or e.name.startswith(OURS) or e.name in self.not_these or not e.is_file(follow_symlinks=False):
                        continue
                    s = e.stat(follow_symlinks=False)
                    if max(s.st_mtime, s.st_ctime) >= self.since - 1 and 0 < s.st_size <= most(end, self.shot):
                        now[e.name] = (s.st_size, s.st_mtime)
        except OSError:
            raise ValueError("The folder with your downloads can't be read now.") from None
        ready = [n for n in now if self.sizes.get(n) == now[n]]
        self.sizes = now
        known = {n: k for k, n in self.files.items()}
        self.files = {known.get(n) or secrets.token_hex(8): n for n in ready}
        return [{"key": k, "name": n, "size": now[n][0], "makes": makes(n, self.shot)} for k, n in
                sorted(self.files.items(), key=lambda x: now[x[1]][1], reverse=True)]

    def read(self, k):
        """The bytes of one file that was offered, and its name."""
        name = self.files.get(k)
        if not name:
            raise ValueError("This file is not offered any more.")
        limit = most(name.rpartition(".")[2].lower(), self.shot)
        try:
            with open(os.open(self.folder / name, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
                data = f.read(limit + 1)
        except OSError:
            raise ValueError("This file is not there any more.") from None
        if not 0 < len(data) <= limit:
            raise ValueError("This file is larger than Studio takes.")
        return data, name


def makes(name, shot):
    kind = KINDS.get(name.rpartition(".")[2].lower())
    if not kind:
        raise ValueError("Studio takes MP4 videos, PNG or JPG pictures, and WAV, MP3 or M4A sounds.")
    if not shot and kind != "sound":
        raise ValueError("Only a sound can be the music.")
    return kind if shot else "music"


def most(end, shot):
    return media.MOST[KINDS[end] if shot else "music"]


def facts(data, name, kind):
    """What the file is, from the file itself. For a sound also a copy as WAV, for the same loudness as the others."""
    end = {"jpeg": "jpg"}.get(e := name.rpartition(".")[2].lower(), e)
    if kind == "picture":
        return media.picture(data), None
    out = media.video(data) if kind == "clip" else {"kind": end}
    if kind != "clip" and end == "wav":
        return media.sound(data, 900), data
    with temporary.directory(prefix="trio-hand-") as tmp:
        tmp = Path(tmp)
        (tmp / f"in.{end}").write_bytes(data)
        try:
            if kind == "clip":
                draft.ffmpeg(["-i", "in.mp4", "-map", "0:a:0", "-t", "1", "-f", "null", "-"], tmp, lambda: None, 60)
                return out | {"heard": True}, None
            draft.ffmpeg(["-i", f"in.{end}", "-map", "0:a:0", "-t", "900", "out.wav"], tmp, lambda: None, 120)
            wav = (tmp / "out.wav").read_bytes()
        except (OSError, ValueError):
            if kind == "clip":  # it has no sound, or that could not be found out
                return out | {"heard": False}, None
            raise ValueError("This is not a sound that Studio can play.") from None
    return out | {"seconds": media.sound(wav, 900)["seconds"]}, wav
