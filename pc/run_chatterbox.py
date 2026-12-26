"""English speech with Chatterbox."""
from base import OUT, serve
import soundfile
import torch
from chatterbox.tts import ChatterboxTTS

model = ChatterboxTTS.from_pretrained(device="cuda")


def make(job):
    torch.manual_seed(job["seed"])
    sound = model.generate(job["text"])
    soundfile.write(str(OUT / job["to"]), sound.squeeze(0).cpu().numpy(), model.sr, subtype="PCM_16")


serve(make)
