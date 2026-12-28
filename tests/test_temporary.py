"""Simulate a stopped process and a second page. All targets live in a made-up /tmp."""
import json, os, shutil, sys, time, unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import temporary as tmp


class Leftovers(unittest.TestCase):
    def setUp(self):
        self.base = self.enterContext(tmp.directory(tests=True))
        self.home = self.base / "trio-home"
        self.book = self.home / "temporary"
        self.user = self.base / "user"
        self.user.mkdir()
        self.enterContext(mock.patch.dict(os.environ, HOME=str(self.user), TRIO_HOME=str(self.home)))
        self.enterContext(mock.patch.object(tmp.tempfile, "tempdir", str(self.base)))
        self.notes = []

    def leftover(self, area="temp"):
        # _exit leaves both files intact but drops the owner's lock.
        name = self.base / "name"
        pid = os.fork()
        if not pid:
            try:
                with tmp.directory("trio-studio-", area) as work:
                    root = work if area == "scratch" else work.parent
                    (work / "mine").write_text("data")
                    name.write_text(str(root))
                    os._exit(0)
            finally:
                os._exit(1)
        self.assertEqual(os.waitpid(pid, 0)[1], 0)
        return Path(name.read_text())

    def later(self):
        with mock.patch.object(time, "time", return_value=time.time() + tmp.DAY + 30):
            tmp.sweep(self.notes.append)

    def test_only_old_listed_folders_and_never_targets(self):
        old = self.leftover()
        scratch, reading = self.leftover("scratch"), self.leftover("reading")
        stranger = self.base / "trio-studio-someone"
        stranger.mkdir()
        (stranger / "important").touch()
        (old / "work/link").symlink_to(stranger)
        (old / "work/loop").symlink_to(old)
        copy = self.base / "copied"
        shutil.copytree(old, copy, symlinks=True)
        unmarked = scratch.parent / "other"
        unmarked.mkdir()
        os.utime(unmarked, (1, 1))
        tmp.sweep(self.notes.append)
        self.assertTrue(all(d.exists() for d in (old, scratch, reading)))
        self.later()
        self.assertFalse(any(d.exists() for d in (old, scratch, reading)))
        self.assertTrue((copy / tmp.MARKER).exists() and (stranger / "important").exists() and unmarked.exists())
        self.assertEqual((self.notes, list(self.book.iterdir())), ([], []))

    def test_live_lock_and_two_pages(self):
        old = self.leftover()
        with tmp.directory() as live:
            pid = os.fork()
            if not pid:
                try:
                    self.later()
                    with tmp.directory() as other:
                        if not self.notes and live.is_dir() and other.is_dir() and not old.exists():
                            os._exit(0)
                finally:
                    os._exit(1)
            self.later()
            self.assertEqual(os.waitpid(pid, 0)[1], 0)
            self.assertTrue(live.is_dir())
        self.later()
        self.assertFalse(live.parent.exists())
        self.assertEqual((self.notes, list(self.book.iterdir())), ([], []))

    def test_links_replacements_and_bad_markers(self):
        linked, moved = self.leftover(), self.base / "target"
        linked.rename(moved)
        linked.symlink_to(moved)
        replaced = self.leftover()
        replaced.rename(self.base / "original")
        shutil.copytree(self.base / "original", replaced)
        changed, missing, indirect = [self.leftover() for _ in range(3)]
        (changed / tmp.MARKER).write_text("different")
        (missing / tmp.MARKER).unlink()
        marker = indirect / tmp.MARKER
        marker.rename(self.base / "outside")
        marker.symlink_to(self.base / "outside")
        self.later()
        self.assertTrue(linked.is_symlink() and marker.is_symlink() and (self.base / "outside").exists())
        for d in (moved, replaced, changed, missing, indirect):
            self.assertTrue((d / "work/mine").exists())
        self.assertEqual(self.notes, [tmp.WARNING])

    def test_home_and_temp_behind_a_link(self):
        link = self.base / "link"
        link.symlink_to(self.base)
        with mock.patch.dict(os.environ, TRIO_HOME=str(link / "trio-home")), mock.patch.object(tmp.tempfile, "tempdir", str(link)):
            with tmp.directory() as work:
                self.assertTrue(work.is_dir() and work.is_relative_to(self.base) and "link" not in work.parts)
            old = self.leftover()
            self.later()
        self.assertFalse(old.exists())
        self.assertTrue(link.is_symlink() and self.user.is_dir())
        self.assertEqual((self.notes, list(self.book.iterdir())), ([], []))

    def test_place_that_cannot_be_private(self):
        real = os.fstat
        def shared(fd):  # a Windows drive shows every folder as open to all
            info = real(fd)
            return mock.Mock(st_uid=info.st_uid, st_mode=info.st_mode | 0o777, st_dev=info.st_dev, st_ino=info.st_ino)
        with mock.patch.object(os, "fstat", shared):
            for area in ("temp", "scratch", "reading"):
                with tmp.directory(area=area) as work:
                    (work / "mine").write_text("data")
                self.assertFalse(work.exists())
            self.later()
        self.assertEqual((self.notes, list(self.book.iterdir())), ([], []))

    def test_emptied_place_and_read_only_folder(self):
        for area in ("temp", "jobs"):
            shutil.rmtree(self.leftover(area))
        tmp.sweep(self.notes.append)
        old = self.leftover("jobs")
        for d in (old / "work/closed/inner", self.user / "closed"):
            d.mkdir(parents=True)
            (d / "file").touch()
            d.chmod(0o500)
        (old / "work/closed/link").symlink_to(self.user / "closed")
        self.later()
        with tmp.directory() as work:
            (work / "closed").mkdir()
            (work / "closed/file").touch()
            (work / "closed").chmod(0o500)
        self.assertFalse(old.exists() or work.exists())
        self.assertTrue((self.user / "closed/file").exists() and not (self.user / "closed").stat().st_mode & 0o200)
        (self.user / "closed").chmod(0o700)
        self.assertEqual((self.notes, list(self.book.iterdir())), ([], []))

    def test_changed_owner(self):
        old = self.leftover()
        real, inode = os.fstat, old.stat().st_ino
        def foreign(fd):
            info = real(fd)
            if info.st_ino == inode:
                return mock.Mock(st_uid=os.getuid() + 1, st_mode=info.st_mode, st_dev=info.st_dev, st_ino=inode)
            return info
        with mock.patch.object(os, "fstat", foreign):
            self.later()
        self.assertTrue((old / "work/mine").exists())
        self.assertEqual(self.notes, [tmp.WARNING])

    def test_hostile_list(self):
        old = self.leftover()
        token, = self.book.iterdir()
        data = json.loads(token.read_text())
        other = self.leftover()
        for name in (str(self.user), "..", ".", "../user", "dir/../user", self.user.name, self.home.name, [], None):
            data[2] = name
            token.write_text(json.dumps(data))
            self.later()
            self.assertTrue(all(d.exists() for d in (self.home, self.user, old)))
        for broken in (b"{", b"[]" * 999, b"\xff", b"null"):
            token.write_bytes(broken)
            self.later()
        token.unlink()
        token.symlink_to(old / tmp.MARKER)
        self.later()
        self.assertTrue((old / "work/mine").exists() and token.is_symlink())
        self.assertTrue(other.is_dir())
        self.assertEqual(self.notes, [tmp.WARNING] * 14)


if __name__ == "__main__":
    unittest.main()
