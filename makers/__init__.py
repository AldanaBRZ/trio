"""What Trio Studio can make things with. One small file for each maker, named in the line below.

A maker's file says:
  KEY, NAME   how Trio and the page call it
  MAKES       "picture" or "sound" (media.py checks what comes back; a new kind needs its check there)
  FROM        the field of the shot that describes it: "shot" or "fx"
  RUNS        "plan": in a subscription. "pc": on this computer. "money": paid for each use.
  AI          whose plan it uses, for the limits, or None
  make(job)   makes one, and returns the bytes of the file. It may ask for one thing once, never again.
              A ValueError has a plain sentence for the person. Anything else means: outcome unknown.

A job has: film, shot (their texts, as data), seconds, folder (empty, the only place to write) and
call(prompt, apps=()), which runs the AI once in that folder and returns what its tool reported.

Only makers with RUNS "plan" can be started so far. One for "pc" has to wait in the line of the
experiments if it needs the graphics card, and one for "money" has to show its price first.
"""
from . import chatgpt_picture, chatgpt_sound, gemini_picture

MAKERS = {m.KEY: m for m in (chatgpt_picture, gemini_picture, chatgpt_sound)}
