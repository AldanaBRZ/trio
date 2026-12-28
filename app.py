"""What makes Trio look like an app of its own: icon, name, window, start picture and shortcuts."""
import base64
import json
import re
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
FILES = ("trio-192.png", "trio-512.png", "trio-512-full.png")
LANDSCAPES = ("icons/observatory.webp", "icons/journal.webp")
RINGS = '<circle cx="17" cy="11" r="9" fill="#e76624"/><circle cx="11" cy="21" r="9" fill="#00a888"/><circle cx="23" cy="21" r="9" fill="#338ced"/>'
MANIFEST = {"id": "/", "name": "Trio", "short_name": "Trio", "description": "Three AIs work on your studies and films, on this PC.",
            "start_url": "/", "scope": "/", "display": "standalone", "background_color": "#181b28", "theme_color": "#181b28",
            "launch_handler": {"client_mode": "focus-existing"},
            "icons": [{"src": f"/icons/{f}", "sizes": "192x192" if "192" in f else "512x512", "type": "image/png",
                       "purpose": "maskable" if "full" in f else "any"} for f in FILES]}
HEAD = ('<link rel="icon" id="tabicon" href="/icon.svg" type="image/svg+xml"><link rel="manifest" href="/trio.webmanifest">'
        '<meta name="theme-color" media="(prefers-color-scheme:light)" content="#f1f3f9">'
        '<meta name="theme-color" media="(prefers-color-scheme:dark)" content="#181b28">')
# The start picture lies above the page until the first data is drawn, and never longer than 5 seconds.
START = """<style nonce="{{NONCE}}">
#start{position:fixed;inset:0;z-index:99;display:grid;place-content:center;justify-items:center;gap:14px;background:var(--bg);transition:opacity .25s}
#start.gone{opacity:0;pointer-events:none}#start b{font:650 26px/1 "Segoe UI Variable Display","Segoe UI",system-ui,sans-serif;letter-spacing:-.02em;color:var(--ink)}
#start svg{width:84px;height:80px}#start circle{animation:start 1.2s ease-in-out infinite alternate}#start circle:nth-child(2){animation-delay:.2s}#start circle:nth-child(3){animation-delay:.4s}
@keyframes start{from{opacity:.55}to{opacity:1}}@media(prefers-reduced-motion:reduce){#start circle{animation:none}#start{transition:none}}
</style><div id="start" aria-hidden="true"><svg viewBox="0 0 34 32">""" + RINGS + """</svg><b>Trio</b></div>
<script nonce="{{NONCE}}">
// Every page tells here what it shows and how many things need the person: for the title, the icon and the taskbar.
const trioTitle = (() => {
  const gone = () => { const s = document.getElementById("start"); if (s) { s.classList.add("gone"); setTimeout(() => s.remove(), 300); } };
  setTimeout(gone, 5000); let was = 0;
  return (what, needs = 0) => {
    const t = (needs ? `(${needs}) ` : "") + "Trio" + (what ? ": " + what : ""); if (document.title !== t) document.title = t;
    if (needs !== was) { was = needs; document.getElementById("tabicon").href = "/icon.svg" + (needs ? "?n=" + needs : "");
      const said = navigator.setAppBadge && (needs ? navigator.setAppBadge(needs) : navigator.clearAppBadge()); if (said) said.catch(() => {}); }
    gone();
  };
})();
</script>"""


class EditConflict(ValueError):
    """Return the saved value so the person can compare it with their draft."""
    def __init__(self, message, current):
        super().__init__(message)
        self.current = current


def dress(page):
    """A page with Trio's icon, manifest and start picture."""
    if page.count("</head>") != 1 or not re.search(r"<body[^>]*>", page):
        raise ValueError("A page needs a head and a body.")
    page = page.replace("</head>", HEAD + "</head>")
    return re.sub(r"<body[^>]*>", lambda m: m[0] + START, page, count=1)


def icon(n=0):
    """The logo on a dark tile, which stays readable on light and dark tabs. n: how many things need the person."""
    n = min(max(n, 0), 10)
    mark = (f'<circle cx="24" cy="24" r="9.500" fill="#fff"/><circle cx="24" cy="24" r="8.500" fill="#c23a77"/><text x="24" y="28.300" fill="#fff" '
            f'font-family="Segoe UI,Arial,sans-serif" font-weight="700" font-size="{12 if n < 10 else 9.5}" text-anchor="middle">{n if n < 10 else "9+"}</text>') if n else ""
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 34 34"><rect width="34" height="34" rx="7.500" fill="#1f2138"/>'
            '<g transform="translate(0 1)" style="isolation:isolate"><g style="mix-blend-mode:screen">' + RINGS.replace("/>", ' style="mix-blend-mode:screen"/>')
            + f"</g></g>{mark}</svg>")


def public(path, query):
    """The pictures and the name of the app. They hold nothing private, so they need no key. None if it is not one of them."""
    if path == "/icon.svg":
        n = query.get("n", "0")
        return icon(int(n) if re.fullmatch(r"\d{1,3}", n) else 0), "image/svg+xml"
    if path == "/trio.webmanifest":
        return json.dumps(MANIFEST), "application/manifest+json"
    if path == "/favicon.ico":
        return (HERE / "icons/trio.ico").read_bytes(), "image/x-icon"
    if path in ("/" + name for name in LANDSCAPES):
        return (HERE / path[1:]).read_bytes(), "image/webp"
    if path.removeprefix("/icons/") in FILES and path.startswith("/icons/"):
        return (HERE / path[1:]).read_bytes(), "image/png"
    return None


def message(title, text):
    """A page of its own for a link that no longer works."""
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Trio</title><meta name="viewport" content="width=device-width">'
            '<link rel="icon" href="/icon.svg" type="image/svg+xml"><style nonce="{{NONCE}}">:root{color-scheme:light dark}body{margin:0;min-height:100vh;display:grid;'
            'place-content:center;justify-items:center;gap:12px;padding:24px;text-align:center;font:16px/1.5 "Segoe UI",system-ui,sans-serif;background:#f1f3f9;color:#1f2138}'
            'h1{font-size:22px;margin:0}p{margin:0;max-width:34em}svg{width:84px}@media(prefers-color-scheme:dark){body{background:#181b28;color:#eceef8}}</style></head>'
            f'<body><svg viewBox="0 0 34 32" aria-hidden="true">{RINGS}</svg><h1>{title}</h1><p>{text}</p></body></html>')


def powershell(script, wait=20):
    """Run a script on the Windows side and return what it prints, or "" if that does not work."""
    exe = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    code = base64.b64encode(("$ProgressPreference='SilentlyContinue';" + script).encode("utf-16-le")).decode()
    try:
        return subprocess.run([exe, "-NoProfile", "-NonInteractive", "-EncodedCommand", code], cwd="/mnt/c", stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, errors="replace", timeout=wait).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""


FRONT = r"""
Add-Type -TypeDefinition @'
using System; using System.Text; using System.Runtime.InteropServices;
public static class W { delegate bool P(IntPtr h, IntPtr l);
[DllImport("user32.dll")] static extern bool EnumWindows(P p, IntPtr l); [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr h);
[DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr h, StringBuilder s, int n);
[DllImport("user32.dll", CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr h, StringBuilder s, int n);
[DllImport("user32.dll")] static extern bool IsIconic(IntPtr h); [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr h, int n);
[DllImport("user32.dll")] static extern bool SetForegroundWindow(IntPtr h); [DllImport("user32.dll")] static extern void SwitchToThisWindow(IntPtr h, bool a);
public static bool Go() { IntPtr f = IntPtr.Zero; EnumWindows((h, l) => { var c = new StringBuilder(80); var t = new StringBuilder(300); GetClassName(h, c, 80); GetWindowText(h, t, 300);
if (IsWindowVisible(h) && c.ToString().StartsWith("Chrome_WidgetWin") && System.Text.RegularExpressions.Regex.IsMatch(t.ToString(), @"^(\(\d+\) )?Trio(: .*)?( - Google Chrome)?$")) { f = h; return false; } return true; }, IntPtr.Zero);
if (f == IntPtr.Zero) return false; if (IsIconic(f)) ShowWindow(f, 9); if (!SetForegroundWindow(f)) SwitchToThisWindow(f, true); return true; } }
'@
[W]::Go()"""


def to_front():
    """Bring Trio's window to the front. False if there is none, for example because its tab lies behind another."""
    return powershell(FRONT) == "True"


def quoted(text):
    return "'" + str(text).replace("'", "''") + "'"


def shortcuts(target, arguments, icon_file):
    """Trio on the desktop and in the Start menu. Returns the lines that say what was written. Its icon, and a
    shortcut of that name that was there, are kept in the folder "trio" in Documents."""
    return powershell(f"""$ErrorActionPreference='Stop'; $sh=New-Object -ComObject WScript.Shell
$d=Join-Path ([Environment]::GetFolderPath('MyDocuments')) 'trio'; $null=New-Item -ItemType Directory -Force $d
$i=Join-Path $d 'trio.ico'; Copy-Item {quoted(icon_file)} $i -Force; "wrote $i"
foreach($n in 'Desktop','Programs'){{ $p=Join-Path ([Environment]::GetFolderPath($n)) 'Trio.lnk'
if(Test-Path $p){{ $o=Join-Path $d ("Trio-before-"+$n+"-"+(Get-Date -Format yyyyMMdd-HHmmss)+".lnk"); Copy-Item $p $o; "kept $o" }}
$l=$sh.CreateShortcut($p); $l.TargetPath={quoted(target)}; $l.Arguments={quoted(arguments)}; $l.IconLocation=($i+',0')
$l.WindowStyle=7; $l.Description='Trio'; $l.Save(); "wrote $p" }}""")
