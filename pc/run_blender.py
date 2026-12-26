"""Runs inside the sealed place that scene.py opens, in Blender itself. It builds the scene from scene.py,
which an AI wrote, and renders it with fixed settings. What the scene does to these settings does not
count: they are set after it. Everything here can only write in /film."""
import json
from pathlib import Path
import sys
import time
import traceback

import bpy

FILM = Path("/film")
job = json.loads((FILM / "job.json").read_text())


def say(**x):
    (FILM / "now.tmp").write_text(json.dumps(x))
    (FILM / "now.tmp").replace(FILM / "now.json")


def card():
    """The graphics card if Blender finds one that it can use, else the processor."""
    p = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA"):
        try:
            p.compute_device_type = kind
            p.refresh_devices()
        except (TypeError, RuntimeError):
            continue
        if any(d.type == kind for d in p.devices):
            for d in p.devices:
                d.use = d.type == kind
            return "GPU"
    return "CPU"


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    s = bpy.context.scene
    s.render.fps, s.frame_start, s.frame_end = 24, 1, job["frames"]
    s.render.resolution_x, s.render.resolution_y = job["width"], job["height"]
    say(step="Building the scene")
    code = compile((FILM / "scene.py").read_text(), "scene.py", "exec")
    exec(code, {"__name__": "scene", "bpy": bpy, "FRAMES": job["frames"], "WIDTH": job["width"], "HEIGHT": job["height"]})
    s = bpy.context.scene
    if not s.camera:
        s.camera = next((o for o in s.objects if o.type == "CAMERA"), None)
    if not s.camera:
        raise RuntimeError("The scene has no camera.")
    if not any(o.type in ("MESH", "CURVE", "SURFACE", "META", "FONT", "VOLUME", "CURVES", "POINTCLOUD") for o in s.objects):
        raise RuntimeError("The scene shows nothing.")
    r = s.render
    r.engine, r.fps, r.fps_base, r.resolution_percentage = "CYCLES", 24, 1, 100
    r.resolution_x, r.resolution_y, r.use_border, r.use_compositing, r.use_sequencer, r.film_transparent = job["width"], job["height"], False, False, False, False
    s.frame_start, s.frame_end, s.frame_step = 1, job["frames"], 1
    c = s.cycles
    c.device, c.samples, c.use_adaptive_sampling, c.adaptive_threshold, c.use_denoising, c.max_bounces = card(), job["samples"], True, 0.03, True, 6
    c.time_limit, c.denoiser = job["each"], "OPENIMAGEDENOISE"
    c.denoising_use_gpu, c.denoising_input_passes, c.denoising_prefilter = c.device == "GPU", "RGB_ALBEDO_NORMAL", "FAST"
    r.use_persistent_data = True
    if job["clip"]:
        r.image_settings.media_type = "VIDEO"
        r.image_settings.file_format = "FFMPEG"
        r.ffmpeg.format, r.ffmpeg.codec, r.ffmpeg.constant_rate_factor, r.ffmpeg.audio_codec = "MPEG4", "H264", "HIGH", "NONE"
        r.use_file_extension, r.filepath = False, "/film/out.mp4"
    else:
        r.image_settings.media_type = "IMAGE"
        r.image_settings.file_format, r.image_settings.color_mode = "PNG", "RGB"
        r.use_file_extension, r.filepath = False, "/film/out.png"
        s.frame_set(max(1, round(job["frames"] * job["at"])))
    began, done = time.time(), [0]

    def each(*_):
        done[0] += 1
        say(step="Rendering", done=done[0], of=job["frames"] if job["clip"] else 1, each=round((time.time() - began) / done[0], 2), on=c.device)

    bpy.app.handlers.render_post.clear()
    bpy.app.handlers.render_post.append(each)
    say(step="Rendering", done=0, of=job["frames"] if job["clip"] else 1, on=c.device)
    bpy.ops.render.render(animation=job["clip"], write_still=not job["clip"])


try:
    main()
except BaseException as e:
    lines = [f"line {f.lineno}: {f.line or ''}".strip() for f in traceback.extract_tb(e.__traceback__) if f.filename == "scene.py"][-2:]
    if isinstance(e, SyntaxError) and e.filename == "scene.py":
        lines = [f"line {e.lineno}: {e.text or ''}".strip()]
    (FILM / "wrong.json").write_text(json.dumps({"error": f"{type(e).__name__}: {e}"[:600], "at": lines}))
    sys.exit(7)
