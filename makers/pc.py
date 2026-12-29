"""What the programs on this computer can make for a film. They cost nothing and use no plan.

Each of them runs one of the fixed scripts in the folder pc/, with the Python of the tool itself.
Where the tools are is in the file .home/local.json, for example {"kokoro": "/mnt/c/tools/kokoro"}.
Trio looks there for the folder .venv, and offers only what it finds.
"""
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import time
from types import SimpleNamespace
from children import environment

SCRIPTS = Path(__file__).resolve().parent.parent / "pc"
TOOLS = {"comfyui": "ComfyUI", "chatterbox": "Chatterbox", "kokoro": "Kokoro", "whisper": "faster-whisper", "acestep": "ACE-Step", "blender": "Blender", "remotion": "Remotion"}
PURPOSE = {"comfyui": "Makes pictures and clips.", "chatterbox": "Makes voices.", "kokoro": "Makes voices.",
           "whisper": "Times the subtitles.", "acestep": "Makes music.", "blender": "Draws scenes in 3D.",
           "remotion": "Draws moving titles and diagrams."}
SIZE = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (1024, 1024)}
SMALL = {"16:9": (960, 544), "9:16": (544, 960), "1:1": (704, 704)}
LABEL = re.compile(r"(?m)^\s*(EN|ES|English|Inglés|Spanish|Español)\s*[—–:-]\s*")


def spoken(text, lang):
    """The words to say in one language. A text without labels such as "EN — …" is taken as it is."""
    parts = LABEL.split(text)
    said = {}
    for name, words in zip(parts[1::2], parts[2::2]):
        said.setdefault("en" if name in ("EN", "English", "Inglés") else "es", words.strip())
    return said.get(lang, "") if said else text.strip()


WRITING = re.compile(r"""["“”«»„]|\b(text|words?|writing|written|lettering|letters|reads|says|saying|title|label(l?ed)?|caption|texto|palabras?|letras|escrit[oa]s?|dice|pone|título)\b""", re.I)


def pictured(text):
    """The models on this computer fill signs with letters that mean nothing. So signs stay empty, unless the shot asks for writing."""
    return text if WRITING.search(text) else re.sub(r"[.,;:\s]*$", "", text) + ". Without writing: all signs, screens and labels are blank."


def frames(seconds):
    """Wan makes 4n + 1 pictures, 24 for a second, and up to 5 seconds."""
    return 4 * round(min(max(seconds, 1), 5) * 6) + 1


def still(film, shot, seed):
    w, h = SIZE[film["format"]]
    return {"text": pictured(shot["shot"]), "width": w, "height": h, "seed": seed}


def clip(film, shot, seed):
    w, h = SMALL[film["format"]]
    return {"text": pictured(shot["shot"]), "width": w, "height": h, "frames": frames(shot["seconds"]), "seed": seed}


def maker(key, name, makes, comes_from, tool, data, kind, lang=""):
    return SimpleNamespace(KEY=key, NAME=name, MAKES=makes, FROM=comes_from, RUNS="pc", AI=None, TOOL=tool, data=data, KIND=kind, LANG=lang)


MAKERS = (
    maker("zimage-picture", "Z-Image on this PC", "picture", "shot", "comfyui", still, "png"),
    maker("wan-clip", "Wan on this PC", "clip", "shot", "comfyui", clip, "mp4"),
    maker("chatterbox-voice", "Chatterbox, English", "voice", "voice", "chatterbox",
          lambda film, shot, seed: {"text": spoken(shot["voice"], "en"), "seed": seed}, "wav", "en"),
    maker("kokoro-voice", "Kokoro, Spanish", "voice", "voice", "kokoro",
          lambda film, shot, seed: {"text": spoken(shot["voice"], "es"), "voice": "af_heart"}, "wav", "es"),
    maker("acestep-music", "ACE-Step on this PC", "music", "music", "acestep",
          lambda film, shot, seed: {"text": shot["music"], "seconds": min(max(shot["seconds"] + 12, 30), 240), "seed": seed}, "wav"),
)


def python(place):
    """The tool's own Python, for Windows or for Linux, or None."""
    return next((p for x in (".venv/Scripts/python.exe", ".venv/bin/python") if (p := Path(place) / x).is_file()), None)


class Program:
    """A tool that is open and makes one thing after the other, so that it loads only once."""

    def __init__(self, tool, place, folder, cache, fds=()):
        exe, self.folder, self.n, self.beat = python(place), folder, 0, 0
        if not exe:
            raise ValueError(f"{TOOLS[tool]} was not found on this computer.")
        self.name, self.windows = TOOLS[tool], exe.suffix == ".exe"
        cache.mkdir(parents=True, exist_ok=True)
        self.alive()
        env = environment("media")
        with open(folder / "log.txt", "wb") as log:
            self.p = subprocess.Popen([exe, "-B", "-u", *(self.path(x) for x in (SCRIPTS / f"run_{tool}.py", folder, Path(place), cache))],
                                      cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, pass_fds=fds)

    def path(self, p):
        if not self.windows:
            return str(p)
        return subprocess.run(["wslpath", "-w", str(p)], env=environment("media"), capture_output=True, text=True, check=True, timeout=20).stdout.strip()

    def alive(self):
        self.beat += 1
        (self.folder / "alive").write_text(str(self.beat))

    def wait(self, name, check, limit):
        """What the tool wrote into this file. check() raises when the person stops it."""
        f, end, beat = self.folder / name, time.monotonic() + limit, 0
        while not f.exists():
            check()
            if self.p.poll() is not None:
                raise ValueError(f"{self.name} closed before it was done.")
            if time.monotonic() > end:
                raise ValueError(f"{self.name} took longer than {limit / 60:.0f} minutes, so it was closed.")
            if time.monotonic() - beat > 5:
                self.alive()
                beat = time.monotonic()
            time.sleep(0.2)
        return json.loads(f.read_text(encoding="utf-8"))

    def make(self, data, check, limit=1200):
        self.n += 1
        tmp = self.folder / "job.tmp"
        tmp.write_text(json.dumps(data), encoding="utf-8")
        tmp.replace(self.folder / f"job-{self.n}.json")
        got = self.wait(f"done-{self.n}.json", check, limit)
        if got.get("ok") is not True:
            raise ValueError(f"{self.name} could not make this one.")
        return got

    def close(self):
        """Without the file "alive" the tool ends by itself, also on the Windows side."""
        (self.folder / "alive").unlink(missing_ok=True)
        try:
            self.p.wait(20)
        except subprocess.TimeoutExpired:
            os.killpg(self.p.pid, signal.SIGKILL)
            self.p.wait()
