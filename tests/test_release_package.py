"""Local registry preflight, archive safety and reproducible output."""
import hashlib
import json
import sys
import tarfile
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch
from io import BytesIO, StringIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import package_robots
from package_robots import EXTRAS, FILES, MEDIA, ROOT, build, check_content, inputs, portable_text, publish_local, verify


class ReleasePackageTests(unittest.TestCase):
    def test_only_portable_files_and_reproducible_archive(self):
        name, files = inputs(ROOT)
        self.assertEqual(set(files), {*FILES, *EXTRAS})
        self.assertEqual(len(files), len(FILES) + len(EXTRAS))
        for key in ("OVERVIEW.md", "OVERVIEW.zh-CN.md"):
            for term in ("launchWrap", "PreToolUse", "runtime-grants", "Antigravity", "OpenCode"):
                self.assertIn(term, files[key].decode())
        data = build(name, files)
        self.assertEqual(data, build(name, dict(reversed(files.items()))))
        verify(data, name, files)
        with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
            self.assertTrue(all(item.isfile() and item.name.startswith(name + "/") for item in archive))
        modified = {**files, "runtime-grants/member.json": b"{}"}
        with self.assertRaisesRegex(ValueError, "layout"):
            verify(build(name, modified), name, files)

    def test_reviewed_assets_and_public_documentation(self):
        _, files = inputs(ROOT)
        self.assertEqual(set(MEDIA), {str(f.relative_to(ROOT)) for f in (ROOT / "assets").glob("*.png")})
        self.assertTrue({"README.md", "README.zh-CN.md", "docs/acceptance.md",
                         "tools/patch_composer_picker.py", "tools/patch_native_settings.py",
                         "tools/settings_visibility.cjs", *MEDIA}.issubset(files))
        for filename in MEDIA:
            with self.subTest(filename=filename), self.assertRaisesRegex(ValueError, "unreviewed"):
                check_content(filename, files[filename] + b"changed")
        with self.assertRaises(ValueError):
            check_content("outside.png", files["assets/robots.png"])

    def test_release_checksums_cover_all_downloads(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            with patch.object(package_robots, "ROOT", root), patch.object(package_robots, "inputs", return_value=inputs(ROOT)):
                with redirect_stdout(StringIO()):
                    package_robots.main()
            dist = root / "dist"
            checksums = (dist / "SHA256SUMS").read_text().splitlines()
            archive, = dist.glob("*.tar.gz")
            self.assertEqual([line.split()[1] for line in checksums],
                             [archive.name, "README.md", "README.zh-CN.md", "robots-cover.png"])
            self.assertEqual((dist / (archive.name + ".sha256")).read_text(), checksums[0] + "\n")
            for line in checksums:
                digest, filename = line.split()
                self.assertEqual(hashlib.sha256((dist / filename).read_bytes()).hexdigest(), digest)

    def test_listing_install_commands_and_empty_content_are_rejected(self):
        for name in ("OVERVIEW.md", "OVERVIEW.zh-CN.md"):
            for text in ("", "<!-- hidden -->", "paseo plugin add .", "npm install", "NPM   i package"):
                with self.subTest(name=name, text=text), self.assertRaises(ValueError):
                    portable_text(name, text.encode())

    def test_private_content_fails_before_output_and_is_not_echoed(self):
        paths = ["/" + part for part in ("Users/example/demo", "home/example/private", "private/tmp/local")]
        hosts = ["https://" + address + "/test" for address in (
            ".".join(("192", "168", "1", "5")), ".".join(("10", "2", "3", "4")),
            ".".join(("172", "31", "9", "8")), "[fd42" + "::1]")]
        for sample in (*paths, *hosts, "https://" + "example:private" + "@invalid.invalid/", "ghp_" + "X"*28,
                       "Bearer sk-" + "Y"*32, "-----BEGIN " + "PRIVATE KEY-----",
                       '{"api_key":"' + "Z"*24 + '"}', "-".join(("01234567","1111","2222","3333","0123456789ab"))):
            with self.subTest(sample=sample[:4]), self.assertRaises(ValueError) as err:
                portable_text("sample", sample.encode())
            self.assertNotIn(sample, str(err.exception))

    def test_output_symlink_and_mismatched_lockfile_fail_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            destination = root / "outside"
            destination.write_text("intact")
            link = root / "package"
            link.symlink_to(destination)
            with self.assertRaisesRegex(ValueError, "symlink"):
                publish_local(link, b"update")
            self.assertEqual(destination.read_text(), "intact")
            for filename in (*FILES, *EXTRAS):
                path = root / filename
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes((ROOT / filename).read_bytes())
            lockfile = root / "package-lock.json"
            lock = json.loads(lockfile.read_bytes())
            lock["packages"][""]["version"] = "0.0.0"
            lockfile.write_text(json.dumps(lock))
            with self.assertRaisesRegex(ValueError, "metadata"):
                inputs(root)
            candidate = root / "index.server.ts"
            candidate.unlink()
            candidate.symlink_to(destination)
            with self.assertRaisesRegex(ValueError, "non-canonical"):
                inputs(root)
