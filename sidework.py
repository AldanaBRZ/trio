"""Work beside the rounds: trials, checks, repairs, downloads, installs. Each piece has one entry that says what
it is, who does it and until when. `trio.py beside` writes the entry, runs the command and closes the entry, so
nobody has to remember it. A held lock proves that the work goes on, so an entry cannot stay on "running"."""
import contextlib, fcntl, heapq, json, os, re, signal, socket, stat, subprocess, sys, time
from pathlib import Path
from children import ALLOW, environment

WHO = {"claude": "Claude", "gpt": "GPT", "gemini": "Gemini", "card": "The graphics card", "pc": "This PC", "download": "A download", "studio": "Studio"}
WHERE = {"trio": "Trio itself", "studio": "Studio"}
MARK = "TRIO_STEP"  # run_cli puts it into the environment of every AI it starts
ENTRY = "TRIO_BESIDE"  # the entry that a command belongs to
STATES = ("running", "done", "failed", "stopped")
KEPT = 200  # finished entries that the pages read
LARGEST = 400_000  # bytes of a result that the page shows
TEXT = (".md", ".txt", ".json", ".jsonl", ".csv", ".log")


# Starts the command and holds the lock together with the runner. Whatever the command leaves running, also in a
# session of its own, becomes a child of this program, which ends only after the last of them. When the runner asks
# for a stop or is gone, it ends them all, except a command that must not be cut off, such as an install.
KEEPER = """import ctypes, os, select, signal, subprocess, sys, time
link, whole, stop, cmd = int(sys.argv[1]), sys.argv[2] == "whole", sys.argv[3], sys.argv[4:]
ctypes.CDLL(None).prctl(36, 1, 0, 0, 0)  # PR_SET_CHILD_SUBREAPER

def below():
    parents = {}
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            with open(f"/proc/{pid}/stat", "rb") as f:  # a name can be cut off within a letter
                parents[int(pid)] = int(f.read().rpartition(b")")[2].split()[1])
        except (OSError, IndexError):
            pass
    found, new = set(), {os.getpid()}
    while new:
        new = {p for p, up in parents.items() if up in new} - found
        found |= new
    return found

def tell(sig):
    for pid in below():
        try:
            os.kill(pid, sig)
        except ProcessLookupError:
            pass

def wish():
    return not whole and bool(os.path.exists(stop) or select.select([link], [], [], 0)[0])

def agree():
    try:
        os.write(link, b"stopped")
    except OSError:
        pass  # the runner is gone

if wish():
    agree()
    sys.exit(130)
try:
    first = subprocess.Popen(cmd, start_new_session=True)
except OSError as e:
    sys.exit(str(e))
code, end = 1, None
while True:
    try:
        pid, how = os.waitpid(-1, os.WNOHANG)
    except ChildProcessError:
        break
    if pid:
        if pid == first.pid:
            first.returncode = code = os.waitstatus_to_exitcode(how)
        continue
    if not end and wish():
        agree()
        tell(signal.SIGTERM)
        end = time.time() + 10
    if end and time.time() > end:
        tell(signal.SIGKILL)
    time.sleep(.1)
sys.exit(code if code >= 0 else 128 - code)
"""


def folder(T):
    d = (T.home() / "beside").resolve()
    d.mkdir(exist_ok=True)
    return d


def one_line(text, most=200):
    text = " ".join(str(text or "").split())
    return text if len(text) <= most else text[:most - 1].rstrip() + "…"


def place(T, where):
    """Trio itself, Studio, or a study by its name, id or folder."""
    if where in WHERE:
        return where
    for x in T.studies():
        if where in (x["name"], T.study_id(x["path"]), x["path"]) or str(Path(where).expanduser().resolve()) == x["path"]:
            return x["path"]
    raise ValueError(f"Trio knows no study called {where}. Use its name, or trio, or studio.")


@contextlib.contextmanager
def regular(f, named=True):
    """An ordinary file, opened for reading. Never a pipe, which could wait for ever, and never a link: a file that
    an entry names must still be at that place."""
    fd = os.open(f, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode) or named and os.readlink(f"/proc/self/fd/{fd}") != str(f):
            raise OSError("This is not the file that the entry names.")
        with os.fdopen(fd, "rb", closefd=False) as x:
            yield x
    finally:
        os.close(fd)


def held(f):
    """Whether a running program holds this lock."""
    try:
        with regular(f, named=False) as x:
            fcntl.flock(x, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        pass
    return False


def full(f):
    return Path(f).expanduser().resolve() if f else None


def read(f):
    try:
        with regular(f, named=False) as x:
            x = json.loads(x.read())
    except (OSError, ValueError):
        return None
    ok = isinstance(x, dict) and x.get("state") in STATES and isinstance(x.get("began"), (int, float)) and isinstance(x.get("what"), str)
    return x if ok and isinstance(x.get("who"), list) and isinstance(x.get("where"), str) else None


def valid(id):
    if not re.fullmatch(r"[0-9]+-[0-9]+", str(id)):
        raise ValueError("There is no such entry.")
    return id


def change(T, id, new):
    """The runner and the command that it runs can both write, so one waits for the other. `new` gets the entry as it
    is then."""
    d = folder(T) if valid(id) else None
    with open(d / "write.lock", "a") as x:
        fcntl.flock(x, fcntl.LOCK_EX)
        old = read(d / f"{id}.json")
        if not old:
            raise ValueError("There is no such entry.")
        T.write_json(d / f"{id}.json", old | new(old))


def lines(f):
    try:
        with regular(f) as x:
            return sum(1 for line in x if line.strip())
    except OSError:
        return 0


def first_words(f):
    try:
        with regular(f) as x:
            return one_line(x.read(4000).decode("utf-8", "replace"))
    except (OSError, TypeError):
        return ""


def surroundings(who, id):
    """Keys and tokens of the terminal stay out. An AI gets what Trio gives it in a round."""
    env = environment("beside")
    for w in who:
        if w in ALLOW:
            env |= environment(w)
    return env | {k: os.environ[k] for k in ("TRIO_HOME",) if k in os.environ} | {ENTRY: id}


def run(T, where, what, who, minutes, cmd, total=0, unit="", count=None, result=None, file=None, whole=False, entry=None, now=None, short=""):
    """Write the entry, run the command, close the entry. Returns the command's exit code."""
    where, what = place(T, where), one_line(what)
    who = list(dict.fromkeys(w.strip() for w in who.split(",")))
    if not what or not cmd or not all(w in WHO for w in who) or not 0 < minutes <= 24 * 60:
        raise ValueError("Say what it is, who does it (" + ", ".join(WHO) + "), how many minutes it takes, and the command after --.")
    if now:
        active = list(dict.fromkeys(w.strip() for w in str(now).split(",") if w.strip()))
        if not active or not all(w in who for w in active):
            raise ValueError("Choose --now from --who (" + ", ".join(who) + ").")
    else:
        active = list(who)
    short = " ".join(str(short or "").split())
    if len(short) > 60:
        raise ValueError("The short form may have at most 60 characters.")
    count, result, file = full(count), full(result), full(file)
    d, now = folder(T), time.time()
    id = f"{time.time_ns()}-{os.getpid()}"
    stopped, asked = [], d / f"{id}.stop"
    mine, its = socket.socketpair()

    def wish(*_):
        if not whole and not stopped:
            stopped.append(1)
            with contextlib.suppress(OSError):
                os.write(mine.fileno(), b"stop")
    old = {s: signal.signal(s, wish) for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT)}
    p, code, cut, far, looked = None, 130, True, 0, 0
    try:
        with open(d / f"{id}.lock", "w") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if entry is not None:
                T.lineup.bind(T, entry, where, who, id)
            by = os.environ.get(MARK) or "person"
            T.write_json(d / f"{id}.json", {"id": id, "where": where, "what": what, "who": who, "now": active, "doing": "", "short": short, "began": now, "until": now + minutes * 60,
                                             "by": by if by in ("person", *WHO) else "unknown",
                                             "total": max(0, total), "done": 0, "unit": one_line(unit, 30), "state": "running", "pid": os.getpid(),
                                             "ended": None, "result": "", "whole": whole, "file": str(file or "")})
            if not stopped:
                p = subprocess.Popen([sys.executable, "-I", "-c", KEEPER, str(its.fileno()), "whole" if whole else "", str(asked), *map(str, cmd)],
                                     env=surroundings(who, id), pass_fds=[its.fileno(), lock.fileno()], start_new_session=True)
                its.close()
                while p.poll() is None:
                    if count and time.time() - looked > 5:
                        looked = time.time()
                        if (n := lines(count)) != far:
                            far = n
                            with contextlib.suppress(OSError, ValueError):
                                change(T, id, lambda _: {"done": n})
                    time.sleep(.2)
                code = p.returncode
                try:
                    cut = bool(os.read(mine.fileno(), 9))  # only the keeper knows whether the wish came in time
                except OSError:
                    cut = False
            said, far = first_words(result), {"done": lines(count)} if count else {}
            state = "stopped" if cut else "failed" if code else "done"
            said = said or {"stopped": "Stopped before the end.", "failed": "Ended with an error.", "done": "Finished."}[state]
            change(T, id, lambda x: far | {"state": state, "ended": time.time(), "result": x.get("result") or said})
    finally:
        mine.close()  # the keeper takes this for a stop
        its.close()
        if p:
            p.wait()
        for s, h in old.items():
            signal.signal(s, h)
        (d / f"{id}.lock").unlink(missing_ok=True)
        asked.unlink(missing_ok=True)
    return 130 if cut else code


def note(T, id, text, file=None):
    """The result in one sentence. The command can say it while it runs, or somebody can add it afterwards."""
    change(T, id or os.environ.get(ENTRY, ""), lambda _: {"result": one_line(text)} | ({"file": str(full(file))} if file else {}))


def step(T, who, text, id=""):
    """Say who works right now and what they do, for the running command's own entry."""
    text = one_line(text)
    if not text:
        raise ValueError("Say what it does now.")
    active = list(dict.fromkeys(w.strip() for w in str(who or "").split(",") if w.strip()))
    if not active:
        raise ValueError("Say who works now.")

    def update(old):
        if old["state"] != "running":
            raise ValueError("That work is not running any more.")
        if not all(w in old["who"] for w in active):
            raise ValueError("Choose who works now from this entry's workers (" + ", ".join(old["who"]) + ").")
        return {"now": active, "doing": text}

    change(T, id or os.environ.get(ENTRY, ""), update)


def stop(T, id):
    """Only asks. The runner ends its own command, so no other program can be hit."""
    e = one(T, id)
    if not e or e["state"] != "running":
        raise ValueError("That work is not running any more.")
    if e.get("whole"):
        raise ValueError("This must run to its end, or it leaves things half done.")
    (folder(T) / f"{id}.stop").touch()


def one(T, id):
    """One entry. Work whose program is gone broke off, whatever its entry says."""
    return _one(T.home() / "beside", valid(id))


def _one(d, id):
    f = d / f"{id}.json"
    works = held(f.with_suffix(".lock"))
    x = read(f)  # after the look at the lock: the runner writes the end before it lets go
    if not x:
        return None
    if x["state"] == "running" and not works:
        with contextlib.suppress(OSError):
            x["ended"] = f.stat().st_mtime
        x |= {"state": "failed", "result": x.get("result") or "Broke off. Its program is gone."}
    return x | {"id": id}


def entries(T, *, history=True):
    """Newest first: all that run, plus recent history, no history, or 'all' for per-study results."""
    d, age = T.home() / "beside", lambda id: (len(id.partition("-")[0]), id)
    if not d.is_dir():
        return []
    names = [m.groups() for x in os.scandir(d) if (m := re.fullmatch(r"([0-9]+-[0-9]+)\.(json|lock)", x.name))]
    ids = {id for id, kind in names if kind == "lock" and held(d / f"{id}.lock")}
    if history:
        past = (id for id, kind in names if kind == "json" and id not in ids)
        ids.update(past if history == "all" else heapq.nlargest(KEPT, past, key=age))
    return [x for id in sorted(ids, key=age, reverse=True) if (x := _one(d, id))]


def shown(x, now=None):
    """What a page gets. The place of the result stays here: the page asks for it by the entry's id."""
    now, total, done = now or time.time(), x.get("total") or 0, x.get("done") or 0
    who = [w for w in x["who"] if w in WHO]
    active = [w for w in (x.get("now") if isinstance(x.get("now"), list) and x.get("now") else who) if w in who] or who
    short = x.get("short") if isinstance(x.get("short"), str) and 0 < len(x["short"].strip()) <= 60 else ""
    return {"id": x["id"], "what": x["what"], "short": " ".join(short.split()) if short else "", "who": who, "now": active,
            "doing": x.get("doing") if isinstance(x.get("doing"), str) else "", "names": " and ".join(WHO[w] for w in who),
            "began": x["began"], "until": x.get("until"), "late": x["state"] == "running" and (x.get("until") or 0) < now,
            "total": total, "done": min(done, total) if total else done, "unit": x.get("unit") or "",
            "whole": x.get("whole") is True, "state": x["state"], "ended": x.get("ended"), "result": x.get("result") or "",
            "file": Path(x["file"]).name if x.get("file") and Path(x["file"]).suffix in TEXT and Path(x["file"]).is_file() and not Path(x["file"]).is_symlink() else ""}


def text(T, id):
    """The result of one entry, as plain text. Only a file that an entry names can be read."""
    x = one(T, id)
    if not x or not shown(x)["file"]:
        raise ValueError("This work left no text to show.")
    try:
        with regular(x["file"]) as f:
            b = f.read(LARGEST + 1)
    except OSError:
        raise ValueError("This work left no text to show.") from None
    return {"name": Path(x["file"]).name, "what": x["what"], "text": b[:LARGEST].decode("utf-8", "replace") + ("\n\n(The rest is not shown here.)" if len(b) > LARGEST else "")}


def view(T, ids):
    """For the pages: what runs and what has ended, by study, and what runs without an entry."""
    out = {"live": [], "past": [], "unknown": unknown(T)}
    for x in entries(T):
        home = {"at": ids[x["where"]][0], "name": ids[x["where"]][1]} if x["where"] in ids else {"at": "", "name": WHERE.get(x["where"], "A study that is not in the list")}
        out["live" if x["state"] == "running" else "past"].append(shown(x) | home | {"key": x["where"] if x["where"] in WHERE else home["at"]})
    out["unknown"] = unaccounted(out["unknown"], out["live"])
    out["live"].sort(key=lambda x: x["until"] or 0)
    return out


def says(x):
    """One line for a small row."""
    far = f" · {x['done']} of {x['total']} {x['unit']}".rstrip() if x["total"] else ""
    return x["what"] + far


def head(look, live):
    """A study's page never says "Nothing planned" while such work runs for it."""
    story = look.get("story") or {}
    if live and story.get("now") == "Nothing planned":
        look = look | {"story": story | {"now": "Working beside the rounds"}}
    return look


# ---------------------------------------------------------------- what runs without an entry

def process(pid, proc=Path("/proc")):
    """The parent, the command and the start of a process. None if it is gone or belongs to somebody else."""
    try:
        stat = (proc / str(pid) / "stat").read_text()
        rest = stat[stat.rindex(")") + 2:].split()
        cmd = (proc / str(pid) / "cmdline").read_bytes().decode("utf-8", "replace").split("\0")[:-1]
        return int(rest[1]), cmd, int(rest[19])
    except (OSError, ValueError, IndexError):
        return None


def marked(pid, proc=Path("/proc"), key=MARK):
    """Which AI Trio started here. Nothing else of the environment is kept: it can hold secrets."""
    try:
        for x in (proc / str(pid) / "environ").read_bytes().split(b"\0"):
            if x.startswith(key.encode() + b"="):
                return x.partition(b"=")[2].decode("ascii", "replace")
    except OSError:
        pass
    return ""


def ours(pid, cmd, here, proc):
    """Whether this command is Trio itself: a round, the page and an entry all are. Another script beside it is not."""
    x = next((x for x in cmd[1:8] if x.endswith(".py")), None)
    try:
        return bool(x) and (Path(os.readlink(proc / str(pid) / "cwd") if not Path(x).is_absolute() else "/") / x).resolve() == here / "trio.py"
    except OSError:
        return False


def owners(T):
    """The runner PID also works when a helper belongs to a different copy of Trio."""
    for f in (T.home() / "beside").glob("*-*.lock"):
        if (pid := f.stem.split("-")[-1]).isdigit() and held(f):
            yield int(pid)
    for study in T.studies():
        meta = Path(study["path"]) / ".trio"
        if held(meta / "lock"):  # rounds and clean-ups both write their PID while holding this lock
            with contextlib.suppress(ValueError, OSError):
                yield int((meta / "lock").read_text())


def unknown(T, proc=Path("/proc"), seen={"at": 0, "got": []}):
    """AI steps whose start leads back to none of Trio's programs: a script that forgot its entry, or a step
    that its program left behind. Trio cannot see work in a browser, or downloads without an entry."""
    if proc == Path("/proc") and time.time() - seen["at"] < 15:
        return seen["got"]
    out, here = [], Path(T.HERE).resolve()
    with_mark = {int(d.name): a for d in proc.glob("[0-9]*") if (a := marked(d.name, proc))}
    runners = set(owners(T)) if with_mark else set()
    for pid, ai in with_mark.items():
        p = process(pid, proc)
        if not p or p[0] in with_mark or ai not in WHO:
            continue
        up, known, script, visited = p[0], pid in runners, "", set()
        while not known and up > 1 and up not in visited:
            visited.add(up)
            if up in runners:
                known = True
                break
            q = process(up, proc)
            if not q:
                break
            if ours(up, q[1], here, proc):
                known = True
                break
            script = script or next((Path(x).name for x in q[1][1:8] if x.endswith(".py")), "")
            up = q[0]
        if not known and (entry := marked(pid, proc, ENTRY)) and re.fullmatch(r"[0-9]+-[0-9]+", entry):
            known = held(T.home() / "beside" / (entry + ".lock"))
        if not known:
            out.append({"ai": ai, "names": WHO[ai], "by": one_line(script, 60), "began": started(p[2], proc)})
    out.sort(key=lambda x: x["began"] or 0)
    if proc == Path("/proc"):
        seen.update(at=time.time(), got=out)
    return out


def unaccounted(sightings, entries, studies=()):
    """A marked child can lose its parent or run under a different copy of Trio.
    Don't count an overlapping sighting as another job. Keep earlier sightings."""
    active = [(w, x["began"]) for x in entries if x["state"] == "running" for w in x["who"]]
    active.extend((w, s.get("clean_start") or 0) for s in studies for w in s.get("cleaning", []))
    return [x for x in sightings if not any(
        w == x["ai"] and (not x["began"] or x["began"] >= start - 2) for w, start in active)]


def started(ticks, proc=Path("/proc")):
    try:
        boot = next(int(x.split()[1]) for x in (proc / "stat").read_text().splitlines() if x.startswith("btime "))
        return boot + ticks / os.sysconf("SC_CLK_TCK")
    except (OSError, StopIteration, ValueError):
        return None
