"""The start of every run_*.py here. Trio runs these with the Python of the tool itself.

They are fixed programs: what Trio passes on is data (a text and a few numbers), never a command
or a path. Nothing is downloaded. They write only into the folder that Trio gives them.
Trio puts a job in as job-1.json, job-2.json … and reads done-1.json … back. The file "alive"
changes while Trio wants this program. When it is gone or stands still, this program ends, with
everything it started."""
import json
import os
from pathlib import Path
import sys
import threading
import time
import traceback

OUT, PLACE, CACHE = map(Path, sys.argv[1:4])
for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE", "HF_DATASETS_OFFLINE", "TQDM_DISABLE", "HF_HUB_DISABLE_TELEMETRY",
          "PYTHONDONTWRITEBYTECODE"):
    os.environ[k] = "1"
for k in ("NUMBA_CACHE_DIR", "TORCH_HOME", "MPLCONFIGDIR", "XDG_CACHE_HOME"):
    os.environ[k] = str(CACHE)
if (PLACE / "hf-cache").is_dir():
    os.environ["HF_HOME"] = str(PLACE / "hf-cache")
kids = []


def end(code=0):
    for k in kids:
        k.kill()
    os._exit(code)


def watch():
    seen, since = None, time.monotonic()
    while True:
        try:
            now = (OUT / "alive").read_bytes()
        except FileNotFoundError:
            end()
        except OSError:
            now = seen
        if now != seen:
            seen, since = now, time.monotonic()
        elif time.monotonic() - since > 90:
            end()
        time.sleep(0.5)


def tell(name, data):
    (OUT / "new.tmp").write_text(json.dumps(data), encoding="utf-8")
    (OUT / "new.tmp").replace(OUT / name)


def serve(make):
    """make(job) writes job["to"] and returns what is known about it."""
    tell("ready.json", {})
    n = 1
    while True:
        f = OUT / f"job-{n}.json"
        if not f.exists():
            time.sleep(0.2)
            continue
        try:
            out = {"ok": True} | (make(json.loads(f.read_text(encoding="utf-8"))) or {})
        except Exception:
            traceback.print_exc()
            out = {"ok": False}
        tell(f"done-{n}.json", out)
        n += 1


threading.Thread(target=watch, daemon=True).start()
