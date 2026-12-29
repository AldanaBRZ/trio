"""The part of the queue that has no other record. Never consulted by a scheduler."""
import datetime as dt
import json
import os
import re
import secrets

import sidework


WORKERS = ("card", "gpt", "gemini", "claude", "trio")


def worker(who):
    return "trio" if who in ("pc", "download") else who


def study_key(T, where):
    return where if where in sidework.WHERE else T.study_id(where)


def start_time(value):
    """A local clock time means its next occurrence, fixed once when the note is made."""
    if not value:
        return None
    try:
        if re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
            now = dt.datetime.now()
            when = dt.datetime.combine(now.date(), dt.time.fromisoformat(value))
            if when < now.replace(second=0, microsecond=0):
                when += dt.timedelta(days=1)
        else:
            when = dt.datetime.fromisoformat(value)
        if 0 < (start := when.timestamp()) < 1e11:
            return start
        raise ValueError
    except (ValueError, OverflowError, OSError):
        raise ValueError("Use HH:MM or YYYY-MM-DDTHH:MM for the start.") from None


def read(T):
    """Never let an edit silently replace a damaged queue with an empty one."""
    f = T.home() / "queue.json"
    try:
        with sidework.regular(f, named=False) as stream:
            rows = json.load(stream)
        seen, runs = set(), set()
        for x in rows:
            if not (re.fullmatch("[0-9a-f]{12}", x["id"]) and x["id"] not in seen
                    and x["by"] in ("person", *WORKERS)):
                raise ValueError
            if "run" in x:
                if not isinstance(x["run"], str) or sidework.valid(x["run"]) in runs:
                    raise ValueError
                runs.add(x["run"])
            elif not (x["who"] in WORKERS and isinstance(x["what"], str) and 0 < len(x["what"]) <= 200
                      and (x["study"] in sidework.WHERE or re.fullmatch("[0-9a-f]{10}", x["study"]))
                      and x["needs"] in ("yes", "no") and (x["after"] == "" or x["after"] in seen)
                      and (x["from"] is None or type(x["from"]) in (int, float) and 0 < x["from"] < 1e11)
                      and (x["minutes"] is None or type(x["minutes"]) in (int, float) and 0 < x["minutes"] <= 1440)):
                raise ValueError
            seen.add(x["id"])
        if isinstance(rows, list):
            return rows
    except FileNotFoundError:
        return []
    except (OSError, ValueError, TypeError, KeyError, RecursionError):
        pass
    raise ValueError("The saved queue could not be read. Its file was left alone.")


def find(rows, key):
    for x in rows:
        if x["id"] == key:
            return x
    raise ValueError("No such queue note.")


def bind(T, key, where, who, run):
    """Claim once before launching. From here on only the beside record says what happened."""
    with T.workspace_lock(T.home() / "queue.lock"):
        rows = read(T)
        x = find(rows, key)
        if "run" in x or x["study"] != study_key(T, where) or x["who"] not in map(worker, who):
            raise ValueError("This entry already started or belongs to different work.")
        rows[rows.index(x)] = {"id": key, "by": x["by"], "run": run}
        T.write_json(T.home() / "queue.json", rows)


def arguments(sub):
    q = sub.add_parser("queue", help="show the queue or edit a note without starting anything")
    verbs = q.add_subparsers(dest="action", required=True)
    verbs.add_parser("list")
    add = verbs.add_parser("add")
    add.add_argument("who", choices=WORKERS)
    add.add_argument("what")
    add.add_argument("--study", default="trio")
    add.add_argument("--minutes", type=float)
    add.add_argument("--from", dest="start")
    add.add_argument("--needs", choices=("yes", "no"), default="no", help="does it still need approval?")
    add.add_argument("--by", choices=("person", *WORKERS), default=os.getenv(sidework.MARK) or "person")
    move = verbs.add_parser("move", help="put a note first or after another note")
    move.add_argument("id")
    for verb in (move, add):
        verb.add_argument("--after", metavar="ID", default="")
    verbs.add_parser("remove").add_argument("id")


def command(T, a):
    if a.action == "list":
        print(json.dumps(T.Home(None).tables(), indent=2))
        return
    with T.workspace_lock(T.home() / "queue.lock"):
        rows = read(T)
        if a.action == "add":
            what = " ".join(a.what.split())
            if not 0 < len(what) <= 200 or a.minutes is not None and not 0 < a.minutes <= 1440:
                raise ValueError("Use 1 to 200 characters and a duration of at most one day.")
            if a.by not in ("person", *WORKERS):
                raise ValueError("Say who ordered this with --by.")
            x = {"id": secrets.token_hex(6), "who": a.who, "what": what, "by": a.by,
                 "study": study_key(T, sidework.place(T, a.study)), "minutes": a.minutes,
                 "from": start_time(a.start), "needs": a.needs}
        else:
            x = find(rows, a.id)
            if "run" in x and (a.action == "move" or sidework.held(T.home() / "beside" / (x["run"] + ".lock"))):
                raise ValueError("This entry has already started.")
            rows.remove(x)
        if a.action != "remove":
            at = rows.index(find(rows, a.after)) + 1 if a.after else len(rows) if a.action == "add" else 0
            rows.insert(at, x | {"after": a.after})
        seen = set()
        for note in rows:
            if note.get("after") and note["after"] not in seen:
                raise ValueError("Move the note that waits for this one first.")
            seen.add(note["id"])
        T.write_json(T.home() / "queue.json", rows)
        print(x["id"])
