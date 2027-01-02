"""What a maker brought back for a film: is it what was asked for, and can one hear it?"""
import io
import json
from pathlib import Path
import re
import shutil
import struct
import subprocess
import wave
import temporary
from children import environment

MOST = {"scene": 300_000, "picture": 20_000_000, "sound": 40_000_000, "voice": 40_000_000, "music": 100_000_000, "clip": 200_000_000, "film": 1_000_000_000}
TYPES = {"png": "image/png", "jpg": "image/jpeg", "wav": "audio/wav", "mp3": "audio/mpeg", "m4a": "audio/mp4", "mp4": "video/mp4", "json": "application/json"}
LOUD, PEAK, LIFT = -20, -1.5, 35  # the loudness of every sound, its highest peak, and the most to add, in dB


def picture(data):
    """The kind and size of a picture, from the file itself and not from its name."""
    kind = w = h = 0
    if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR" and data[-8:-4] == b"IEND":
        kind, (w, h) = "png", struct.unpack(">II", data[16:24])
    elif data.startswith(b"\xff\xd8\xff") and data.rstrip(b"\0").endswith(b"\xff\xd9"):
        i = 2
        while i + 9 < len(data) and data[i] == 0xFF:
            if 0xC0 <= data[i + 1] <= 0xCF and data[i + 1] not in (0xC4, 0xC8, 0xCC):
                kind, (h, w) = "jpg", struct.unpack(">HH", data[i + 5:i + 9])
                break
            i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    if not kind or not (64 <= w <= 8192 and 64 <= h <= 8192):
        raise ValueError("What came back is not a picture that Trio can show.")
    return {"kind": kind, "width": w, "height": h}


def sound(data, most=185):
    try:
        with wave.open(io.BytesIO(data)) as f:
            long = f.getnframes() / f.getframerate()
    except (wave.Error, EOFError, ZeroDivisionError, struct.error):
        long = 0
    if not 0.2 <= long <= most:
        raise ValueError("What came back is not a sound that Trio can play.")
    return {"kind": "wav", "seconds": round(long, 1)}


def video(data, most=3700):
    """The length of an MP4 file, from its own header."""
    i, long = data.find(b"mvhd"), 0
    if data[4:8] == b"ftyp" and i > 0 and len(data) > i + 32:
        try:
            each, all_ = struct.unpack(">IQ", data[i + 24:i + 36]) if data[i + 4] else struct.unpack(">II", data[i + 16:i + 24])
            long = all_ / each
        except (struct.error, ZeroDivisionError):
            pass
    if not 0.2 <= long <= most:
        raise ValueError("What came back is not a video that Trio can play.")
    return {"kind": "mp4", "seconds": round(long, 2)}


def scene(data):
    """A scene that scenes.check() let through: only its description and its tool go into the film's list."""
    s = json.loads(data)
    return {"kind": "json", "about": s["about"], "tool": s["tool"]}


CHECK = {"scene": scene, "picture": picture, "sound": sound, "voice": sound, "music": lambda data: sound(data, 300), "clip": video, "film": video}


def ffmpeg(remotion=None):
    """Use the same installed copy for checking, joining and adjusting sound."""
    if exe := shutil.which("ffmpeg") or shutil.which("ffmpeg.exe"):
        return exe
    if remotion is None:
        try:
            remotion = json.loads((temporary.home_path() / "local.json").read_text()).get("remotion")
        except (OSError, ValueError, AttributeError):
            return None
    if isinstance(remotion, str) and remotion:
        modules = Path(remotion).resolve() / "remotion" / "node_modules"
        for folder in [modules / ".bin", *sorted((modules / "@remotion").glob("compositor-*"))]:
            if exe := shutil.which("ffmpeg", path=str(folder)) or shutil.which("ffmpeg.exe", path=str(folder)):
                return exe


def even(data, find=None, run=subprocess.run):
    """A copy of a sound as MP3, as loud as the others. Returns it and what was added, or None and why not.
    ffmpeg gets the sound through a pipe, so that it needs no file, and the original stays as it is."""
    ff = (find("ffmpeg") or find("ffmpeg.exe")) if find else ffmpeg()
    if not ff:
        return None, "Not made louder: ffmpeg was not found."
    base = [ff, "-hide_banner", "-nostats", "-f", "wav", "-i", "pipe:0"]
    try:
        got = run([*base, "-af", "loudnorm=print_format=json", "-f", "null", "-"], input=data, env=environment("media"), capture_output=True, timeout=60, check=True)
        now = float(json.loads(re.findall(rb"\{[^{}]*\}", got.stderr)[-1])["input_i"])
        if not now > -70:  # also when it is no number
            return None, "Almost silent, so it was left as it is."
        more = max(-LIFT, min(LIFT, LOUD - now))
        got = run([*base, "-af", f"volume={more:.1f}dB,alimiter=limit={10 ** (PEAK / 20):.3f}:level=false", "-map_metadata", "-1",
                   "-ar", "48000", "-b:a", "192k", "-f", "mp3", "pipe:1"], input=data, env=environment("media"), capture_output=True, timeout=60, check=True)
        if len(got.stdout) < 500:
            raise ValueError
        return got.stdout, f"{'Louder' if more >= 0 else 'Quieter'} by {abs(more):.0f} dB, so that all sounds are alike."
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        return None, "Not made louder: ffmpeg could not do it."
