"""Guard tested native versions without silently accepting an unverified upgrade."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "launcher"))
from main import verify_codex_version
from policy import Denied


class CodexVersionTests(unittest.TestCase):
    def test_original_tested_version_remains_supported(self):
        verify_codex_version(b"codex-cli 0.173.0")

    def test_installed_patch_version_reaches_protocol_validation(self):
        verify_codex_version(b"codex-cli 0.177.4")

    def test_unverified_versions_report_actual_and_tested_versions(self):
        for version in [b"codex-cli 0.177.5", b"codex-cli 0.178.0", b"codex-cli 0.177.4-custom", b"invalid"]:
            with self.subTest(version=version), self.assertRaises(Denied) as error:
                verify_codex_version(version)
            self.assertIn(repr(version.decode()), str(error.exception))
            self.assertIn("tested 0.173.0, 0.177.4", str(error.exception))
