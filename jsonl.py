"""Trio's append-only journals. A damaged last record stays put until the next append."""
import fcntl
import functools
import json
import os
import time


def values(lines):
    """Study data must validate in full, unlike a live journal."""
    for line in lines:
        if line.strip():
            yield json.loads(line)


def record(line):
    try:
        x = json.loads(line)
        if isinstance(x, dict):
            return x
    except (ValueError, RecursionError):
        pass  # a fragment can also end in the middle of a UTF-8 character


def stream(path, start=0, tail=0, limit=-1, cursor=None):
    """Read whole records. For the live feed also report where to resume."""
    try:
        f = path.open("rb")
    except FileNotFoundError:
        return
    with f:
        fcntl.flock(f, fcntl.LOCK_SH)
        size = f.seek(0, 2)
        fresh = start < 0 or start > size
        start = max(0, size - tail) if fresh else start
        f.seek(start)
        end = size if limit < 0 else min(start + limit, size)
        pos = start
        while pos < end:
            line = f.readline()
            if not line or pos > start and pos + len(line) > end:
                break
            x = record(line)
            if x is not None:
                yield x
            elif pos + len(line) == size:
                break  # after repair the next record starts here
            pos += len(line)
        if cursor is not None:
            cursor[:] = pos, fresh


def read(path, start=0, tail=0, limit=-1):
    """Records, next byte and whether the caller needs a fresh feed."""
    cursor = [0, True]
    rows = list(stream(path, start, tail, limit, cursor))
    return rows, *cursor


def records(path):
    return list(stream(path))


def last(f):
    """Return the last line as bytes, even if cut in the middle of a character."""
    size = f.seek(0, 2)
    n = 4096
    while size:
        f.seek(max(0, size - n))
        data = f.read()
        at = data.rfind(b"\n", 0, len(data) - 1)
        if at >= 0 or n >= size:
            return data[at + 1:]
        n *= 2
    return b""


@functools.lru_cache(maxsize=128)
def broken(path, inode, size, changed):
    # Older writers can leave a corrupt line before a good one. Check once per file version.
    with path.open("rb") as f:
        fcntl.flock(f, fcntl.LOCK_SH)
        return any(record(line) is None for line in f)


def damaged(path):
    """Also flag the saved fragment until the person has repaired it."""
    if path.exists():
        s = path.stat()
        if broken(path, s.st_ino, s.st_size, s.st_mtime_ns):
            return True
    return any(path.parent.glob(path.name + ".damaged*"))


def append(path, obj):
    data = (json.dumps(obj) + "\n").encode()
    with os.fdopen(os.open(path, os.O_RDWR | os.O_APPEND | os.O_CREAT, 0o600), "a+b") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        line = last(f)
        if line and record(line) is None:
            saved = path.with_name(path.name + ".damaged")
            if saved.exists():
                saved = saved.with_name(f"{saved.name}.{time.time_ns()}")
            with os.fdopen(os.open(saved, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as copy:
                copy.write(line)
                copy.flush()
                os.fsync(copy.fileno())
            f.truncate(f.tell() - len(line))
        elif line and not line.endswith(b"\n"):
            data = b"\n" + data
        f.write(data)
