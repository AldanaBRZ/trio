"""Give Windows back the memory Linux kept after reading a large file."""
import contextlib, ctypes, mmap, os, re, stat, threading, time
from pathlib import Path

PROC = Path("/proc")
LARGE = 300 * 1024**2


def wsl():
    with careful():
        return bool(os.environ.get("WSL_DISTRO_NAME") or "microsoft" in os.uname().release.lower())


@contextlib.contextmanager
def careful(*, process=False):
    """A missing file or a failed check must never stop an experiment."""
    try:
        yield
    except Exception as e:
        if isinstance(e, ProcessLookupError) or process and isinstance(e, (FileNotFoundError, PermissionError)):
            return  # the process ended, or its files are private
        with contextlib.suppress(Exception):
            why = " ".join((getattr(e, "strerror", "") or "").split())[:80]
            print(f"Giving memory back: {type(e).__name__} {why}".rstrip(), flush=True)


def large(s):
    return stat.S_ISREG(s.st_mode) and s.st_uid == os.getuid() and s.st_size > LARGE


def files(names):
    """By device and inode, so two names for the same file count once."""
    found = {}
    for p in set(names):
        with careful(process=p.is_relative_to(PROC)), contextlib.suppress(FileNotFoundError, NotADirectoryError):
            s = p.stat()
            if large(s):
                found[s.st_dev, s.st_ino] = str(p.resolve())
    return found


def named(entry, folder):
    """A path in the approval, never the contents of a folder it names."""
    for key, x in entry.items():
        if key == "reads" and isinstance(x, list):
            for name in x:
                if isinstance(name, str):
                    yield folder / Path(name).expanduser()
        elif isinstance(x, str):
            if key == "script":
                yield folder / x
            for quoted, plain in re.findall(r"""(?:^|[\s=])(?:["'](~?/[^"']+)["']|(~?/[^\s"']+))""", x):
                yield folder / Path(quoted or plain.rstrip(",.)")).expanduser()


def model_size(entry, folder):
    """Bytes in the largest named model, without adding up files that may load in turn."""
    size = 0
    for p in named(entry, folder):
        if p.suffix.lower() not in (".gguf", ".ggml", ".safetensors", ".onnx", ".pt", ".pth", ".ckpt") and not (
                p.suffix.lower() == ".bin" and "model" in p.stem.lower()):
            continue
        with contextlib.suppress(OSError, ValueError):
            s = p.stat()
            if stat.S_ISREG(s.st_mode) and s.st_size > LARGE:
                size = max(size, s.st_size)
    return size


def processes(pid):
    """Follow children of the script, including those started by a worker thread."""
    todo, seen = [PROC / str(pid)], set()
    while todo:
        p = todo.pop()
        if p in seen:
            continue
        seen.add(p)
        yield p
        for task in (p / "task").glob("[0-9]*"):
            with careful(process=True):
                todo.extend(PROC / n for n in (task / "children").read_text().split() if n.isdigit())


def identity(fields):
    return os.makedev(*(int(n, 16) for n in fields[3].split(":"))), int(fields[4])


def mappings(p):
    with (p / "maps").open(errors="surrogateescape") as f:
        for line in f:
            x = line.rstrip("\n").split(None, 5)
            if len(x) == 6 and x[5].startswith("/") and x[4] != "0":
                yield identity(x), x[5]


def sample(pid):
    """Files seen now, and signs that the script is still reading them."""
    found, reading = {}, {}
    for p in processes(pid):
        with careful(process=True):
            args = (p / "cmdline").read_bytes().split(b"\0")
            names = (x.partition(b"=")[2] if x.startswith(b"-") else x for x in args)
            found.update(files(p / "cwd" / os.fsdecode(x) for x in names if x))
        paths = {}
        with careful(process=True):
            paths.update(mappings(p))
        for fd in (p / "fd").glob("[0-9]*"):
            with careful(process=True):
                if (path := fd.readlink()).is_absolute():
                    s = fd.stat()
                    if large(s):
                        paths[s.st_dev, s.st_ino] = path
        if opened := {k: v for k, v in files(map(Path, paths.values())).items() if k in paths}:
            found.update(opened)
            reading[p] = None
            with careful(process=True):
                counters = [x for x in (p / "io").read_text().splitlines() if x.startswith(("rchar:", "read_bytes:"))]
                if counters:
                    reading[p] = set(opened), counters
    return found, reading


def resident(targets):
    """Other programs can veto a file, but never add one. Count only its own mappings."""
    keep = set()
    for p in PROC.glob("[0-9]*"):
        with careful(process=True):
            if p.stat().st_uid != os.getuid():
                continue
            mapped = {key for key, _ in mappings(p) if key in targets} - keep
            if not mapped:
                continue
            keep.update(mapped)  # when smaps cannot be read, leave these alone
            rss, key = {}, None
            with (p / "smaps").open(errors="replace") as f:
                for line in f:
                    if re.match(r"[0-9a-f]+-", line):
                        key = identity(line.split(None, 5))
                    elif key in mapped and line.startswith("Rss:"):
                        rss[key] = rss.get(key, 0) + int(line.split()[1]) * 1024
            for key, size in rss.items():
                if size < os.stat(targets[key]).st_size / 10:
                    keep.discard(key)
    return keep


def cached(fd, size):
    """Count this file's cached pages without reading them. The mapping has no access."""
    with careful():
        libc = ctypes.CDLL(None, use_errno=True)
        libc.mmap.restype = ctypes.c_void_p
        address = libc.mmap(None, ctypes.c_size_t(size), 0, mmap.MAP_SHARED, fd, ctypes.c_long(0))
        if address == ctypes.c_void_p(-1).value:
            raise OSError(ctypes.get_errno(), "could not check cached pages")
        try:
            count, pages = 0, ctypes.create_string_buffer(65536)
            for offset in range(0, size, len(pages) * mmap.PAGESIZE):
                length = min(size - offset, len(pages) * mmap.PAGESIZE)
                if libc.mincore(ctypes.c_void_p(address + offset), ctypes.c_size_t(length), pages):
                    raise OSError(ctypes.get_errno(), "could not count cached pages")
                count += pages.raw.count(b"\1", 0, (length + mmap.PAGESIZE - 1) // mmap.PAGESIZE)
            return count * mmap.PAGESIZE
        finally:
            libc.munmap(ctypes.c_void_p(address), ctypes.c_size_t(size))


def release(targets, stopped=lambda: False):
    """Ask only for clean pages. Count what actually went away."""
    if not targets:
        return 0
    keep, total = resident(targets), 0
    for key, path in targets.items():
        if stopped():
            break
        if key in keep:
            continue
        with careful():
            fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
            try:
                s = os.fstat(fd)
                if large(s) and key == (s.st_dev, s.st_ino):
                    before = cached(fd, s.st_size)
                    if stopped():
                        break
                    os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_DONTNEED)
                    if before and (after := cached(fd, s.st_size)) is not None:
                        total += max(0, before - after)
            finally:
                os.close(fd)
    return total


def previous(T, path):
    old = {(dev, ino): name for dev, ino, name in T.read_json(path, []) if Path(name).is_absolute()}
    return {k: v for k, v in files(map(Path, old.values())).items() if old.get(k) == v}


def retry(T):
    """One more try before making a round wait for memory."""
    if wsl():
        with careful():
            last = T.home() / "last-files.json"
            if targets := previous(T, last):
                last.unlink()
                release(targets)
                return True


class Cache:
    """One experiment, from the approval until its processes have ended."""
    def __init__(self, T, meta):
        self.T, self.path = T, meta / "large-files.json"
        self.files, self.old, self.given = {}, {}, 0
        self.worker, self.last, self.quiet, self.next = None, None, None, 0
        self.started = self.loaded = self.ended = False

    def remember(self):
        rows = lambda files: [[*key, name] for key, name in files.items()]
        self.T.write_json(self.path, rows(self.old | self.files))
        self.T.write_json(self.T.home() / "last-files.json", rows(self.files))

    def message(self):
        if self.given >= 1e6:
            how = f"{self.given / 1e9:.1f}".removesuffix(".0") + " GB" if self.given >= 1e9 else f"{self.given / 1e6:.0f} MB"
            return f"Gave {how} of memory back to Windows."
        return ""

    def watch(self, pid):
        """Neither a slow answer from Windows nor a busy card can delay the script."""
        now = time.monotonic()
        if now >= self.next and not (self.worker and self.worker.is_alive()):
            self.next = now + (20 if self.loaded else 4)
            self.worker = threading.Thread(target=self.check, args=(pid, now), daemon=True)
            self.worker.start()

    def check(self, pid, now):
        with careful():
            found, reading = sample(pid)
            if self.ended:
                return
            if found.keys() - self.files.keys():
                self.files = self.files | found
                with careful():
                    self.remember()
            if self.loaded or not self.files:
                return
            card = self.T.card_now()
            if self.ended:
                return
            grew = self.last and card and card > self.last[0]
            if reading or grew:
                self.started = True
            if not card or not self.last or grew or reading != self.last[1] or None in reading.values():
                self.quiet = now
            self.last = card or 0, reading
            if self.started and card and now - self.quiet >= 8:
                self.loaded = True
            elif now >= self.pressure:
                self.pressure = now + 20
                free = self.T.free_memory(fresh=True)
                if free is None or free >= self.T.FREE:
                    return
            else:
                return
            if not self.ended:
                saved = release(self.files, lambda: self.ended)
                self.given += saved
                if not self.loaded:
                    self.pressure = max(now, time.monotonic()) + 20


@contextlib.contextmanager
def experiment(T, meta, folder, entry):
    """Try before the first read and again on every way out."""
    if not wsl():
        yield None
        return
    cache = Cache(T, meta)
    with careful():
        cache.old = previous(T, cache.path)
    with careful():
        cache.files = files(named(entry, folder))
    with careful():
        cache.given = release(cache.old | cache.files)
    cache.pressure = time.monotonic() + 20
    try:
        yield cache
    finally:
        cache.ended = True
        with careful():
            saved = release(cache.files)
            cache.given += saved
        with careful():
            cache.remember()
