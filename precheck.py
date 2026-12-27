"""What Trio can see by itself in the work of a round, before an AI spends a check on it.

Files that are missing, code that does not parse, the study's own tests, an entry for the person's approval that is
incomplete or too long, and numbers in it that stand nowhere in the script. No AI is asked. The worker gets the list
and repairs it once, and the auditors read what is left. Nothing here lets work pass: only an audit does that.
The tests are code that an AI wrote, so they run only in the protected area for experiments, without internet and
without the graphics card. `T` is trio.py."""
import ast
import concurrent.futures as cf
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import clean
import paper

EACH, ALL, BESIDE = 240, 420, 3  # seconds for one test file and for all, and how many run at once
WORDS = {"asks": 12, "what": 25, "why": 20, "time": 8, "uses": 20, "touches": 25, "stop": 20}
SHOWN = {"asks": 16, "what": 40, "why": 32, "time": 14, "uses": 32, "touches": 40, "stop": 32}  # more is not shown at all
UNITS = r"(?:replies|answers|questions|requests|calls|prompts|items|situations|conversations)"
NUMBER = re.compile(rf"(?<![\w.,-])(\d{{1,3}}(?:,\d{{3}})+|\d+)(?=[ -](?:\w+[ -]){{0,2}}{UNITS}\b)", re.I)


def copied(entry, read):
    """The lines of the study that decide what a result means, if the entry has them word for word: {"file", "text"} or None."""
    x = entry.get("rule") if isinstance(entry, dict) else None
    f, text = (x.get("file"), x.get("text")) if isinstance(x, dict) else (None, None)
    if not isinstance(f, str) or not isinstance(text, str) or not text.strip() or len(text) > 900 or f.startswith(("/", "-")) or ".." in f:
        return None
    flat = lambda t: " ".join(t.split())
    return {"file": f, "text": text.strip("\n")} if flat(text) in flat(read(f) or "") else None


def form(summary, files, read):
    """What is wrong with the entries for approval, one line each. A script without an entry is allowed: a later round can hand it in."""
    said = summary.get("experiments") if isinstance(summary, dict) else None
    out, rows = [], [x for x in said if isinstance(x, dict)] if isinstance(said, list) else []
    for x in rows:
        f = str(x.get("script") or "")
        if f not in files:
            out.append(f"The entry for {f or 'a script without a name'} names a script that is not in jobs/.")
            continue
        for k, most in WORDS.items():
            n = len(str(x.get(k) or "").split())
            if not n:
                out.append(f"The entry for {f} has nothing in \"{k}\".")
            elif n > SHOWN[k]:
                out.append(f"\"{k}\" in the entry for {f} has {n} words. At most {most} were asked for, and one this long is not shown to the person.")
        if str(x.get("asks") or "").strip() and not str(x["asks"]).strip().endswith("?"):
            out.append(f"\"asks\" in the entry for {f} is not a question. It is the headline that the person reads: one short, plain question.")
        for y in x["outcomes"] if isinstance(x.get("outcomes"), list) else []:
            if len(str(y.get("plain") if isinstance(y, dict) else y).split()) > 22:
                out.append(f"One of the \"outcomes\" in the entry for {f} has more than 22 words. The person reads it as what they will know after the test.")
        if x.get("first_look") and isinstance(x.get("outcomes"), list):
            top = [str(y.get("plain") if isinstance(y, dict) else y) for y in x["outcomes"][:2]]
            if [t[:4].lower() for t in top[:1]] + [t[:3].lower() for t in top[1:]] != ["yes:", "no:"] or any(len(t.split()) < 5 for t in top):
                out.append(f"The first two \"outcomes\" in the entry for {f} must begin with \"Yes: \" and \"No: \" and say in a whole sentence what the person then knows about the question in \"asks\". They are what the person reads before the test.")
        if x.get("role") not in ("check", "pilot", "main"):
            out.append(f"The entry for {f} does not say if it is a check, a pilot or the main run.")
        if not isinstance(x.get("outcomes"), list) or not x["outcomes"]:
            out.append(f"The entry for {f} has no \"outcomes\", so the person cannot see what a result would mean.")
        if not copied(x, read):
            out.append(f"\"rule\" in the entry for {f} is missing, has more than 900 characters, or is not an exact copy of lines in the file that it names.")
    return out


def parses(files, changed):
    """Python files of this round that Python cannot read. Nothing is run for this."""
    out = []
    for f in changed:
        if f.endswith(".py") and f in files:
            try:
                ast.parse(files[f])
            except (SyntaxError, ValueError) as e:
                out.append(f"{f} is not valid Python: {getattr(e, 'msg', e)}, line {getattr(e, 'lineno', '?')}.")
    return out


def missing(files, there, scripts):
    """Files of the study that a script handed in names in its own commands, and that are not there."""
    out = []
    for f in scripts:
        for line in files.get(f, "").splitlines():
            line = line.split("#", 1)[0]
            if "$TRIO_OUT" in line or "TRIO_OUT" in line:
                continue
            for p in re.findall(r"(?<![\w./$}-])((?:src|jobs|tools|tests|data|lib)/[\w./-]+\.\w+)", line):
                if p not in there:
                    out.append(f"{f} uses {p}, which is not in the study.")
    return list(dict.fromkeys(out))


def numbers(summary, files):
    """Counts in an entry that stand nowhere in its script, in the code that it uses, or in the design. It can be a sum
    that is right, so this only asks."""
    out = []
    said = summary.get("experiments") if isinstance(summary, dict) else None
    for x in said if isinstance(said, list) else []:
        if not isinstance(x, dict) or x.get("script") not in files:
            continue
        text = " ".join(files.get(f, "") for f in clean.uses(x["script"], files) | {f for f in files if f.endswith("DESIGN.md")})
        have = {n.replace(",", "").replace("_", "") for n in re.findall(r"\d[\d,_]*", text)}
        for k in ("asks", "what", "why", "uses"):
            for n in dict.fromkeys(m[1].replace(",", "") for m in NUMBER.finditer(str(x.get(k) or ""))):
                if int(n) > 12 and n not in have:
                    out.append(f"\"{k}\" in the entry for {x['script']} says {n}, but that number stands neither in the script and its code nor in DESIGN.md. Correct it, or say in the summary how it comes about.")
    return out


OTHER = "/usr/bin/python3"


def run_tests(T, s, ref, seconds=ALL):
    """The study's own tests at a commit, each file on its own: [{"file", "ok": True, False or None, "says", "s"}].
    None: it took too long here, which says nothing about the work."""
    names = [f for f in s.git("ls-tree", "-r", "--name-only", ref, "--", "tests").splitlines() if re.fullmatch(r"tests/test_\w+\.py", f)]
    if not names or not shutil.which("bwrap"):
        return []
    folder, end = s.copy("trio-check", ref, bare=True), time.time() + seconds
    try:
        t = s.meta / "copies" / "trio-check-run"  # always the same one, so that a cut run leaves nothing that stays
        shutil.rmtree(t, ignore_errors=True)
        t.mkdir()
        env = T.surroundings(t)[0] | {"CUDA_VISIBLE_DEVICES": "", "PYTHONDONTWRITEBYTECODE": "1"}

        def one(f):
            """With the usual Python, and if that fails with the system's own: what an AI used for it is not known, and a
            test that passes with one of them is no fault of the work."""
            got = once(f, "python3")
            if got["ok"] is False and Path(OTHER).exists() and (again := once(f, OTHER))["ok"]:
                return again | {"s": got["s"] + again["s"]}
            return got

        def once(f, python):
            began, n = time.time(), names.index(f)
            left = min(EACH, end - began)
            if left < 5:
                return {"file": f, "ok": None, "says": "", "s": 0}
            mine, out = Path(t) / f"study{n}", Path(t) / f"out{n}"  # a copy of its own, so that none sees what another one wrote
            shutil.copytree(folder, mine)
            out.mkdir(exist_ok=True)
            start = mine / "_trio-test.sh"
            start.write_text(f"exec nice -n 19 {python} -B {f}\n")
            p = subprocess.Popen(T.shielded(start.name, mine, out), cwd=mine, env=env | {"TRIO_OUT": str(out)}, stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, errors="replace", start_new_session=True)
            try:
                said = p.communicate(timeout=left)[0]
                ok = p.returncode == 0
            except subprocess.TimeoutExpired:
                T.end_group(p, T.signal.SIGKILL)
                said, ok = "", None
                p.communicate()
            shutil.rmtree(mine, ignore_errors=True)
            return {"file": f, "ok": ok, "says": "" if ok else said.strip()[-900:], "s": round(time.time() - began)}
        with cf.ThreadPoolExecutor(BESIDE) as pool:
            return list(pool.map(one, names))
    finally:
        shutil.rmtree(folder, ignore_errors=True)
        shutil.rmtree(s.meta / "copies" / "trio-check-run", ignore_errors=True)


LARGE = 150  # changed lines after which one more look at the whole work comes before the person is asked


def size(diff):
    """How many lines a diff takes out or puts in."""
    return sum(1 for x in diff.splitlines() if x[:1] in ("+", "-") and x[:3] not in ("+++", "---"))


def contents(folder):
    """All files of a copy, one line each: path, size, and the first words in it."""
    out = []
    for p in sorted(folder.rglob("*")):
        f = p.relative_to(folder)
        if not p.is_file() or p.is_symlink() or f.parts[0] in ("_trio", ".git"):
            continue
        n, first = p.stat().st_size, ""
        if f.parts[0] == "results" and len(f.parts) > 3:
            continue
        if p.suffix in (".py", ".sh", ".md"):
            with open(p, errors="replace") as h:
                first = next((x for x in (line.strip(" #\"'\n") for line in h.readlines(4000)) if x and not x.startswith("!")), "")
        out.append(f"{f}  {n:,} bytes" + (f"  {first[:110]}" if first else ""))
    return "\n".join(out[:600]) + "\n"


def fitting(rows, about, most):
    """The entries of the library that share the most rare words with this study and step, best first."""
    words = lambda t: set(re.findall(r"[a-z]{5,}", str(t).lower()))
    mine, all_ = words(about), [words(f"{x.get('title')} {x.get('note')}") for x in rows]
    often = {}
    for w in all_:
        for x in w:
            often[x] = often.get(x, 0) + 1
    score = [sum(1 / often[x] ** 0.5 for x in w & mine) / (len(w) + 8) ** 0.5 for w in all_]
    best = sorted((i for i in range(len(rows)) if score[i] > 0), key=lambda i: -score[i])[:most]
    return [rows[i] for i in best]


def look(T, s, base, ref, summary):
    """Everything at once: {"wrong": [lines for the worker], "tests": [...]}. Never raises because of the work."""
    files = clean.code_of(s, ref)
    there = set(s.git("ls-tree", "-r", "--name-only", ref).splitlines())
    changed = s.git("diff", "--name-only", "--diff-filter=AM", base, ref).splitlines()
    scripts = [f for f in changed if re.fullmatch(r"jobs/[^/]+\.sh", f)]
    wrong = form(summary, there, lambda f: s.git("show", f"{ref}:{f}") if f in there else "") + parses(files, changed) + missing(files, there, scripts) + numbers(summary, files)
    wrong += paper.wrong(T, s, s.git("show", f"{ref}:{paper.PAPER}") if paper.PAPER in there else None)
    tests = run_tests(T, s, ref)
    wrong += [f"{x['file']} fails when Trio runs it in the protected area, without internet and graphics card:\n{x['says']}" for x in tests if x["ok"] is False]
    return {"wrong": wrong, "tests": [{"file": x["file"], "result": {True: "passed", False: "failed", None: "too slow here, not judged"}[x["ok"]], "seconds": x["s"]} for x in tests]}
