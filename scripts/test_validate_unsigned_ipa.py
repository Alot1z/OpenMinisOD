#!/usr/bin/env python3
"""Self-test for the unsigned IPA validator's payload layout checks."""

import os
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import validate_unsigned_ipa as validator  # noqa: E402


class PayloadLayoutTest(unittest.TestCase):
    def _run_validator(self, tmp, members):
        ipa = os.path.join(tmp, "test.ipa")
        with zipfile.ZipFile(ipa, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in members:
                if name.endswith("/"):
                    zf.writestr(zipfile.ZipInfo(name), b"")
                else:
                    zf.writestr(name, b"data")
        args = validator.argparse.Namespace(
            ipa=ipa,
            expected_deployment_target="16.4",
            repo_root=tmp,
        )
        v = validator.Validator(args)
        v.run()
        return {name: (ok, detail) for name, ok, detail in v.checks}

    def test_payload_with_trailing_slash_entry_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_validator(
                tmp,
                ["Payload/", "Payload/Minis.app/", "Payload/Minis.app/Info.plist"],
            )
            ok, detail = checks["Payload contains only Minis.app"]
            self.assertTrue(ok, detail)
            self.assertEqual(detail, "Payload children=Minis.app")
            ok, detail = checks["IPA top level contains only Payload"]
            self.assertTrue(ok, detail)
            self.assertEqual(detail, "top level=Payload")

    def test_payload_with_extra_bundle_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_validator(
                tmp,
                [
                    "Payload/",
                    "Payload/Minis.app/",
                    "Payload/Minis.app/Info.plist",
                    "Payload/Extra.app/",
                ],
            )
            ok, detail = checks["Payload contains only Minis.app"]
            self.assertFalse(ok, detail)
            self.assertIn("Extra.app", detail)

    def test_payload_with_stray_file_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_validator(
                tmp,
                [
                    "Payload/",
                    "Payload/Minis.app/",
                    "Payload/Minis.app/Info.plist",
                    "Payload/stray.txt",
                ],
            )
            ok, detail = checks["Payload contains only Minis.app"]
            self.assertFalse(ok, detail)
            self.assertIn("stray.txt", detail)

    def test_payload_with_extra_directory_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_validator(
                tmp,
                [
                    "Payload/",
                    "Payload/Minis.app/",
                    "Payload/Minis.app/Info.plist",
                    "Payload/ExtraDir/",
                ],
            )
            ok, detail = checks["Payload contains only Minis.app"]
            self.assertFalse(ok, detail)
            self.assertIn("ExtraDir", detail)

    def test_leading_slash_entry_is_rejected_as_unsafe(self):
        self.assertEqual(validator.zip_segments("/Payload/Minis.app/"), ["Payload", "Minis.app"])
        self.assertEqual(validator.zip_segments("Payload/"), ["Payload"])
        self.assertEqual(validator.zip_segments("Payload//"), ["Payload"])

    def test_absolute_path_entry_fails_as_unsafe(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_validator(tmp, ["/Payload/x.app"])
            ok, detail = checks["IPA has no unsafe paths"]
            self.assertFalse(ok, detail)
            self.assertIn("/Payload/x.app", detail)

    def test_leading_slash_payload_entry_fails_as_unsafe(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_validator(
                tmp,
                [
                    "Payload/",
                    "Payload/Minis.app/",
                    "Payload/Minis.app/Info.plist",
                    "/Payload/Minis.app/Extra.txt",
                ],
            )
            ok, detail = checks["IPA has no unsafe paths"]
            self.assertFalse(ok, detail)
            self.assertIn("/Payload/Minis.app/Extra.txt", detail)

    def test_parent_traversal_entry_fails_as_unsafe(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_validator(
                tmp,
                [
                    "Payload/",
                    "Payload/Minis.app/",
                    "Payload/Minis.app/Info.plist",
                    "../escape.txt",
                ],
            )
            ok, detail = checks["IPA has no unsafe paths"]
            self.assertFalse(ok, detail)
            self.assertIn("../escape.txt", detail)


if __name__ == "__main__":
    unittest.main(verbosity=2)
