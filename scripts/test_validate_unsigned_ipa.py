#!/usr/bin/env python3
"""Self-test for the unsigned IPA validator's payload layout checks."""

import os
import plistlib
import struct
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import validate_unsigned_ipa as validator  # noqa: E402

CPU_TYPE_ARM64 = 0x0100000C
LC_BUILD_VERSION = 0x32
LC_VERSION_MIN_IPHONEOS = 0x25
LC_LOAD_DYLIB = 0x0C
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_CODE_SIGNATURE = 0x1D


def _encode_version(major, minor, patch=0):
    return ((major & 0xFFFF) << 16) | ((minor & 0xFF) << 8) | (patch & 0xFF)


def _version_min_iphoneos_cmd(major=16, minor=4):
    return struct.pack("<IIII", LC_VERSION_MIN_IPHONEOS, 16, _encode_version(major, minor), _encode_version(26, 2))


def _build_version_cmd(platform=2, major=16, minor=4, patch=0):
    return struct.pack(
        "<IIIIII",
        LC_BUILD_VERSION,
        24,
        platform,
        _encode_version(major, minor, patch),
        _encode_version(26, 2),
        0,
    )


def _dylib_cmd(cmd, name):
    raw = name.encode("utf-8") + b"\x00"
    cmdsize = 24 + len(raw)
    pad = (-cmdsize) % 8
    return struct.pack("<IIIIII", cmd, cmdsize + pad, 24, 0, 0, 0) + raw + b"\x00" * pad


def _code_signature_cmd():
    return struct.pack("<IIII", LC_CODE_SIGNATURE, 16, 0, 0)


def make_thin_macho(
    cputype=CPU_TYPE_ARM64,
    cpusubtype=0,
    platform=2,
    minos=(16, 4),
    deps=(),
    weak_deps=(),
    code_signature=False,
    version_min=False,
):
    if version_min:
        cmds = [_version_min_iphoneos_cmd(*minos)]
    else:
        cmds = [_build_version_cmd(platform, *minos)]
    cmds += [_dylib_cmd(LC_LOAD_DYLIB, dep) for dep in deps]
    cmds += [_dylib_cmd(LC_LOAD_WEAK_DYLIB, dep) for dep in weak_deps]
    if code_signature:
        cmds.append(_code_signature_cmd())
    body = b"".join(cmds)
    header = struct.pack("<IiiIIIII", 0xFEEDFACF, cputype, cpusubtype, 2, len(cmds), len(body), 0, 0)
    return header + body


def make_fat_macho(slices):
    nfat = len(slices)
    header_size = 8 + 20 * nfat
    entries = b""
    body = b""
    offset = header_size
    for cputype, cpusubtype, data in slices:
        entries += struct.pack(">iiIII", cputype, cpusubtype, offset, len(data), 2)
        body += data
        offset += len(data)
    return struct.pack(">II", 0xCAFEBABE, nfat) + entries + body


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


class MachOFallbackTest(unittest.TestCase):
    def _run_ipa(self, tmp, binary_bytes, extra_members=()):
        ipa = os.path.join(tmp, "test.ipa")
        with zipfile.ZipFile(ipa, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("Payload/", b"")
            zf.writestr("Payload/Minis.app/", b"")
            info = {
                "CFBundleIdentifier": "com.openminis.app",
                "CFBundleExecutable": "Minis",
                "CFBundlePackageType": "APPL",
                "CFBundleSupportedPlatforms": ["iPhoneOS"],
                "DTPlatformName": "iphoneos",
                "MinimumOSVersion": "16.4",
                "CFBundleShortVersionString": "1.0",
            }
            zf.writestr("Payload/Minis.app/Info.plist", plistlib.dumps(info))
            zf.writestr("Payload/Minis.app/Minis", binary_bytes)
            for name, data in extra_members:
                zf.writestr(name, data)
        args = validator.argparse.Namespace(
            ipa=ipa,
            expected_deployment_target="16.4",
            repo_root=tmp,
        )
        with mock.patch.object(validator.shutil, "which", return_value=None):
            v = validator.Validator(args)
            v.run()
        return {name: (ok, detail) for name, ok, detail in v.checks}

    def test_thin_arm64_binary_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_ipa(tmp, make_thin_macho(deps=("/usr/lib/libSystem.B.dylib",)))
            ok, detail = checks["Main executable: architecture"]
            self.assertTrue(ok, detail)
            self.assertIn("archs=arm64", detail)
            self.assertIn("cputype=0x0100000c", detail)
            self.assertIn("subtype=0x00000000", detail)
            self.assertIn("source=python-fallback", detail)
            ok, detail = checks["Main executable: iOS device platform"]
            self.assertTrue(ok, detail)
            self.assertIn("platform=2 (iOS)", detail)
            self.assertIn("minos=16.4", detail)
            self.assertIn("source=python-fallback", detail)
            ok, detail = checks["Main binary has arm64"]
            self.assertTrue(ok, detail)
            ok, detail = checks["Dylib dependencies resolve or are embedded"]
            self.assertTrue(ok, detail)
            self.assertIn("1 dependencies checked", detail)
            ok, detail = checks["Main app is unsigned (codesign)"]
            self.assertTrue(ok, detail)
            self.assertIn("source=python-fallback", detail)

    def test_version_min_iphoneos_command_is_read(self):
        info = validator.macho_parse_bytes(make_thin_macho(version_min=True))
        self.assertEqual(info["platform"], "2")
        self.assertEqual(info["minos"], "16.4")
        self.assertEqual(info["archs"], ["arm64"])

    def test_fat_binary_with_two_slices_passes(self):
        fat = make_fat_macho(
            [
                (CPU_TYPE_ARM64, 0, make_thin_macho(cpusubtype=0)),
                (CPU_TYPE_ARM64, 2, make_thin_macho(cpusubtype=2)),
            ]
        )
        info = validator.macho_parse_bytes(fat)
        self.assertTrue(info["fat"])
        self.assertEqual(info["archs"], ["arm64", "arm64e"])
        self.assertEqual(info["slices"][0]["cputype"], CPU_TYPE_ARM64)
        self.assertEqual(info["slices"][1]["cpusubtype"], 2)
        self.assertEqual(info["platform"], "2")
        self.assertEqual(len(info["slices"]), 2)
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_ipa(tmp, fat)
            ok, detail = checks["Main executable: architecture"]
            self.assertTrue(ok, detail)
            self.assertIn("archs=arm64,arm64e", detail)
            self.assertIn("source=python-fallback", detail)
            ok, detail = checks["Main executable: iOS device platform"]
            self.assertTrue(ok, detail)
            self.assertIn("platform=2 (iOS)", detail)

    def test_macos_platform_binary_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_ipa(tmp, make_thin_macho(platform=1))
            ok, detail = checks["Main executable: iOS device platform"]
            self.assertFalse(ok, detail)
            self.assertIn("platform=1 (macOS)", detail)
            self.assertIn("source=python-fallback", detail)
            checks = self._run_ipa(tmp, make_thin_macho(platform=7))
            ok, detail = checks["Main executable: iOS device platform"]
            self.assertFalse(ok, detail)
            self.assertIn("platform=7 (iOS Simulator)", detail)

    def test_binary_with_code_signature_command_fails(self):
        data = make_thin_macho(code_signature=True)
        info = validator.macho_parse_bytes(data)
        self.assertTrue(info["code_signature"])
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_ipa(tmp, data)
            ok, detail = checks["Main app is unsigned (codesign)"]
            self.assertFalse(ok, detail)
            self.assertIn("status=signed", detail)
            self.assertIn("LC_CODE_SIGNATURE", detail)
            self.assertIn("source=python-fallback", detail)

    def test_truncated_header_fails(self):
        data = make_thin_macho()
        with self.assertRaises(validator.MachOError):
            validator.macho_parse_bytes(data[:20])
        with self.assertRaises(validator.MachOError):
            validator.macho_parse_bytes(data[:40])
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_ipa(tmp, data[:20])
            ok, detail = checks["Main executable: architecture"]
            self.assertFalse(ok, detail)
            self.assertIn("truncated", detail)
            self.assertIn("source=python-fallback", detail)
            ok, detail = checks["Main executable: iOS device platform"]
            self.assertFalse(ok, detail)
            ok, detail = checks["Main executable: dylib dependencies readable"]
            self.assertFalse(ok, detail)

    def test_code_signature_directory_in_nested_framework_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            checks = self._run_ipa(
                tmp,
                make_thin_macho(),
                extra_members=[
                    ("Payload/Minis.app/Frameworks/Foo.framework/_CodeSignature/CodeResources", b"sig"),
                ],
            )
            ok, detail = checks["No code signature directories or provisioning profiles in app"]
            self.assertFalse(ok, detail)
            self.assertIn("_CodeSignature", detail)
            ok, detail = checks["Main app is unsigned (codesign)"]
            self.assertFalse(ok, detail)
            self.assertIn("_CodeSignature", detail)
            self.assertIn("source=python-fallback", detail)

    def test_dependency_commands_are_parsed(self):
        data = make_thin_macho(
            deps=("/usr/lib/libSystem.B.dylib",),
            weak_deps=("@rpath/Foo.framework/Foo",),
        )
        info = validator.macho_parse_bytes(data)
        self.assertEqual(info["deps"], ["/usr/lib/libSystem.B.dylib", "@rpath/Foo.framework/Foo"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
