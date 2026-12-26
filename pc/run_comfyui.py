"""Stills with Z-Image and moving clips with Wan 2.2, in a ComfyUI of our own that only this computer reaches.
One that is open already is left alone: ours gets another door."""
import json
import socket
import subprocess
import sys
import time
import urllib.request

from base import OUT, PLACE, end, kids, serve

with socket.socket() as s:
    s.bind(("127.0.0.1", 0))
    PORT = s.getsockname()[1]
for d in ("in", "out", "temp", "user"):
    (OUT / d).mkdir(exist_ok=True)
server = subprocess.Popen(
    [sys.executable, "-B", "main.py", "--listen", "127.0.0.1", "--port", str(PORT), "--disable-auto-launch",
     "--disable-all-custom-nodes", "--offline", "--output-directory", str(OUT / "out"), "--input-directory", str(OUT / "in"),
     "--temp-directory", str(OUT / "temp"), "--user-directory", str(OUT / "user"), "--database-url", "sqlite:///:memory:"],
    cwd=PLACE, stdin=subprocess.DEVNULL)
kids.append(server)


def call(path, data=None):
    q = urllib.request.Request(f"http://127.0.0.1:{PORT}{path}", json.dumps(data).encode() if data else None, {"Content-Type": "application/json"})
    with urllib.request.urlopen(q, timeout=30) as r:
        return json.loads(r.read())


def node(kind, **inputs):
    return {"class_type": kind, "inputs": inputs}


def still(job):
    return {"1": node("UNETLoader", unet_name="z_image_turbo_bf16.safetensors", weight_dtype="default"),
            "2": node("CLIPLoader", clip_name="qwen_3_4b.safetensors", type="lumina2", device="default"),
            "3": node("VAELoader", vae_name="ae.safetensors"),
            "4": node("ModelSamplingAuraFlow", model=["1", 0], shift=3),
            "5": node("CLIPTextEncode", clip=["2", 0], text=job["text"]),
            "6": node("ConditioningZeroOut", conditioning=["5", 0]),
            "7": node("EmptySD3LatentImage", width=job["width"], height=job["height"], batch_size=1),
            "8": node("KSampler", model=["4", 0], positive=["5", 0], negative=["6", 0], latent_image=["7", 0], seed=job["seed"], steps=8,
                      cfg=1, sampler_name="res_multistep", scheduler="simple", denoise=1),
            "9": node("VAEDecode", samples=["8", 0], vae=["3", 0]),
            "10": node("SaveImage", images=["9", 0], filename_prefix="still")}


def clip(job):
    (OUT / job["from"]).replace(OUT / "in" / job["from"])
    return {"1": node("UNETLoader", unet_name="wan2.2_ti2v_5B_fp16.safetensors", weight_dtype="default"),
            "2": node("CLIPLoader", clip_name="umt5_xxl_fp8_e4m3fn_scaled.safetensors", type="wan", device="default"),
            "3": node("VAELoader", vae_name="wan2.2_vae.safetensors"),
            "4": node("ModelSamplingSD3", model=["1", 0], shift=8),
            "5": node("CLIPTextEncode", clip=["2", 0], text=job["text"]),
            "6": node("CLIPTextEncode", clip=["2", 0], text="blurry, low quality, distorted, static, text, watermark"),
            "7": node("LoadImage", image=job["from"]),
            "8": node("Wan22ImageToVideoLatent", vae=["3", 0], width=job["width"], height=job["height"], length=job["frames"], batch_size=1,
                      start_image=["7", 0]),
            "9": node("KSampler", model=["4", 0], positive=["5", 0], negative=["6", 0], latent_image=["8", 0], seed=job["seed"], steps=15,
                      cfg=5, sampler_name="uni_pc", scheduler="simple", denoise=1),
            "10": node("VAEDecode", samples=["9", 0], vae=["3", 0]),
            "11": node("CreateVideo", images=["10", 0], fps=24),
            "12": node("SaveVideo", video=["11", 0], filename_prefix="clip", format="auto", codec="auto")}


def make(job):
    run = call("/prompt", {"prompt": (clip if "frames" in job else still)(job), "client_id": "trio"})["prompt_id"]
    while run not in (got := call("/history/" + run)):
        if server.poll() is not None:
            end(1)
        time.sleep(0.5)
    if got[run]["status"]["status_str"] != "success":
        raise RuntimeError(json.dumps(got[run]["status"])[-800:])
    x = next(x for n in got[run]["outputs"].values() for k in ("images", "videos", "gifs") for x in n.get(k, []))
    (OUT / "out" / x.get("subfolder", "") / x["filename"]).replace(OUT / job["to"])


while True:
    try:
        call("/system_stats")
        break
    except OSError:
        if server.poll() is not None:
            end(1)
        time.sleep(1)
serve(make)
