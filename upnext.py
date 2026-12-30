"""What a resting study waits for, in words that are true now. Two notes, both only shown:

- the row: tests that the person has already approved, in the order in which they will run. Such a test no longer asks
  for a yes. Being in the row starts nothing. The yes is for exactly the request that was shown, with its script and
  what it may read, and it ends when the test starts, is taken back or is declined.
- the next step of one study, written after its last round. It ends when a new round begins.
"""
import contextlib, fcntl, time


def path(T):
    return T.home() / "row.json"


def history(study, job):
    """Only records that a yes once existed. Never grants permission to start."""
    return study.meta / f"approved-{job}"


def read(T, strict=False):
    f = path(T)
    rows = T.read_json(f) if f.exists() else []
    fit = [x for x in rows if isinstance(x, dict) and all(isinstance(x.get(k), str) for k in ("study", "job", "request"))] if isinstance(rows, list) else []
    if strict and (not isinstance(rows, list) or len(rows) != len(fit)):
        raise ValueError("Trio cannot check which tests were approved.")
    for x in fit:
        if not isinstance(x.get("starts"), str) or not x["starts"].strip() or len(x["starts"]) > 200:
            x.pop("starts", None)
    return list({(x["study"], x["job"]): x for x in fit}.values())


@contextlib.contextmanager
def changing(T):
    """One at a time, so that two programs do not lose each other's line."""
    with open(T.home() / "row.lock", "a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def approved(study, x):
    """Only the request that got the yes, while the test waits. If in doubt, ask again."""
    try:
        for j in study.waiting():
            if j["id"] == x["job"]:
                request = study.approval(j)
                if request["request"] == x["request"]:
                    return request
    except Exception:  # an unreadable request never has a yes
        return None


def holds(study, x):
    return approved(study, x) is not None


def add(T, study, job, request, starts=""):
    """Only for a test that the person has approved. `request` is what they saw; if it changed since, their yes does not count."""
    starts = " ".join(starts.split()).rstrip(".")
    if len(starts) > 200:
        raise ValueError("Describe the start in at most 200 characters.")
    with changing(T):  # a no takes the same lock, so neither can slip in between
        study = T.Study(str(study.dir))  # a round or another page may have replaced this test
        j = next((j for j in study.waiting() if j["id"] == job), None)
        if not j:
            raise ValueError(f"no waiting experiment called {job}")
        study.approval(j, request or "")
        row = dict(study=str(study.dir), job=job, request=request, at=time.time(), starts=starts)
        update(T, study, job, row)


def update(T, study, job, row=None):
    """Under changing(). Keep track of approvals from before the history marker existed."""
    rows = read(T)
    keep = [x for x in rows if (x["study"], x["job"]) != (str(study.dir), job)]
    if row or len(keep) < len(rows):
        if "/" not in job:
            history(study, job).touch()
        T.write_json(path(T), keep + ([row] if row else []))


def drop(T, study, job, also=None):
    """The yes ends. `also` is done under the same lock, after it."""
    with changing(T):
        update(T, study, job)
        if also:
            also()


def places(T, study, asked, describe=False):
    """Places or their labels for the tests in `asked`, using the same checked request for both."""
    rows = read(T)
    if not any(x["study"] == str(study.dir) for x in rows):
        return {}
    open_ = []
    for x in rows:
        try:
            s = study if x["study"] == str(study.dir) else T.Study(x["study"])
        except (Exception, SystemExit):  # a study that is gone holds nobody up
            continue
        if request := approved(s, x):
            open_.append((x, request.get("cpu")))
    mine = {j["id"]: j.get("request") for j in asked if "error" not in j}  # the page names the request that it shows
    return {x["job"]: says((n, len(open_)), cpu, x.get("starts")) if describe else (n, len(open_)) for n, (x, cpu) in enumerate(open_, 1)
            if x["study"] == str(study.dir) and x["job"] in mine and mine[x["job"]] in (None, x["request"])}


def waiting(cpu=False):
    return "Approved, waiting for the " + ("processor" if cpu else "graphics card")


def says(place=None, cpu=False, starts=""):
    """Only an explicit note says that another program will start the test."""
    if starts:
        return "The approved test starts " + starts
    n, of = place or (1, 1)
    approved = "Approved for the " + ("processor" if cpu else "graphics card")
    return approved + (f" ({n} of {of} in the row)" if of > 1 else "") + ". Start in Experiments"


def note(T, study):
    got = T.read_json(study.meta / "step.json", {})
    if (isinstance(got, dict) and type(got.get("after")) is int and got["after"] == study.state["round"]
            and not (study.meta / "open.json").exists() and isinstance(got.get("text"), str)
            and 0 < len(got["text"]) <= 200 and got["text"].strip()):
        short = got.get("short")
        short = " ".join(short.split()) if isinstance(short, str) and 0 < len(short.strip()) <= 60 else ""
        out = got | {"text": " ".join(got["text"].split())}
        if short:
            out["short"] = short
        else:
            out.pop("short", None)
        return out
    return {}


def step(T, study, text=None, rests=False, nothing_planned=False, short=""):
    """The next step in today's words. None reads it, "" removes it."""
    f, n = study.meta / "step.json", study.state["round"]
    if text is None:
        return note(T, study).get("text", "")
    text = " ".join(text.split())
    short = " ".join(str(short or "").split())
    if len(text) > 200:
        raise ValueError("The next step may have at most 200 characters.")
    if len(short) > 60:
        raise ValueError("The short form may have at most 60 characters.")
    if text:
        waiting = [j["id"] for j in study.state.get("jobs", []) if j["status"] == "waiting"]
        data = {"after": n, "text": text, "at": time.time(), "rests": rests,
                "waiting": waiting, "nothing_planned": nothing_planned}
        if short:
            data["short"] = short
        T.write_json(f, data)
    else:
        f.unlink(missing_ok=True)
