"""Latin American Spanish speech with Kokoro."""
import os
from pathlib import Path
import re

from base import OUT, serve
from kokoro import KPipeline
from misaki.espeak import EspeakG2P
import numpy
import soundfile

say, sounds = KPipeline(lang_code="e", device="cuda", repo_id="hexgrad/Kokoro-82M"), EspeakG2P(language="es-419")
say.g2p = lambda s: (sounds(s)[0].replace("θ", "s"), None)


def make(job):
    voice = next(Path(os.environ["HF_HOME"]).rglob(job["voice"] + ".pt"))
    text = re.sub(r"\bIA\b", "i a", job["text"])
    parts = [x.audio.cpu().numpy() for x in say(text, voice=str(voice), speed=1.0)]
    soundfile.write(str(OUT / job["to"]), numpy.concatenate(parts), 24000, subtype="PCM_16")


serve(make)
