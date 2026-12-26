"""What Trio Studio can make things with. One small file for each maker, named in the line below.

A maker's file says:
  KEY, NAME   how Trio and the page call it
  MAKES       "picture", "clip", "voice", "sound" or "music" (media.py checks what comes back; a new kind needs its check there)
  FROM        the field of the shot that describes it: "shot", "voice" or "fx"
  RUNS        "plan": in a subscription. "pc": on this computer. "money": paid for each use.
  AI          whose plan it uses, for the limits, or None
  make(job)   makes one, and returns the bytes of the file. It may ask for one thing once, never again.
              A ValueError has a plain sentence for the person. Anything else means: outcome unknown.

A job has: film, shot (their texts, as data), seconds, folder (empty, the only place to write) and
call(prompt, apps=()), which runs the AI once in that folder and returns what its tool reported.

"scene" is a program for Blender that an AI writes (scenes.py). A maker with OF "scene" draws one, in a sealed place.

The other makers with RUNS "pc" are all in pc.py: they wait in the line of the experiments for the graphics
card, and each tool opens once for all shots. One for "money" would have to show its price first, and
there is none yet.
"""
from . import chatgpt_picture, chatgpt_sound, gemini_picture, pc, scenes

MAKERS = {m.KEY: m for m in (chatgpt_picture, gemini_picture, chatgpt_sound, *pc.MAKERS, *scenes.WRITERS, *scenes.DRAWS)}
