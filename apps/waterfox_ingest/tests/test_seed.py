"""The seed: one archive becomes one profile, and what it refuses.

No browser and no root are needed: the tests hand the extracted files to the
current user, which is the same ownership the unit gives to 1000:1000 on the host.
The refusal cases are the archive's own surface -- an outside member, a link, a
profile that is already live -- because that archive is operator-supplied.
"""

from __future__ import annotations

import io
import os
import stat
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from apps.waterfox_ingest import seed as seeder


def an_archive(path: Path, entries: dict[str, bytes | None]) -> Path:
    """Write a gzip tar with ``entries``; a ``None`` value is a directory."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with tarfile.open(path, "w:gz") as tar:
        for name, payload in entries.items():
            info = tarfile.TarInfo(name)
            if payload is None:
                info.type = tarfile.DIRTYPE
                info.mode = 0o700
                tar.addfile(info)
            else:
                info.size = len(payload)
                info.mode = 0o600
                tar.addfile(info, io.BytesIO(payload))
    return path


class SeedTests(unittest.TestCase):
    def setUp(self) -> None:
        self._work = tempfile.TemporaryDirectory()
        self.addCleanup(self._work.cleanup)
        self.root = Path(self._work.name) / "waterfox-profile"
        self.archive = self.root.parent / "seed.tar.gz"

    def seed(self, entries: dict[str, bytes | None]) -> dict:
        an_archive(self.archive, entries)
        return seeder.seed(
            self.archive,
            self.root,
            uid=os.getuid(),
            gid=os.getgid(),
        )

    def test_the_profile_and_the_marker_land_once(self) -> None:
        details = self.seed(
            {
                "profile": None,
                "profile/places.sqlite": b"places",
                "profile/signedInUser.json": b"{}",
                "profile/logins.json": b"{}",
                "profile/key4.db": b"key4",
                "profile/cert9.db": b"cert9",
            }
        )
        profile = self.root / "profile"
        self.assertTrue((profile / "places.sqlite").is_file())
        self.assertTrue((profile / "key4.db").is_file())
        self.assertTrue((self.root / ".seeded").is_file())
        self.assertEqual(details["files"], 6)  # five copies plus user.js
        # The unit deletes the archive after a successful run; the module never does.
        self.assertTrue(self.archive.exists())

    def test_user_js_carries_the_reviewed_prefs(self) -> None:
        self.seed({"profile": None, "profile/places.sqlite": b"places"})
        prefs = (self.root / "profile" / "user.js").read_text(encoding="utf-8")
        self.assertIn('user_pref("services.sync.engine.history", true);', prefs)
        self.assertIn('user_pref("services.sync.engine.passwords", false);', prefs)
        self.assertIn('user_pref("network.proxy.http", "10.89.73.2");', prefs)

    def test_the_profile_is_private_to_the_browser_user(self) -> None:
        self.seed({"profile": None, "profile/places.sqlite": b"places"})
        profile = self.root / "profile"
        self.assertEqual(stat.S_IMODE(os.stat(profile).st_mode), 0o700)
        for name in ("places.sqlite", "user.js"):
            path = profile / name
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600, name)
            self.assertEqual(os.stat(path).st_uid, os.getuid(), name)

    def test_an_already_seeded_profile_is_refused(self) -> None:
        self.seed({"profile": None, "profile/places.sqlite": b"places"})
        self.assertTrue(self.archive.exists())
        with self.assertRaisesRegex(seeder.SeedError, "already seeded"):
            seeder.seed(self.archive, self.root, uid=os.getuid(), gid=os.getgid())

    def test_a_member_outside_profile_is_refused_and_nothing_lands(self) -> None:
        an_archive(self.archive, {"profile": None, "evil.txt": b"nope"})
        with self.assertRaisesRegex(seeder.SeedError, "outside profile/"):
            seeder.seed(self.archive, self.root, uid=os.getuid(), gid=os.getgid())
        self.assertFalse((self.root / "profile").exists())
        self.assertFalse((self.root / ".seeded").exists())

    def test_a_traversing_member_is_refused(self) -> None:
        an_archive(self.archive, {"profile": None, "profile/../evil": b"nope"})
        with self.assertRaisesRegex(seeder.SeedError, "climbs out"):
            seeder.seed(self.archive, self.root, uid=os.getuid(), gid=os.getgid())
        self.assertFalse(self.root.joinpath("evil").exists())

    def test_a_link_member_is_refused(self) -> None:
        path = self.archive
        path.parent.mkdir(parents=True, exist_ok=True)
        with tarfile.open(path, "w:gz") as tar:
            directory = tarfile.TarInfo("profile")
            directory.type = tarfile.DIRTYPE
            tar.addfile(directory)
            link = tarfile.TarInfo("profile/link")
            link.type = tarfile.SYMTYPE
            link.linkname = "/etc/passwd"
            tar.addfile(link)
        with self.assertRaisesRegex(seeder.SeedError, "link"):
            seeder.seed(path, self.root, uid=os.getuid(), gid=os.getgid())
        self.assertFalse((self.root / "profile").exists())

    def test_a_credential_set_without_cert9_is_refused(self) -> None:
        # NSS opens key4.db and cert9.db together; without cert9 the login
        # manager cannot decrypt the FxA entry and the browser starts signed out.
        an_archive(
            self.archive,
            {
                "profile": None,
                "profile/places.sqlite": b"places",
                "profile/signedInUser.json": b"{}",
                "profile/logins.json": b"{}",
                "profile/key4.db": b"key4",
            },
        )
        with self.assertRaisesRegex(seeder.SeedError, "cert9.db"):
            seeder.seed(self.archive, self.root, uid=os.getuid(), gid=os.getgid())
        self.assertFalse((self.root / "profile").exists())

    def test_an_archive_without_a_profile_directory_is_refused(self) -> None:
        an_archive(self.archive, {"profile": b"not a directory"})
        with self.assertRaisesRegex(seeder.SeedError, "no profile/ directory"):
            seeder.seed(self.archive, self.root, uid=os.getuid(), gid=os.getgid())

    def test_a_missing_archive_is_refused(self) -> None:
        with self.assertRaisesRegex(seeder.SeedError, "not a readable tar"):
            seeder.seed(self.archive, self.root, uid=os.getuid(), gid=os.getgid())


class SeedMainTests(unittest.TestCase):
    def setUp(self) -> None:
        self._work = tempfile.TemporaryDirectory()
        self.addCleanup(self._work.cleanup)
        self.root = Path(self._work.name) / "waterfox-profile"
        self.archive = self.root.parent / "seed.tar.gz"

    def run_main(self) -> tuple[int, str]:
        output = io.StringIO()
        with redirect_stdout(output):
            code = seeder.main(
                [
                    "--archive",
                    str(self.archive),
                    "--profile",
                    str(self.root),
                    "--uid",
                    str(os.getuid()),
                    "--gid",
                    str(os.getgid()),
                ]
            )
        return code, output.getvalue()

    def test_a_good_archive_is_seeded_and_logged(self) -> None:
        an_archive(self.archive, {"profile": None, "profile/places.sqlite": b"places"})
        code, output = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn('"event": "seeded"', output)

    def test_a_refusal_exits_three_and_names_the_member_it_refused(self) -> None:
        an_archive(self.archive, {"profile": None, "evil.txt": b"nope"})
        code, output = self.run_main()
        self.assertEqual(code, seeder.EXIT_REFUSED)
        self.assertIn('"event": "refused"', output)
        self.assertIn("evil.txt", output)


if __name__ == "__main__":
    unittest.main()
