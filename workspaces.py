"""Pages behind the same local Trio login. Only code in this registry can add a mode."""
from html import escape
import re
from typing import NamedTuple
import app
import studio
from makers.pc import TOOLS
from studio import Studio


class Workspace(NamedTuple):
    key: str
    label: str
    filename: str
    factory: object = None  # The original Research routes remain in trio.py.

    @property
    def path(self):
        return {"home": "/", "research": "/studies"}.get(self.key, "/" + self.key)


# The first page shows a card for each of the others. A factory's app gives its own with front().
MODES = (
    Workspace("home", "Home", "home.html"),
    Workspace("research", "Research", "page.html"),
    Workspace("studio", "Studio", "studio.html", Studio),
)
FILES = ("trio.py", "jsonl.py", "app.py", "byhand.py", "view.py", "front.py", "clean.py", "later.py", "readers.py", "inwords.py", "idle.py", "sidework.py", "upnext.py", "memory.py", "precheck.py", "paper.py", "workspaces.py", "studio.py", "studio_project.py", "studio_video.py", "loop.py", "film_time.py", "studio_loop.py", "media.py", "draft.py", "hand.py", "switcher.html", "makers/__init__.py", "makers/google.py", "makers/scenes.py", "pc/run_remotion.mjs",
         "children.py", "temporary.py", "credit.py", "credit_book.py", "credit_link.py", "claude_step.py", "lineup.py", "howfar.py", "tables.py", "tables.js",
         "appearance.html", "themes.css", "studio_loop.html", "studio_project.js", "studio_video.js", "studio_loop.js", "studio_loop.css", *app.LANDSCAPES,
         "makers/chatgpt_picture.py", "makers/chatgpt_sound.py", "makers/gemini_picture.py", "makers/pc.py", "pc/base.py",
         *(f"pc/run_{tool}.py" for tool in TOOLS if tool != "remotion"),
         *(mode.filename for mode in MODES))


def pages(root):
    """Build the navigation from trusted constants. Never use a request path as a filename."""
    switcher = (root / "switcher.html").read_text(encoding="utf-8")
    appearance = (root / "appearance.html").read_text(encoding="utf-8")
    appearance = appearance.replace("{{THEMES}}", (root / "themes.css").read_text(encoding="utf-8"))
    result = {}
    for here in MODES:
        links = []
        for mode in MODES:
            if mode.key == "research":
                links.append('<a href="/studies#activity" data-mode="activity">Activity</a>')
            current = ' aria-current="page"' if mode == here else ''
            links.append(f'<a href="{mode.path}" data-mode="{mode.key}"{current}>{escape(mode.label)}</a>')
        nav = switcher.replace("{{LINKS}}", "".join(links)).replace("{{MODE}}", here.key)
        page = (root / here.filename).read_text(encoding="utf-8")
        if here.key in ("home", "research"):
            page = page.replace("<!--TABLES-->", '<script nonce="{{NONCE}}">' + (root / "tables.js").read_text() + '</script>')
        if here.key == "studio":
            page = page.replace("{{VIDEO_JS}}", (root / "studio_video.js").read_text(encoding="utf-8"))
            page = page.replace("{{PROJECT_JS}}", (root / "studio_project.js").read_text(encoding="utf-8"))
            # Keep even the optional file handling out of the default script.
            page = re.sub(r"{{#LOOP}}(.*?){{/LOOP}}", r"\1" if studio.LOOP else "", page, flags=re.S)
            for kind in ("html", "css", "js"):
                part = (root / f"studio_loop.{kind}").read_text(encoding="utf-8") if studio.LOOP else ""
                page = page.replace("{{LOOP_" + kind.upper() + "}}", part)
        if "{{SWITCHER}}" not in page:
            raise ValueError(f"{here.filename} needs a workspace switcher.")
        decorated = app.dress(page).replace("</head>", appearance.replace("{{MODE}}", here.key) + "</head>")
        result[here.path] = decorated.replace("{{SWITCHER}}", nav)
    return result
