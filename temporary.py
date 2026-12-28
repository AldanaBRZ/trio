"""Private temporary folders. Only receipts in Trio's home are candidates for recovery."""
import contextlib
import fcntl
import json
import math
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import time

import memory

ROOT = Path(__file__).resolve().parent
TEST_HOME = ROOT / "tests/.trio"
MARKER = ".trio-owner"
DAY = 86400
DIRECTORY = os.O_DIRECTORY | os.O_NOFOLLOW
FILE = os.O_NOFOLLOW | os.O_NONBLOCK
WARNING = "Trio could not verify some temporary files and left them alone."


def windows_drive(path):
    """Match the destination directory's device, including drives mounted away from /mnt."""
    if memory.wsl():
        with contextlib.suppress(OSError, ValueError):
            dev = path.parent.stat().st_dev
            device = f"{os.major(dev)}:{os.minor(dev)}"
            for line in (memory.PROC / "self/mountinfo").read_text(errors="replace").splitlines():
                mount, _, fs = line.partition(" - ")
                if mount.split()[2:3] == [device]:
                    return fs.startswith("drvfs ") or fs.startswith("9p ") and "aname=drvfs" in fs
    return False


def replace(tmp, path):
    """Windows can deny a replacement while another program has the old file open."""
    end = None
    for attempt in range(21):
        try:
            return tmp.replace(path)
        except PermissionError:
            if end is None:
                if not windows_drive(path):
                    raise
                end = time.monotonic() + 1
            left = end - time.monotonic()
            if left <= 0 or attempt == 20:
                raise
            time.sleep(min(.05, left))


def home_path():
    # A link on the way there is the person's own choice. Follow it once here, and never again below.
    return Path(os.environ.get("TRIO_HOME") or ROOT / ".home").resolve()


@contextlib.contextmanager
def _directory(path, create=False):
    """Anchor every component, including the parent of the temporary folder."""
    fd = os.open("/", DIRECTORY)
    try:
        for part in path.absolute().parts[1:]:
            if part == "..":
                raise ValueError
            try:
                child = os.open(part, DIRECTORY, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                with contextlib.suppress(FileExistsError):
                    os.mkdir(part, 0o700, dir_fd=fd)
                child = os.open(part, DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _identity(fd):
    info = os.fstat(fd)
    return [info.st_dev, info.st_ino]


def _owned(info):
    if info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise ValueError


@contextlib.contextmanager
def _file(parent, name, create=False):
    flags = FILE | (os.O_CREAT | os.O_EXCL | os.O_RDWR if create else os.O_RDONLY)
    fd = os.open(name, flags, 0o600, dir_fd=parent)
    try:
        info = os.fstat(fd)
        _owned(info)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 1024:
            raise ValueError
        yield fd
    finally:
        os.close(fd)


def _read(parent, name):
    with _file(parent, name) as fd:
        return os.read(fd, 1025)


def _same(parent, name, fd):
    if not os.path.samestat(os.stat(name, dir_fd=parent, follow_symlinks=False), os.fstat(fd)):
        raise ValueError


def _empty(folder, keep=None):
    """Only descend through real directories, using the descriptor we checked."""
    for name in os.listdir(folder):
        if name == keep:
            continue
        info = os.stat(name, dir_fd=folder, follow_symlinks=False)
        if stat.S_ISDIR(info.st_mode):
            if not info.st_mode & 0o400:
                raise ValueError
            child = os.open(name, DIRECTORY, dir_fd=folder)
            try:
                if not os.path.samestat(info, os.fstat(child)) or info.st_dev != os.fstat(folder).st_dev:
                    raise ValueError
                if info.st_mode & 0o700 != 0o700:  # a script made it read-only
                    os.fchmod(child, 0o700)
                _empty(child)
                _same(folder, name, child)
                os.rmdir(name, dir_fd=folder)
            finally:
                os.close(child)
        else:
            os.unlink(name, dir_fd=folder)  # includes the link itself


def _receipt(token, area, name, born, parent, folder, marker):
    return json.dumps([token, area, name, born, _identity(parent), _identity(folder), _identity(marker)]).encode()


def _remove(book, token, parent, name, folder, marker, receipt):
    _owned(os.fstat(folder))
    _same(parent, name, folder)
    _same(folder, MARKER, marker)
    if os.pread(marker, 1025, 0) != receipt or _read(book, token) != receipt:
        raise ValueError
    _empty(folder, MARKER)
    _same(parent, name, folder)
    _same(folder, MARKER, marker)
    os.unlink(MARKER, dir_fd=folder)
    os.rmdir(name, dir_fd=parent)
    os.unlink(token, dir_fd=book)


def _places(home, tests):
    places = {"temp": Path(tempfile.gettempdir()).resolve()}
    if tests:
        return places | {"local": ROOT}
    return places | {"scratch": home / "scratch", "reading": home / "reading", "jobs": home / "jobs"}


def _trackable(home, base):
    """Some places cannot keep a folder private, such as a Windows drive seen from WSL. Nothing is listed there."""
    try:
        with _directory(home / "temporary", True) as book, _directory(base, True) as parent:
            _owned(os.fstat(book))
            name = "trio-" + secrets.token_hex(12)
            os.mkdir(name, 0o700, dir_fd=parent)
            try:
                folder = os.open(name, DIRECTORY, dir_fd=parent)
                try:
                    _owned(os.fstat(folder))
                    fcntl.flock(folder, fcntl.LOCK_EX | fcntl.LOCK_NB)
                finally:
                    os.close(folder)
            finally:
                os.rmdir(name, dir_fd=parent)
        return True
    except (OSError, ValueError):
        return False


@contextlib.contextmanager
def directory(prefix="trio-", area="temp", *, tests=False):
    """Keep the marker locked for the whole use. Give tools an empty working directory. "jobs" is on the
    disk of Trio's home: on some systems the usual place is held in memory, too small for an experiment."""
    if tests:
        sweep(tests=True)
    home = TEST_HOME if tests else home_path()
    base = _places(home, tests)[area]
    name, token = prefix + secrets.token_hex(12), secrets.token_hex(32)
    if Path(name).name != name:
        raise ValueError
    if not _trackable(home, base):  # an ordinary folder, which no later start clears away
        base.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=prefix, dir=base, ignore_cleanup_errors=True) as plain:
            yield Path(plain)
        return
    with _directory(home / "temporary", True) as book, _directory(base, True) as parent:
        _owned(os.fstat(book))
        os.mkdir(name, 0o700, dir_fd=parent)
        folder = os.open(name, DIRECTORY, dir_fd=parent)
        try:
            with _file(folder, MARKER, True) as marker:
                fcntl.flock(marker, fcntl.LOCK_EX)
                receipt = _receipt(token, area, name, float(time.time()), parent, folder, marker)
                os.write(marker, receipt)
                # Serialize publication with startup and with removal by another process.
                fcntl.flock(book, fcntl.LOCK_EX)
                with _file(book, token, True) as entry:
                    os.write(entry, receipt)
                fcntl.flock(book, fcntl.LOCK_UN)
                try:
                    path = base / name
                    if area != "scratch":
                        os.mkdir("work", 0o700, dir_fd=folder)
                        path /= "work"
                    yield path
                finally:
                    try:
                        fcntl.flock(book, fcntl.LOCK_EX)
                        _remove(book, token, parent, name, folder, marker, receipt)
                    except (OSError, ValueError, RecursionError):
                        print(WARNING)
                    finally:
                        fcntl.flock(book, fcntl.LOCK_UN)
        finally:
            os.close(folder)


def _listed(book, token, home, places):
    if not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError
    receipt = _read(book, token)
    fields = json.loads(receipt)
    mark, area, name, born, root_id, folder_id, marker_id = fields
    if (mark != token or area not in places or not isinstance(name, str) or name in ("", ".", "..")
            or Path(name).name != name or "\0" in name or type(born) is not float or not math.isfinite(born)
            or not all(isinstance(pair, list) and len(pair) == 2 and all(type(n) == int for n in pair)
                       for pair in (root_id, folder_id, marker_id))):
        raise ValueError
    base = places[area]
    target = (base / name).absolute()
    if any(p.absolute().is_relative_to(target) for p in (home, Path.home(), ROOT)):
        raise ValueError
    return base, fields, receipt


def _recover(book, base, fields, receipt):
    token, area, name, born, root_id, folder_id, _ = fields
    with _directory(base) as parent:
        try:
            os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:  # the system emptied the place, for example at a restart
            os.unlink(token, dir_fd=book)
            return
        if _identity(parent) != root_id:
            raise ValueError
        folder = os.open(name, DIRECTORY, dir_fd=parent)
        try:
            if _identity(folder) != folder_id:
                raise ValueError
            with _file(folder, MARKER) as marker:
                if _receipt(token, area, name, born, parent, folder, marker) != receipt:
                    raise ValueError
                try:
                    fcntl.flock(marker, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    return
                _owned(os.fstat(folder))
                if os.read(marker, 1025) != receipt:
                    raise ValueError
                if time.time() - max(born, os.fstat(folder).st_mtime, os.fstat(marker).st_mtime) > DAY:
                    _remove(book, token, parent, name, folder, marker, receipt)
        finally:
            os.close(folder)


def sweep(log=print, *, tests=False):
    """Read the private list, never scan a temporary directory for possible names."""
    home = TEST_HOME if tests else home_path()
    odd = False
    try:
        with _directory(home / "temporary", True) as book:
            if not os.listdir(book):
                return
            _owned(os.fstat(book))
            fcntl.flock(book, fcntl.LOCK_EX)
            places = _places(home, tests)
            entries = [_listed(book, token, home, places) for token in os.listdir(book)]
            for entry in entries:
                try:
                    _recover(book, *entry)
                except (OSError, ValueError, TypeError, RecursionError):
                    odd = True
    except (OSError, ValueError, TypeError, RecursionError):
        odd = True
    if odd:
        log(WARNING)
