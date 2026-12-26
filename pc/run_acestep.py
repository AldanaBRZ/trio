"""Music without words with ACE-Step."""
import os
import sys

from base import OUT, PLACE, end, serve
sys.path.insert(0, str(PLACE))
os.chdir(OUT)
import soundfile
from acestep.handler import AceStepHandler
from acestep.inference import GenerationConfig, GenerationParams, generate_music

model = AceStepHandler()
_, ok = model.initialize_service(project_root=str(PLACE), config_path="acestep-v15-xl-turbo", device="cuda",
                                 use_flash_attention=False, compile_model=False, offload_to_cpu=False)
if not ok:
    end(1)


def make(job):
    got = generate_music(model, None, GenerationParams(
        caption=job["text"], lyrics="[Instrumental]", instrumental=True, thinking=False, use_cot_caption=False, use_cot_metas=False,
        use_cot_language=False, duration=job["seconds"], seed=job["seed"], inference_steps=8),
        GenerationConfig(batch_size=1, use_random_seed=False, seeds=[job["seed"]], audio_format="wav"), save_dir=str(OUT))
    if not got.success:
        raise RuntimeError(str(got.error)[:300])
    data, rate = soundfile.read(got.audios[0]["path"])  # it holds decimal numbers, which not every program can read
    soundfile.write(OUT / job["to"], data.clip(-1, 1), rate, format="WAV", subtype="PCM_16")


serve(make)
