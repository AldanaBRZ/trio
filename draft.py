"""A draft film from a finished shot list, made with the programs on this computer only.

steps() says what is missing. What is there already, and still fits its text, is used again: so a
draft that was stopped goes on where it was, and a picture that the person likes stays.
join() puts everything together with FFmpeg.
"""
import json
import re
import subprocess
import media
from children import environment

from makers import MAKERS, pc

SIZE = {"16:9": (1280, 720), "9:16": (720, 1280), "1:1": (960, 960)}
FPS = 24
# Seconds on one computer with a 24 GB card: to open a tool, and for one thing. Trio replaces them with its own times.
TIMES = {"comfyui": 50, "chatterbox": 95, "kokoro": 60, "whisper": 15, "acestep": 165, "picture": 20, "clip": 30, "voice": 5,
         "words": 2, "music": 15, "join": 3, "blender": 3, "blender-picture": 40, "blender-clip": 12, "remotion": 1, "remotion-picture": 20, "remotion-clip": 6}


def languages(film):
    """Which languages a draft can speak, the first one that the film names first."""
    said = film["languages"].lower()
    at = {k: min((i for w in words if (i := said.find(w)) >= 0), default=-1)
          for k, words in (("en", ("english", "inglés", "ingles")), ("es", ("spanish", "español", "espanol")))}
    return sorted((k for k in at if at[k] >= 0), key=at.get) or ["en"]


def latest(media, shot, makes, **like):
    """The newest one that fits its text. One that the person put there by hand fits as it is,
    and a clip that was drawn from a scene, or paid for, is not made again for a new picture."""
    return next((x for x in media if x.get("shot", "") == shot and x["makes"] == makes and x["state"] == "done"
                 and (x.get("hand") or all(x.get(k) == v or k == "of" and (x.get("scene") or x.get("paid")) for k, v in like.items()))), None)


def parts(film, media, lang, move):
    """For each shot what there is now: picture, clip, voice and sound, or None."""
    out = []
    for s in film["cut"]["shots"]:
        id = s.get("id")
        pic = latest(media, id, "picture", text=s["shot"])
        clip = latest(media, id, "clip", text=s["shot"], of=pic and pic["id"])
        out.append({"shot": s, "picture": pic, "clip": clip if clip and (move or clip.get("hand")) else None,
                    "voice": pc.spoken(s["voice"], lang) and latest(media, id, "voice", text=s["voice"], lang=lang),
                    "sound": s["fx"] and latest(media, id, "sound", text=s["fx"])})
    return out


def music(film, media):
    return latest(media, "", "music", text=film["cut"]["music"])


def quiet(text):
    """Whether the music text asks for none."""
    return not text or bool(re.fullmatch(r"(no music|silence|none|sin música|silencio)\W*", text.strip().lower()))


def steps(film, media, lang, move):
    """What is still to be made: (kind, shot, maker). In an order in which each tool opens once."""
    have, out = parts(film, media, lang, move), []
    out += [("picture", p["shot"]["id"], "zimage-picture") for p in have if p["shot"]["shot"] and not p["picture"] and not p["clip"]]
    if move:
        out += [("clip", p["shot"]["id"], "wan-clip") for p in have if p["shot"]["shot"] and not p["clip"]]
    said = [p for p in have if pc.spoken(p["shot"]["voice"], lang)]
    out += [("voice", p["shot"]["id"], "chatterbox-voice" if lang == "en" else "kokoro-voice") for p in said if not p["voice"]]
    out += [("words", p["shot"]["id"], "") for p in said if not (p["voice"] or {}).get("words")]
    if not quiet(film["cut"]["music"]) and not music(film, media):
        out.append(("music", "", "acestep-music"))
    return out


def tool(step):
    return "whisper" if step[0] == "words" else MAKERS[step[2]].TOOL


def cost(kind, seconds, times):
    """A clip and music take as long as their length asks for."""
    return times[kind] * {"clip": min(seconds, 5), "music": max(seconds + 12, 30) / 30}.get(kind, 1)


def estimate(film, todo, times):
    times, long = TIMES | times, {s.get("id"): s["seconds"] for s in film["cut"]["shots"]}
    return round(sum(times[t] for t in {tool(x) for x in todo}) + sum(cost(k, long.get(s, sum(long.values())), times) for k, s, _ in todo)
                 + times["join"] * len(long))


def between(seconds, films):
    """From when to when a draft of that length may take. films: how long earlier ones took, as a part of what was expected."""
    low, high = (min(films) * 0.95, max(films) * 1.1) if films else (0.9, 1.4)
    return [round(seconds * low), round(seconds * high)]


def even(said, most=40):
    """Where to end the lines of one sentence, so that they are about as long as each other and no word stands alone."""
    size = [0]
    for w in said:
        size.append(size[-1] + len(w) + 1)
    goal, best = size[-1] / -(-size[-1] // most), [(0, [])]
    for b in range(1, len(said) + 1):
        best.append(min((best[a][0] + (long - goal) ** 2 + 10000 * (long > most + 1) - 60 * (said[b - 1][-1] == ","), [*best[a][1], b])
                        for a in range(b) for long in [size[b] - size[a]]))
    return best[-1][1]


def lines(text, words, start, end):
    """Subtitles for one voice: short lines of the text as it was written, at the time when they are said."""
    said = text.split()
    if not said:
        return []
    if not words:
        one = (end - start) / len(said)
        words = [["", start + i * one, start + (i + 1) * one] for i in range(len(said))]
    when = lambda i: words[min(len(words) - 1, i * len(words) // len(said))]
    ends, first = [], 0  # after which words a line ends
    for i, w in enumerate(said):
        if i == len(said) - 1 or w[-1] in ".?!:;" and len(" ".join(said[first:i + 1])) > 12:
            ends += [first + n for n in even(said[first:i + 1])]
            first = i + 1
    out = [[when(a)[1], when(b - 1)[2], " ".join(said[a:b])] for a, b in zip([0, *ends], ends)]
    for a, b in zip(out, [*out[1:], [end, 0, ""]]):
        a[1] = max(a[0] + 0.3, min(a[1] + 0.3, b[0]))
    return out


def stamp(t):
    ms = round(t * 1000)
    return f"{ms // 3600000:02}:{ms // 60000 % 60:02}:{ms // 1000 % 60:02},{ms % 1000:03}"


def ffmpeg(args, folder, check, limit=900):
    """FFmpeg works in the film's own temporary folder and gets only names from there."""
    exe = media.ffmpeg()
    if not exe:
        raise ValueError("FFmpeg was not found on this computer, so nothing could be joined.")
    with open(folder / "ffmpeg.txt", "wb") as log:
        p = subprocess.Popen([exe, "-hide_banner", "-nostats", "-y", *args], cwd=folder, env=environment("media"),
                             stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=log)
    try:
        for _ in range(int(limit * 2)):
            try:
                if p.wait(0.5):
                    raise ValueError("FFmpeg could not join the draft.")
                return (folder / "ffmpeg.txt").read_text(errors="replace")
            except subprocess.TimeoutExpired:
                check()
        raise ValueError("FFmpeg took too long, so it was stopped.")
    finally:
        if p.poll() is None:
            try:
                p.stdin.write(b"q")  # it closes its file and ends, also on the Windows side
                p.stdin.close()
                p.wait(10)
            except (OSError, subprocess.TimeoutExpired):
                p.kill()
                p.wait()
        p.stdin.close()


def join(film, media, lang, move, folder, load, check):
    """Joins the draft in this folder. load(entry) gives the bytes of a file. Returns the name of the film,
    and what the person should know about it."""
    w, h = SIZE[film["format"]]
    have, inputs, chains, notes, subs, voices, sounds, at = parts(film, media, lang, move), [], [], [], [], [], [], 0.0

    def add(x, *before):
        name = f"in{len(inputs)}.{x['kind']}"
        (folder / name).write_bytes(load(x))
        inputs.append([*before, "-i", name])
        return len(inputs) - 1
    fit = f"scale={{0}}:{{1}}:force_original_aspect_ratio=increase:flags=lanczos,crop={{0}}:{{1}}"
    for n, p in enumerate(have):
        s, v = p["shot"], p["voice"] or None
        long = float(s["seconds"])
        if v and v["seconds"] + 0.4 > long:
            notes.append(f"Shot {n + 1} is {v['seconds'] + 0.4 - long:.1f} s longer than planned, because its voice needs that.")
            long = v["seconds"] + 0.4
        long = max(1, round(long * FPS)) / FPS
        end = f"setsar=1,format=yuv420p,trim=duration={long:.4f},setpts=PTS-STARTPTS[v{n}]"
        title = film.get("loop") and latest(media, s.get("id"), "moving")
        if p["clip"]:
            i, own = add(p["clip"]), p["clip"].get("own")
            slow = 1 if p["clip"].get("hand") else min(2, max(1, long / p["clip"]["seconds"]))
            if own:
                chains.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={long:.4f},adelay={at * 1000:.0f}:all=1[o{i}]")
                sounds.append(f"[o{i}]")
            chains.append(f"[{i}:v]setpts={slow:.4f}*PTS,fps={FPS},{fit.format(w, h)},tpad=stop_mode=clone:stop_duration={long:.4f},{end}")
        elif p["picture"]:
            i = add(p["picture"], "-loop", "1", "-framerate", str(FPS), "-t", f"{long + 0.2:.4f}")
            chains.append(f"[{i}:v]{fit.format(w * 2, h * 2)},zoompan=z='1+0.08*on/{long * FPS:.0f}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:fps={FPS}:s={w}x{h},{end}")
        else:
            chains.append(f"color=c=0x181a26:s={w}x{h}:r={FPS}:d={long + 0.2:.4f},{end}")
            if film.get("loop") and not title:
                subs.append([at, at + long, f"Shot {n + 1}"])
                notes.append(f"Shot {n + 1} has a title card.")
            elif not title:
                notes.append(f"Shot {n + 1} has no picture yet, so it is dark.")
        if title:
            # Remotion outputs an opaque clip. Inset it over the picture,
            # or give it the whole frame when there is no other image.
            i = add(title)
            scale = 2 if p["clip"] or p["picture"] else 1
            base = chains.pop().removesuffix(f"[v{n}]")
            chains.append(base + f"[base{n}];[{i}:v]setpts=PTS-STARTPTS,fps={FPS},{fit.format(w//scale, h//scale)},"
                          f"setsar=1[title{n}];[base{n}][title{n}]overlay=x=(W-w)/2:y=0:eof_action=repeat[v{n}]")
        if v:
            i, late = add(v), at + 0.2
            chains.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={late * 1000:.0f}:all=1[a{i}]")
            voices.append(f"[a{i}]")
            subs += [[late + a, late + b, t] for a, b, t in lines(pc.spoken(s["voice"], lang), v.get("words"), 0, v["seconds"])]
        elif pc.spoken(s["voice"], lang):
            notes.append(f"Shot {n + 1} has no voice yet.")
        if p["sound"]:
            i = add(p["sound"])
            chains.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={long:.4f},volume=-6dB,adelay={at * 1000:.0f}:all=1[a{i}]")
            sounds.append(f"[a{i}]")
        at += long
    mix = chains[:]
    chains = [c for c in chains if re.search(r"\[v\d+\]$", c)]
    mix = [c for c in mix if c not in chains]
    concat = "".join(f"[v{n}]" for n in range(len(have))) + f"concat=n={len(have)}:v=1:a=0[film]"
    if film.get("loop") and film.get("silent_draft"):
        check()
        (folder / "film.txt").write_text(";\n".join([*chains, concat]), encoding="utf-8")
        ffmpeg([*(x for row in inputs for x in row), "-filter_complex_script", "film.txt",
                "-map", "[film]", "-an", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                "-map_metadata", "-1", "-movflags", "+faststart", "film.mp4"], folder, check)
        return "film.mp4", ["The full cut failed. This draft has pictures only."]
    silent = f"anullsrc=r=48000:cl=stereo:d={at:.4f}"
    mix.append(f"{silent}[z0];[z0]{''.join(voices)}amix=inputs={len(voices) + 1}:normalize=0:duration=first,asplit[voice][key]")
    beds = "".join(sounds)
    if m := None if quiet(film["cut"]["music"]) else music(film, media):
        i = add(m, "-stream_loop", "-1")
        mix.append(f"[{i}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={at:.4f},volume=-4dB,afade=t=in:d=0.3[m0];"
                   "[m0][key]sidechaincompress=threshold=0.02:ratio=6:attack=80:release=500[m1]")
        beds += "[m1]"
    else:
        mix.append("[key]anullsink")
        if not quiet(film["cut"]["music"]):
            notes.append("The music is missing.")
    mix.append(f"[voice]{beds}amix=inputs={1 + beds.count('[')}:normalize=0:duration=first,afade=t=out:st={max(0, at - 0.6):.3f}:d=0.6[all]")
    every = [x for i in inputs for x in i]
    check()
    (folder / "mix.txt").write_text(";\n".join(mix), encoding="utf-8")
    # Older FFmpeg versions also understand the script option.
    script = "-filter_complex_script" if film.get("loop") else "-/filter_complex"
    ffmpeg([*every, script, "mix.txt", "-map", "[all]", "-t", f"{at:.4f}", "-c:a", "pcm_f32le", "mix.wav"], folder, check)
    said = ffmpeg(["-i", "mix.wav", "-af", "loudnorm=print_format=json", "-f", "null", "-"], folder, check)
    now = float(json.loads(re.findall(r"\{[^{}]*\}", said)[-1])["input_i"])
    more = max(-30, min(30, -14 - now)) if now > -70 else 0
    chains.append(concat)
    if subs:
        if film.get("loop"):
            # Keep subtitle text literal, including markup and ASS overrides.
            safe = str.maketrans({"<": "‹", ">": "›", "{": "｛", "}": "｝", "\\": "＼"})
            subs = [[a, b, t.translate(safe)] for a, b, t in subs]
        (folder / "words.srt").write_text("\n".join(f"{n + 1}\n{stamp(a)} --> {stamp(b)}\n{t}\n" for n, (a, b, t) in enumerate(subs)), encoding="utf-8")
        # libass counts in a picture of 288 lines
        chains.append(f"[film]subtitles=words.srt:force_style='FontName=Arial,FontSize={11 if h > w else 17},Outline=1,Shadow=0,MarginV={40 if h > w else 22}'[out]")
    else:
        chains.append("[film]null[out]")
    (folder / "film.txt").write_text(";\n".join(chains), encoding="utf-8")
    ffmpeg([*every, "-i", "mix.wav", script, "film.txt", "-map", "[out]", "-map", f"{len(inputs)}:a", "-af",
            f"volume={more:.2f}dB,alimiter=limit=0.8:level=false", "-t", f"{at:.4f}", "-r", str(FPS), "-c:v", "libx264", "-preset", "medium",
            "-crf", "19", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-map_metadata", "-1",
            "-movflags", "+faststart", "film.mp4"], folder, check)
    planned = sum(s["shot"]["seconds"] for s in have)
    if at > planned + 0.05:
        notes.insert(0, f"The draft is {at:.0f} s long instead of {planned} s.")
    return "film.mp4", notes
