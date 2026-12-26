"""When each word is said, with faster-whisper."""
import sys

from base import OUT, PLACE, serve
sys.path.insert(0, str(PLACE))
try:
    import fw_cuda  # noqa: F401  finds the CUDA files, where the tool came with this helper
except ImportError:
    pass
from faster_whisper import WhisperModel

model = WhisperModel("large-v3", device="cuda", compute_type="float16", download_root=str(PLACE / "models"), local_files_only=True)


def make(job):
    parts, _ = model.transcribe(str(OUT / job["from"]), word_timestamps=True, language=job["language"])
    return {"words": [[w.word.strip(), round(float(w.start), 2), round(float(w.end), 2)] for p in parts for w in p.words]}


serve(make)
