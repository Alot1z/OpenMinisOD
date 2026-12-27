#!/usr/bin/env python3
"""Validate an unsigned iOS IPA made by the OpenMinisOD workflow.

This script fails (exit code 1) on any failed check. It writes a Markdown
report, an IPA file listing and a SHA-256 sidecar file.

It checks the bundle structure, Info.plists, device architecture and platform
of every Mach-O binary, dylib dependency resolution, extension bundle ids,
expected frameworks, entitlement files, and that the main app and extensions
are unsigned.
"""

import argparse
import hashlib
import json
import os
import plistlib
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile

EXPECTED_MAIN_BUNDLE_ID = "com.openminis.app"
EXPECTED_EXTENSIONS = {
    "MinisShare.appex": "com.openminis.app.ShareExtension",
    "AgentWidgetExtension.appex": "com.openminis.app.AgentWidget",
    "MinisFileProvider.appex": "com.openminis.app.FileProvider",
}
EXPECTED_FRAMEWORKS = [
    "FFmpeg.framework",
    "libavcodec.framework",
    "libavformat.framework",
    "libavutil.framework",
    "libavfilter.framework",
    "libswresample.framework",
    "libswscale.framework",
    "llama.framework",
    "RealTimeCutVADCXXLibrary.framework",
]
SOURCE_ENTITLEMENTS = [
    "src/ios/Minis.entitlements",
    "src/ios/ShareExtension/ShareExtension.entitlements",
    "src/ios/AgentWidget/AgentWidget.entitlements",
    "src/ios/FileProvider/FileProvider.entitlements",
]
IOS_PLATFORM = "2"  # LC_BUILD_VERSION platform value for iOS device

MACHO_MAGICS = {
    0xFEEDFACE: (False, "<"),
    0xCEFAEDFE: (False, ">"),
    0xFEEDFACF: (True, "<"),
    0xCFFAEDFE: (True, ">"),
}
MACHO_MAGIC_BYTES = {
    b"\xfe\xed\xfa\xce",
    b"\xce\xfa\xed\xfe",
    b"\xfe\xed\xfa\xcf",
    b"\xcf\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
    b"\xca\xfe\xba\xbf",
    b"\xbf\xba\xfe\xca",
}
FAT_MAGIC = 0xCAFEBABE
FAT_MAGIC_64 = 0xCAFEBABF
LC_LOAD_DYLIB = 0x0C
LC_ID_DYLIB = 0x0D
LC_LOAD_WEAK_DYLIB = 0x80000018
LC_REEXPORT_DYLIB = 0x8000001F
LC_LAZY_LOAD_DYLIB = 0x20
LC_LOAD_UPWARD_DYLIB = 0x80000023
DYLIB_DEPENDENCY_COMMANDS = {
    LC_LOAD_DYLIB,
    LC_LOAD_WEAK_DYLIB,
    LC_REEXPORT_DYLIB,
    LC_LAZY_LOAD_DYLIB,
    LC_LOAD_UPWARD_DYLIB,
}
LC_CODE_SIGNATURE = 0x1D
LC_VERSION_MIN_MACOSX = 0x24
LC_VERSION_MIN_IPHONEOS = 0x25
LC_VERSION_MIN_TVOS = 0x2F
LC_VERSION_MIN_WATCHOS = 0x30
LC_BUILD_VERSION = 0x32
VERSION_MIN_PLATFORMS = {
    LC_VERSION_MIN_MACOSX: "1",
    LC_VERSION_MIN_IPHONEOS: IOS_PLATFORM,
    LC_VERSION_MIN_TVOS: "3",
    LC_VERSION_MIN_WATCHOS: "4",
}
PLATFORM_NAMES = {
    "1": "macOS",
    "2": "iOS",
    "3": "tvOS",
    "4": "watchOS",
    "5": "bridgeOS",
    "6": "macCatalyst",
    "7": "iOS Simulator",
    "8": "tvOS Simulator",
    "9": "watchOS Simulator",
    "10": "driverKit",
    "11": "visionOS",
    "12": "visionOS Simulator",
}
CPU_TYPE_X86 = 7
CPU_TYPE_X86_64 = 0x01000007
CPU_TYPE_ARM = 12
CPU_TYPE_ARM64 = 0x0100000C
CPU_TYPE_ARM64_32 = 0x0200000C
CPU_SUBTYPE_MASK = 0x00FFFFFF
ARM_SUBTYPE_NAMES = {
    0: "arm",
    5: "armv4t",
    6: "armv6",
    7: "armv5",
    8: "armv7",
    9: "armv7f",
    10: "armv7s",
    11: "armv7k",
    12: "armv8",
}


class MachOError(Exception):
    """Malformed, truncated or contradictory Mach-O data."""


FAIL_CLOSED_MARKERS = (
    "malformed",
    "truncated",
    "contradictory",
    "not a mach-o",
    "cannot parse",
    "parse failed",
    "error=",
    "status=unknown",
    "status=malformed",
)


def is_failed_closed(detail):
    text = str(detail).lower()
    return any(marker in text for marker in FAIL_CLOSED_MARKERS)


def cpu_arch_name(cputype, cpusubtype):
    cputype &= 0xFFFFFFFF
    subtype = cpusubtype & CPU_SUBTYPE_MASK
    if cputype == CPU_TYPE_ARM64:
        return {0: "arm64", 1: "arm64", 2: "arm64e"}.get(subtype, "arm64_subtype_0x%x" % subtype)
    if cputype == CPU_TYPE_ARM64_32:
        return "arm64_32"
    if cputype == CPU_TYPE_ARM:
        return ARM_SUBTYPE_NAMES.get(subtype, "arm_subtype_%d" % subtype)
    if cputype == CPU_TYPE_X86_64:
        return {3: "x86_64", 8: "x86_64h"}.get(subtype, "x86_64_subtype_%d" % subtype)
    if cputype == CPU_TYPE_X86:
        return "i386"
    return "cputype_0x%x_subtype_0x%x" % (cputype, cpusubtype & 0xFFFFFFFF)


def macho_version_text(raw):
    major = (raw >> 16) & 0xFFFF
    minor = (raw >> 8) & 0xFF
    patch = raw & 0xFF
    if patch:
        return "%d.%d.%d" % (major, minor, patch)
    return "%d.%d" % (major, minor)


def parse_thin_macho(data, offset, size, label):
    """Parse one thin Mach-O slice from real bytes. Raises MachOError on bad data."""
    if offset < 0 or size <= 0 or offset + size > len(data):
        raise MachOError("%s: slice offset %d size %d is outside the file (%d bytes)" % (label, offset, size, len(data)))
    chunk = data[offset:offset + size]
    if len(chunk) < 4:
        raise MachOError("%s: truncated Mach-O header (%d bytes)" % (label, len(chunk)))
    magic = struct.unpack_from("<I", chunk, 0)[0]
    if magic not in MACHO_MAGICS:
        raise MachOError("%s: not a Mach-O magic (0x%08x)" % (label, magic))
    is64, endian = MACHO_MAGICS[magic]
    header_size = 32 if is64 else 28
    if len(chunk) < header_size:
        raise MachOError("%s: truncated Mach-O header (%d bytes, need %d)" % (label, len(chunk), header_size))
    if is64:
        cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags, reserved = struct.unpack_from(endian + "iiIIIII", chunk, 4)
    else:
        cputype, cpusubtype, filetype, ncmds, sizeofcmds, flags = struct.unpack_from(endian + "iiIIII", chunk, 4)
    if bool(cputype & 0x01000000) != is64:
        raise MachOError(
            "%s: contradictory header: %s-bit magic with cputype 0x%08x"
            % (label, "64" if is64 else "32", cputype & 0xFFFFFFFF)
        )
    if ncmds < 1:
        raise MachOError("%s: Mach-O header has no load commands" % label)
    if ncmds > 4096:
        raise MachOError("%s: Mach-O header claims %d load commands" % (label, ncmds))
    if sizeofcmds < 8:
        raise MachOError("%s: Mach-O header load command area is empty" % label)
    if header_size + sizeofcmds > len(chunk):
        raise MachOError("%s: load commands extend past the end of the binary (truncated)" % label)
    pos = header_size
    end = header_size + sizeofcmds
    align = 8 if is64 else 4
    platforms = []
    minos_values = []
    deps = []
    has_code_signature = False
    for index in range(ncmds):
        if pos + 8 > end:
            raise MachOError("%s: load command %d header is truncated" % (label, index))
        cmd, cmdsize = struct.unpack_from(endian + "II", chunk, pos)
        if cmdsize < 8:
            raise MachOError("%s: load command %d (0x%x) has invalid size %d" % (label, index, cmd, cmdsize))
        if cmdsize % align != 0:
            raise MachOError(
                "%s: load command %d (0x%x) size %d is not %d-byte aligned" % (label, index, cmd, cmdsize, align)
            )
        if pos + cmdsize > end:
            raise MachOError("%s: load command %d (0x%x) extends past sizeofcmds" % (label, index, cmd))
        if cmd == LC_BUILD_VERSION:
            if cmdsize < 24:
                raise MachOError("%s: LC_BUILD_VERSION command is too small (%d bytes)" % (label, cmdsize))
            platform, minos_raw, sdk_raw, ntools = struct.unpack_from(endian + "IIII", chunk, pos + 8)
            platforms.append(str(platform))
            minos_values.append(macho_version_text(minos_raw))
        elif cmd in VERSION_MIN_PLATFORMS:
            if cmdsize < 16:
                raise MachOError("%s: version-min load command 0x%x is too small (%d bytes)" % (label, cmd, cmdsize))
            version_raw, sdk_raw = struct.unpack_from(endian + "II", chunk, pos + 8)
            platforms.append(VERSION_MIN_PLATFORMS[cmd])
            minos_values.append(macho_version_text(version_raw))
        elif cmd == LC_CODE_SIGNATURE:
            if cmdsize < 16:
                raise MachOError("%s: LC_CODE_SIGNATURE command is too small (%d bytes)" % (label, cmdsize))
            has_code_signature = True
        elif cmd in DYLIB_DEPENDENCY_COMMANDS:
            if cmdsize < 24:
                raise MachOError("%s: dylib load command 0x%x is too small (%d bytes)" % (label, cmd, cmdsize))
            name_offset = struct.unpack_from(endian + "I", chunk, pos + 8)[0]
            if name_offset < 24 or name_offset >= cmdsize:
                raise MachOError("%s: dylib load command 0x%x has invalid name offset %d" % (label, cmd, name_offset))
            raw = chunk[pos + name_offset:pos + cmdsize]
            nul = raw.find(b"\x00")
            if nul < 0:
                raise MachOError("%s: dylib load command 0x%x name is not NUL terminated" % (label, cmd))
            try:
                dep = raw[:nul].decode("utf-8")
            except UnicodeDecodeError:
                raise MachOError("%s: dylib load command 0x%x name is not UTF-8" % (label, cmd))
            if not dep:
                raise MachOError("%s: dylib load command 0x%x has an empty name" % (label, cmd))
            deps.append(dep)
        pos += cmdsize
    if pos != end:
        raise MachOError("%s: load commands end at %d, header says %d (contradictory sizeofcmds)" % (label, pos, end))
    if platforms:
        unique = sorted(set(platforms))
        if len(unique) != 1:
            names = ", ".join("%s (%s)" % (p, PLATFORM_NAMES.get(p, "unknown")) for p in unique)
            raise MachOError("%s: contradictory platform load commands: %s" % (label, names))
        platform = unique[0]
    else:
        platform = None
    minos_unique = sorted(set(minos_values))
    if len(minos_unique) > 1:
        raise MachOError("%s: contradictory minimum OS load commands: %s" % (label, ", ".join(minos_unique)))
    minos = minos_unique[0] if minos_unique else None
    return {
        "arch": cpu_arch_name(cputype, cpusubtype),
        "cputype": cputype & 0xFFFFFFFF,
        "cpusubtype": cpusubtype & 0xFFFFFFFF,
        "filetype": filetype,
        "ncmds": ncmds,
        "platform": platform,
        "minos": minos,
        "deps": deps,
        "code_signature": has_code_signature,
    }


def macho_parse_bytes(data):
    """Parse thin or fat Mach-O bytes. Raises MachOError on bad data."""
    if len(data) < 4:
        raise MachOError("file is too small for a Mach-O header (%d bytes)" % len(data))
    magic_be = struct.unpack_from(">I", data, 0)[0]
    if magic_be in (FAT_MAGIC, FAT_MAGIC_64):
        is64_fat = magic_be == FAT_MAGIC_64
        if len(data) < 8:
            raise MachOError("truncated fat Mach-O header")
        nfat = struct.unpack_from(">I", data, 4)[0]
        if nfat < 1 or nfat > 64:
            raise MachOError("fat Mach-O header has invalid slice count %d" % nfat)
        entry_size = 32 if is64_fat else 20
        table_end = 8 + nfat * entry_size
        if table_end > len(data):
            raise MachOError("fat Mach-O slice table is truncated")
        slices = []
        ranges = []
        for i in range(nfat):
            base = 8 + i * entry_size
            if is64_fat:
                cputype, cpusubtype, off, sz, align, reserved = struct.unpack_from(">iiQQII", data, base)
            else:
                cputype, cpusubtype, off, sz, align = struct.unpack_from(">iiIII", data, base)
            if sz <= 0:
                raise MachOError("fat Mach-O slice %d has zero size" % i)
            if off < table_end:
                raise MachOError("fat Mach-O slice %d overlaps the fat header (offset %d < %d)" % (i, off, table_end))
            if off + sz > len(data):
                raise MachOError(
                    "fat Mach-O slice %d extends past the end of the file (offset %d size %d, file %d bytes)"
                    % (i, off, sz, len(data))
                )
            inner = parse_thin_macho(data, off, sz, "fat slice %d" % i)
            if inner["cputype"] != (cputype & 0xFFFFFFFF) or (inner["cpusubtype"] & CPU_SUBTYPE_MASK) != (cpusubtype & CPU_SUBTYPE_MASK):
                raise MachOError("fat Mach-O slice %d cpu type/subtype does not match its inner Mach-O header" % i)
            ranges.append((off, off + sz))
            slices.append(inner)
        ordered = sorted(ranges)
        for (a_start, a_end), (b_start, b_end) in zip(ordered, ordered[1:]):
            if b_start < a_end:
                raise MachOError("fat Mach-O slices overlap")
        is_fat = True
    else:
        slices = [parse_thin_macho(data, 0, len(data), "file")]
        is_fat = False
    platforms = sorted({s["platform"] for s in slices if s["platform"] is not None})
    if len(platforms) > 1:
        raise MachOError("contradictory platforms across fat slices: " + ", ".join(platforms))
    if platforms and all(s["platform"] is not None for s in slices):
        platform = platforms[0]
    else:
        platform = None
    minos_values = sorted({s["minos"] for s in slices if s["minos"] is not None})
    minos = ", ".join(minos_values) if minos_values else None
    deps = []
    for s in slices:
        for dep in s["deps"]:
            if dep not in deps:
                deps.append(dep)
    return {
        "fat": is_fat,
        "slices": slices,
        "archs": [s["arch"] for s in slices],
        "platform": platform,
        "minos": minos,
        "deps": deps,
        "code_signature": any(s["code_signature"] for s in slices),
    }


def fallback_codesign_class(path):
    """Prove unsigned state from real bytes: no LC_CODE_SIGNATURE and no _CodeSignature."""
    code_signature_dirs = []
    signed = []
    malformed = []
    scanned = []

    def inspect_file(full, label):
        try:
            with open(full, "rb") as fh:
                prefix = fh.read(4)
                if prefix not in MACHO_MAGIC_BYTES:
                    return
                data = prefix + fh.read()
        except OSError as e:
            malformed.append("cannot read %s: %s" % (label, e))
            return
        try:
            info = macho_parse_bytes(data)
        except MachOError as e:
            malformed.append("cannot parse Mach-O %s: %s" % (label, e))
            return
        scanned.append(label)
        if info["code_signature"]:
            signed.append(label)

    if os.path.isdir(path):
        for dirpath, dirnames, filenames in os.walk(path):
            dirnames.sort()
            for d in list(dirnames):
                if d == "_CodeSignature":
                    rel = os.path.relpath(os.path.join(dirpath, d), path)
                    code_signature_dirs.append(rel)
            for fname in sorted(filenames):
                full = os.path.join(dirpath, fname)
                inspect_file(full, os.path.relpath(full, path))
    elif os.path.isfile(path):
        inspect_file(path, os.path.basename(path))
    else:
        malformed.append("bundle path not found: " + path)
    if signed:
        return "signed", "source=python-fallback LC_CODE_SIGNATURE load command in: " + ", ".join(signed[:5])
    if code_signature_dirs:
        return "signed", "source=python-fallback _CodeSignature directory present: " + ", ".join(code_signature_dirs[:5])
    if malformed:
        return "malformed", "source=python-fallback " + "; ".join(malformed[:5])
    if not scanned:
        return "unknown", "source=python-fallback no Mach-O binary found under " + os.path.basename(path.rstrip("/"))
    return "unsigned", (
        "source=python-fallback no LC_CODE_SIGNATURE load command in %d Mach-O binaries and no _CodeSignature directory"
        % len(scanned)
    )


def run(cmd, timeout=120):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, (p.stdout or "") + (p.stderr or "")
    except FileNotFoundError:
        return 127, "command not found: " + cmd[0]
    except subprocess.TimeoutExpired:
        return 124, "timeout: " + " ".join(cmd)


def lipo_archs(path):
    rc, out = run(["lipo", "-archs", path])
    if rc != 0:
        return []
    return out.strip().split()


def macho_platform(path):
    """Return (platform, minos) from otool -l, or (None, None)."""
    rc, out = run(["otool", "-l", path])
    if rc != 0:
        return None, None
    lines = out.splitlines()
    platform = None
    minos = None
    for i, line in enumerate(lines):
        s = line.strip()
        if s == "cmd LC_BUILD_VERSION":
            for j in range(i + 1, min(i + 8, len(lines))):
                t = lines[j].strip()
                if t.startswith("platform "):
                    platform = t.split()[1]
                elif t.startswith("minos "):
                    minos = t.split()[1]
            if platform is not None:
                return platform, minos
        elif s == "cmd LC_VERSION_MIN_IPHONEOS":
            platform = IOS_PLATFORM
            for j in range(i + 1, min(i + 6, len(lines))):
                t = lines[j].strip()
                if t.startswith("version "):
                    minos = t.split()[1]
            return platform, minos
    return None, None


def otool_deps(path):
    rc, out = run(["otool", "-L", path])
    if rc != 0:
        return None
    deps = []
    lines = out.splitlines()
    for line in lines[1:]:
        s = line.strip()
        if not s:
            continue
        if s.endswith(":") and not s.startswith("/"):
            continue
        dep = s.split(" (compatibility version")[0].strip()
        if dep:
            deps.append(dep)
    return deps


def version_tuple(text):
    if not text:
        return None
    parts = re.findall(r"\d+", text)
    if not parts:
        return None
    return tuple(int(x) for x in parts[:3])


def dep_resolves(dep, app_dir, binary_path):
    if dep.startswith("/usr/lib/") or dep.startswith("/System/Library/"):
        return True, "system"
    frameworks_dir = os.path.join(app_dir, "Frameworks")
    if dep.startswith("@rpath/"):
        rel = dep[len("@rpath/"):]
        cand = os.path.join(frameworks_dir, rel)
        if os.path.exists(cand):
            return True, "embedded @rpath"
        return False, "missing embedded " + cand
    if dep.startswith("@executable_path/"):
        rel = dep[len("@executable_path/"):]
        cand = os.path.join(app_dir, rel)
        if os.path.exists(cand):
            return True, "executable path"
        return False, "missing " + cand
    if dep.startswith("@loader_path/"):
        rel = dep[len("@loader_path/"):]
        cand = os.path.join(os.path.dirname(binary_path), rel)
        if os.path.exists(cand):
            return True, "loader path"
        return False, "missing " + cand
    if dep.startswith("/"):
        return False, "absolute path outside the system: " + dep
    return False, "unresolved dependency: " + dep


def codesign_class(path):
    rc, out = run(["codesign", "-dv", "--verbose=4", path])
    text = out.strip()
    if "not signed at all" in text:
        return "unsigned", text
    if "Authority=" in text:
        return "signed", text
    if "Signature=adhoc" in text:
        return "adhoc", text
    if rc != 0:
        return "invalid-or-unsigned", text
    return "other", text


def zip_segments(name):
    """Split a zip member name into path segments, dropping empty parts."""
    return [part for part in name.split("/") if part]


def zip_top_level(names):
    """Return the sorted top-level entries of zip member names."""
    return sorted({segments[0] for n in names for segments in [zip_segments(n)] if segments})


def payload_children(names):
    """Return the sorted children directly under Payload/ in zip member names."""
    return sorted(
        {
            segments[1]
            for n in names
            for segments in [zip_segments(n)]
            if segments and segments[0] == "Payload" and len(segments) > 1
        }
    )


def extract_ipa(zf, dest):
    """Extract while preserving symlinks. Returns list of unsafe names."""
    unsafe = []
    for info in zf.infolist():
        name = info.filename
        if name.startswith("/") or ".." in name.split("/"):
            unsafe.append(name)
            continue
        target = os.path.join(dest, name)
        mode = (info.external_attr >> 16) & 0xFFFF
        if name.endswith("/"):
            os.makedirs(target, exist_ok=True)
            continue
        os.makedirs(os.path.dirname(target), exist_ok=True)
        data = zf.read(info)
        if (mode & 0o170000) == 0o120000 and data:
            link_to = data.decode("utf-8", "replace")
            if os.path.lexists(target):
                os.unlink(target)
            os.symlink(link_to, target)
        else:
            with open(target, "wb") as f:
                f.write(data)
    return unsafe


class Validator:
    def __init__(self, args):
        self.args = args
        self.checks = []
        self.ext_inventory = []
        self.fw_inventory = []
        self.dep_failures = []
        self.dep_checked = 0
        self.signing = []
        self.embedded_entitlement_files = []
        self.signature_artifacts = []
        self.source_entitlements = []
        self.sha256 = ""
        self.tool_usage = []
        self.macho_cache = {}
        self.zip_signature_names = []
        self.check_tool_sources = []
        self.binary_records = {}
        self.macho_evidence = []

    def check(self, name, ok, detail="", tool_source="python"):
        self.checks.append((name, bool(ok), detail))
        self.check_tool_sources.append((name, tool_source))
        print(("PASS " if ok else "FAIL ") + name + ((" - " + detail) if detail else ""))

    def note_tool(self, family, source):
        entry = (family, source)
        if entry not in self.tool_usage:
            self.tool_usage.append(entry)

    def macho_info(self, path):
        if path not in self.macho_cache:
            try:
                with open(path, "rb") as f:
                    self.macho_cache[path] = (macho_parse_bytes(f.read()), None)
            except (OSError, MachOError) as e:
                self.macho_cache[path] = (None, str(e))
        return self.macho_cache[path]

    def signing_state(self, path):
        if shutil.which("codesign"):
            status, text = codesign_class(path)
            self.note_tool("Code signature state (codesign)", "apple-tools")
            return status, text, "apple-tools"
        self.note_tool("Code signature state (codesign)", "python-fallback")
        status, text = fallback_codesign_class(path)
        return status, text, "python-fallback"

    def validate_binary(self, label, binary_path, require_arm64=True):
        exists = os.path.isfile(binary_path)
        self.check(label + ": executable exists", exists, binary_path if not exists else "")
        if not exists:
            return []
        rel = os.path.relpath(binary_path, self.app_dir) if binary_path.startswith(self.app_dir) else binary_path
        record = self.binary_records.setdefault(
            os.path.realpath(binary_path), {"label": label, "path": rel, "sources": {}}
        )
        if shutil.which("lipo"):
            archs = lipo_archs(binary_path)
            arch_source = "apple-tools"
            self.note_tool("Mach-O architecture slices (lipo)", arch_source)
            arch_detail = "archs=" + (",".join(archs) if archs else "unknown")
        else:
            info, err = self.macho_info(binary_path)
            arch_source = "python-fallback"
            self.note_tool("Mach-O architecture slices (lipo)", arch_source)
            if err:
                archs = []
                arch_detail = "archs=unknown source=python-fallback error=" + err
            else:
                archs = info["archs"]
                slice_text = "; ".join(
                    "%s (cputype=0x%08x, subtype=0x%08x)" % (s["arch"], s["cputype"], s["cpusubtype"])
                    for s in info["slices"]
                )
                arch_detail = "archs=" + ",".join(archs) + " slices=[" + slice_text + "] source=python-fallback"
        record["sources"]["architecture"] = arch_source
        self.check(
            label + ": architecture",
            bool(archs) and ("arm64" in archs if require_arm64 else True),
            arch_detail,
            arch_source,
        )
        if shutil.which("otool"):
            platform, minos = macho_platform(binary_path)
            platform_source = "apple-tools"
            self.note_tool("Mach-O platform and minimum OS (otool -l)", platform_source)
            platform_detail = "platform=" + str(platform) + " minos=" + str(minos)
        else:
            info, err = self.macho_info(binary_path)
            platform_source = "python-fallback"
            self.note_tool("Mach-O platform and minimum OS (otool -l)", platform_source)
            if err:
                platform, minos = None, None
                platform_detail = "platform=None minos=None source=python-fallback error=" + err
            else:
                platform, minos = info["platform"], info["minos"]
                pname = PLATFORM_NAMES.get(platform, "unknown") if platform is not None else "none"
                platform_detail = "platform=%s (%s) minos=%s source=python-fallback" % (platform, pname, minos)
        record["sources"]["platform"] = platform_source
        self.check(
            label + ": iOS device platform",
            platform == IOS_PLATFORM,
            platform_detail,
            platform_source,
        )
        if shutil.which("otool"):
            deps = otool_deps(binary_path)
            dep_source = "apple-tools"
            self.note_tool("Mach-O dylib dependencies (otool -L)", dep_source)
            dep_fail_detail = "otool -L failed"
        else:
            info, err = self.macho_info(binary_path)
            dep_source = "python-fallback"
            self.note_tool("Mach-O dylib dependencies (otool -L)", dep_source)
            deps = None if err else info["deps"]
            dep_fail_detail = "python-fallback Mach-O parse failed: " + err if err else "unreadable"
        record["sources"]["dependencies"] = dep_source
        if deps is None:
            self.check(label + ": dylib dependencies readable", False, dep_fail_detail, dep_source)
            return archs
        unresolved = []
        for dep in deps:
            ok, why = dep_resolves(dep, self.app_dir, binary_path)
            self.dep_checked += 1
            if not ok:
                unresolved.append(dep + " (" + why + ")")
        if unresolved:
            self.dep_failures.append((label, unresolved))
        return archs

    def run(self):
        args = self.args
        ipa = args.ipa
        self.ipa_size = os.path.getsize(ipa) if os.path.isfile(ipa) else 0
        if not os.path.isfile(ipa):
            self.check("IPA file exists", False, ipa)
            return
        self.check("IPA file exists", True, ipa)

        with open(ipa, "rb") as f:
            self.sha256 = hashlib.sha256(f.read()).hexdigest()

        with tempfile.TemporaryDirectory(prefix="ipa-validate-") as tmp:
            self.app_dir = os.path.join(tmp, "Payload", "Minis.app")
            try:
                zf = zipfile.ZipFile(ipa)
            except zipfile.BadZipFile as e:
                self.check("IPA is a valid zip", False, str(e))
                return
            with zf:
                bad = zf.testzip()
                self.check("IPA is a valid zip (CRC check)", bad is None, "bad member: " + str(bad) if bad else "ok")
                names = zf.namelist()
                top = zip_top_level(names)
                self.check("IPA top level contains only Payload", top == ["Payload"], "top level=" + ",".join(top))
                children = payload_children(names)
                self.check(
                    "Payload contains only Minis.app",
                    children == ["Minis.app"],
                    "Payload children=" + ",".join(children),
                )
                junk = [n for n in names if n.startswith("__MACOSX/") or n.endswith(".DS_Store")]
                self.check("IPA has no macOS metadata files", not junk, str(junk[:5]) if junk else "ok")
                self.zip_signature_names = [
                    n
                    for n in names
                    if n.startswith("Payload/Minis.app/") and "_CodeSignature" in zip_segments(n)
                ]
                unsafe = extract_ipa(zf, tmp)
                self.check("IPA has no unsafe paths", not unsafe, str(unsafe[:5]) if unsafe else "ok")

                self.listing_lines = []
                for info in zf.infolist():
                    self.listing_lines.append(f"{info.file_size:>12}  {info.filename}")

            # Main app
            self.check("Payload/Minis.app exists", os.path.isdir(self.app_dir), self.app_dir)
            if not os.path.isdir(self.app_dir):
                return
            self.validate_main_app()
            self.validate_extensions()
            self.validate_frameworks()
            self.validate_entitlements_and_signing()
            self.check(
                "Dylib dependencies resolve or are embedded",
                not self.dep_failures,
                f"{self.dep_checked} dependencies checked; failures=" + str(self.dep_failures[:5]) if self.dep_failures else f"{self.dep_checked} dependencies checked",
            )
            if getattr(self.args, "evidence_json", None):
                self.macho_evidence = self.collect_macho_evidence()

    def read_plist(self, label, path):
        if not os.path.isfile(path):
            self.check(label + ": Info.plist exists", False, path)
            return None
        try:
            with open(path, "rb") as f:
                pl = plistlib.load(f)
        except Exception as e:  # noqa: BLE001 - report any plist parse error
            self.check(label + ": Info.plist parses", False, str(e))
            return None
        self.check(label + ": Info.plist parses", isinstance(pl, dict), path)
        return pl if isinstance(pl, dict) else None

    def validate_main_app(self):
        app = self.app_dir
        label = "Main Minis.app"
        pl = self.read_plist(label, os.path.join(app, "Info.plist"))
        if pl is None:
            return
        bundle_id = pl.get("CFBundleIdentifier", "")
        self.main_bundle_id = bundle_id
        self.check("Main Info.plist bundle id", bundle_id == EXPECTED_MAIN_BUNDLE_ID, "got=" + str(bundle_id))
        executable = pl.get("CFBundleExecutable", "")
        self.check("Main Info.plist has executable", bool(executable), "CFBundleExecutable=" + str(executable))
        self.check(
            "Main Info.plist package type is APPL",
            pl.get("CFBundlePackageType") == "APPL",
            "got=" + str(pl.get("CFBundlePackageType")),
        )
        platforms = pl.get("CFBundleSupportedPlatforms", [])
        self.check(
            "Main Info.plist supported platform is iPhoneOS",
            isinstance(platforms, list) and "iPhoneOS" in platforms,
            "got=" + str(platforms),
        )
        self.check(
            "Main Info.plist DTPlatformName is iphoneos",
            str(pl.get("DTPlatformName", "")).startswith("iphoneos"),
            "got=" + str(pl.get("DTPlatformName")),
        )
        min_os = pl.get("MinimumOSVersion", "")
        self.main_min_os_text = min_os
        self.check(
            "Main Info.plist MinimumOSVersion matches deployment target",
            min_os == self.args.expected_deployment_target,
            f"got={min_os} expected={self.args.expected_deployment_target}",
        )
        self.main_min_os = version_tuple(min_os)
        self.main_version = pl.get("CFBundleShortVersionString", "")
        self.main_archs = []
        if executable:
            exe_path = os.path.join(app, executable)
            self.main_archs = self.validate_binary("Main executable", exe_path)
            self.check(
                "Main binary has arm64",
                "arm64" in self.main_archs,
                "archs=" + ",".join(self.main_archs),
            )

    def validate_extensions(self):
        app = self.app_dir
        label = "Extensions"
        plugins = os.path.join(app, "PlugIns")
        found = []
        if os.path.isdir(plugins):
            found = sorted(
                d for d in os.listdir(plugins)
                if d.endswith(".appex") and os.path.isdir(os.path.join(plugins, d))
            )
        expected = sorted(EXPECTED_EXTENSIONS.keys())
        self.check(
            label + " present: " + ", ".join(expected),
            found == expected,
            "found=" + (",".join(found) if found else "none"),
        )
        for name in expected:
            if name not in found:
                continue
            bundle = os.path.join(plugins, name)
            pl = self.read_plist(name, os.path.join(bundle, "Info.plist"))
            if pl is None:
                continue
            bid = pl.get("CFBundleIdentifier", "")
            want = EXPECTED_EXTENSIONS[name]
            self.check(name + ": bundle id", bid == want, "got=" + str(bid))
            self.check(
                name + ": bundle id has parent prefix",
                str(bid).startswith(EXPECTED_MAIN_BUNDLE_ID + "."),
                "got=" + str(bid),
            )
            exe = pl.get("CFBundleExecutable", "")
            self.check(name + ": Info.plist has executable", bool(exe), "CFBundleExecutable=" + str(exe))
            ext_min = pl.get("MinimumOSVersion", "")
            self.check(name + ": Info.plist has MinimumOSVersion", bool(ext_min), "got=" + str(ext_min))
            if self.main_min_os and version_tuple(ext_min) and version_tuple(ext_min) > self.main_min_os:
                self.check(name + ": minimum OS is not above the app", False, f"{ext_min} > {self.args.expected_deployment_target}")
            ext_version = pl.get("CFBundleShortVersionString", "")
            self.check(
                name + ": short version matches main app",
                ext_version == self.main_version,
                f"ext={ext_version} app={self.main_version}",
            )
            archs = []
            if exe:
                archs = self.validate_binary(name, os.path.join(bundle, exe))
            self.ext_inventory.append(
                {
                    "name": name,
                    "bundle_id": bid,
                    "executable": exe,
                    "archs": ",".join(archs),
                    "min_os": ext_min,
                    "version": ext_version,
                }
            )

    def validate_frameworks(self):
        app = self.app_dir
        fw_dir = os.path.join(app, "Frameworks")
        found = []
        if os.path.isdir(fw_dir):
            found = sorted(
                d for d in os.listdir(fw_dir)
                if d.endswith(".framework") and os.path.isdir(os.path.join(fw_dir, d))
            )
        missing = [f for f in EXPECTED_FRAMEWORKS if f not in found]
        self.check(
            "Expected frameworks present",
            not missing,
            "missing=" + ",".join(missing) if missing else f"{len(EXPECTED_FRAMEWORKS)} expected, {len(found)} found",
        )
        for name in found:
            bundle = os.path.join(fw_dir, name)
            pl = self.read_plist(name, os.path.join(bundle, "Info.plist"))
            if pl is None:
                continue
            bid = pl.get("CFBundleIdentifier", "")
            exe = pl.get("CFBundleExecutable", "")
            self.check(name + ": Info.plist has executable", bool(exe), "CFBundleExecutable=" + str(exe))
            archs = []
            if exe:
                archs = self.validate_binary("Framework " + name, os.path.join(bundle, exe))
            self.check(
                "Framework " + name + ": arm64",
                "arm64" in archs,
                "archs=" + (",".join(archs) if archs else "unknown"),
            )
            self.fw_inventory.append(
                {
                    "name": name,
                    "bundle_id": bid,
                    "executable": exe,
                    "archs": ",".join(archs),
                }
            )
        # Extra dylibs in Frameworks (for example embedded Swift runtime)
        extra_dylibs = []
        if os.path.isdir(fw_dir):
            extra_dylibs = sorted(
                d for d in os.listdir(fw_dir) if d.endswith(".dylib") and os.path.isfile(os.path.join(fw_dir, d))
            )
        for name in extra_dylibs:
            self.validate_binary("Dylib " + name, os.path.join(fw_dir, name))

    def validate_entitlements_and_signing(self):
        app = self.app_dir
        # Source entitlement files (inventory)
        for rel in SOURCE_ENTITLEMENTS:
            path = os.path.join(self.args.repo_root, rel)
            if not os.path.isfile(path):
                self.check("Source entitlement file exists: " + rel, False, path)
                continue
            try:
                with open(path, "rb") as f:
                    pl = plistlib.load(f)
                keys = sorted(pl.keys()) if isinstance(pl, dict) else []
                self.check("Source entitlement file parses: " + rel, isinstance(pl, dict), f"{len(keys)} keys")
                self.source_entitlements.append((rel, keys))
            except Exception as e:  # noqa: BLE001
                self.check("Source entitlement file parses: " + rel, False, str(e))

        for root, dirs, files in os.walk(app):
            for d in list(dirs):
                full = os.path.join(root, d)
                rel = os.path.relpath(full, app)
                if d == "_CodeSignature":
                    self.signature_artifacts.append(rel + "/")
            for f in files:
                full = os.path.join(root, f)
                rel = os.path.relpath(full, app)
                if f == "embedded.mobileprovision" or f.endswith(".mobileprovision"):
                    self.signature_artifacts.append(rel)
                if f.endswith(".xcent") or f.endswith(".entitlements"):
                    self.embedded_entitlement_files.append(rel)

        for name in self.zip_signature_names:
            rel = name[len("Payload/Minis.app/"):] if name.startswith("Payload/Minis.app/") else name
            tagged = "zip:" + rel
            if tagged not in self.signature_artifacts:
                self.signature_artifacts.append(tagged)
        self.check(
            "No code signature directories or provisioning profiles in app",
            not self.signature_artifacts,
            "found=" + ",".join(self.signature_artifacts[:5]) if self.signature_artifacts else "none",
        )

        # codesign state
        status, text, source = self.signing_state(app)
        first = text.splitlines()[0] if text else ""
        self.check(
            "Main app is unsigned (codesign)",
            status == "unsigned",
            f"status={status} {first}",
            source,
        )
        self.signing.append(("Minis.app", status, first))
        plugins = os.path.join(app, "PlugIns")
        if os.path.isdir(plugins):
            for name in sorted(d for d in os.listdir(plugins) if d.endswith(".appex")):
                bundle = os.path.join(plugins, name)
                status, text, source = self.signing_state(bundle)
                first = text.splitlines()[0] if text else ""
                self.check(
                    name + " is unsigned (codesign)",
                    status == "unsigned",
                    f"status={status} {first}",
                    source,
                )
                self.signing.append((name, status, first))
        fw_dir = os.path.join(app, "Frameworks")
        signed_fw = []
        fw_source = "python"
        if os.path.isdir(fw_dir):
            for name in sorted(d for d in os.listdir(fw_dir) if d.endswith(".framework")):
                bundle = os.path.join(fw_dir, name)
                status, text, source = self.signing_state(bundle)
                fw_source = source
                first = text.splitlines()[0] if text else ""
                self.signing.append((name, status, first))
                if status == "signed":
                    signed_fw.append(name)
                elif source == "python-fallback" and status != "unsigned":
                    signed_fw.append(name + " (" + status + ")")
        if signed_fw:
            if all("(" not in item for item in signed_fw):
                fw_detail = "signed with identity=" + ",".join(signed_fw)
            else:
                fw_detail = "failed unsigned proof=" + ",".join(signed_fw)
        else:
            fw_detail = "none signed with an identity"
        self.check(
            "No framework has an unintended signing identity",
            not signed_fw,
            fw_detail,
            fw_source,
        )

    def collect_macho_evidence(self):
        """List every Mach-O file in the app bundle with architecture and platform evidence."""
        entries = []
        seen = set()
        base = self.app_dir
        for root, dirs, files in os.walk(base):
            dirs.sort()
            for fname in sorted(files):
                full = os.path.join(root, fname)
                rel = os.path.relpath(full, base)
                try:
                    with open(full, "rb") as fh:
                        prefix = fh.read(4)
                        if prefix not in MACHO_MAGIC_BYTES:
                            continue
                        data = prefix + fh.read()
                except OSError as e:
                    seen.add(os.path.realpath(full))
                    entries.append(
                        {
                            "path": rel,
                            "label": None,
                            "architectures": [],
                            "slices": [],
                            "platform": None,
                            "platform_name": None,
                            "minos": None,
                            "code_signature": None,
                            "parse_error": str(e),
                            "sources": {"evidence_scan": "python-fallback"},
                        }
                    )
                    continue
                seen.add(os.path.realpath(full))
                record = self.binary_records.get(os.path.realpath(full))
                sources = dict(record["sources"]) if record else {"evidence_scan": "python-fallback"}
                label = record["label"] if record else None
                try:
                    info = macho_parse_bytes(data)
                    entries.append(
                        {
                            "path": rel,
                            "label": label,
                            "architectures": info["archs"],
                            "slices": [
                                {
                                    "arch": s["arch"],
                                    "cputype": "0x%08x" % s["cputype"],
                                    "cpusubtype": "0x%08x" % s["cpusubtype"],
                                    "platform": s["platform"],
                                    "minos": s["minos"],
                                }
                                for s in info["slices"]
                            ],
                            "platform": info["platform"],
                            "platform_name": PLATFORM_NAMES.get(info["platform"], "unknown") if info["platform"] is not None else None,
                            "minos": info["minos"],
                            "code_signature": info["code_signature"],
                            "parse_error": None,
                            "sources": sources,
                        }
                    )
                except MachOError as e:
                    entries.append(
                        {
                            "path": rel,
                            "label": label,
                            "architectures": [],
                            "slices": [],
                            "platform": None,
                            "platform_name": None,
                            "minos": None,
                            "code_signature": None,
                            "parse_error": str(e),
                            "sources": sources,
                        }
                    )
        for real_path, record in sorted(self.binary_records.items()):
            if real_path in seen:
                continue
            info, err = self.macho_info(record["path"] if os.path.isabs(record["path"]) else os.path.join(base, record["path"]))
            entries.append(
                {
                    "path": record["path"],
                    "label": record["label"],
                    "architectures": info["archs"] if info else [],
                    "slices": [],
                    "platform": info["platform"] if info else None,
                    "platform_name": PLATFORM_NAMES.get(info["platform"], "unknown") if info and info["platform"] is not None else None,
                    "minos": info["minos"] if info else None,
                    "code_signature": info["code_signature"] if info else None,
                    "parse_error": err,
                    "sources": dict(record["sources"]),
                }
            )
        entries.sort(key=lambda e: e["path"])
        return entries

    def build_evidence(self):
        counts = {"apple-tools": 0, "python-fallback": 0, "python": 0}
        for _, source in self.check_tool_sources:
            counts[source] = counts.get(source, 0) + 1
        failed = []
        for name, ok, detail in self.checks:
            if not ok:
                failed.append({"name": name, "detail": str(detail), "failed_closed": is_failed_closed(detail)})
        return {
            "schema": "openminisod-ipa-evidence/1",
            "tool_usage": [{"area": family, "tool": source} for family, source in self.tool_usage],
            "checks_total": len(self.checks),
            "checks_passed": len(self.checks) - len(failed),
            "checks_failed": len(failed),
            "checks_by_tool_source": counts,
            "failed_checks": failed,
            "macho_files": self.macho_evidence,
        }

    def write_outputs(self):
        args = self.args
        # SHA file
        base = os.path.basename(args.ipa)
        with open(args.sha_file, "w", encoding="utf-8") as f:
            f.write(f"{self.sha256}  {base}\n")
        # Listing
        with open(args.listing, "w", encoding="utf-8") as f:
            f.write(f"IPA: {base}\n")
            f.write(f"Size: {self.ipa_size} bytes\n")
            f.write(f"SHA-256: {self.sha256}\n\n")
            f.write("Size (bytes)  Path\n")
            for line in getattr(self, "listing_lines", []):
                f.write(line + "\n")

        failed = [c for c in self.checks if not c[1]]
        lines = []
        lines.append("# IPA Validation Report")
        lines.append("")
        lines.append("## Build")
        lines.append("")
        lines.append(f"- Commit: `{args.commit}`")
        lines.append(f"- Trigger: `{args.trigger}`")
        lines.append(f"- Configuration: `{args.config}`")
        lines.append(f"- Xcode: {args.xcode}")
        lines.append(f"- iOS SDK: {args.sdk}")
        lines.append(f"- IPA file: `{base}`")
        lines.append(f"- IPA size: {self.ipa_size} bytes ({self.ipa_size / (1024 * 1024):.2f} MiB)")
        lines.append(f"- SHA-256: `{self.sha256}`")
        lines.append("")
        lines.append("## Validation tool sources")
        lines.append("")
        lines.append("Each check lists the tool that produced its evidence.")
        lines.append("`apple-tools` means Apple command line tools ran on macOS.")
        lines.append("`python-fallback` means the built-in Python Mach-O parser ran instead;")
        lines.append("such evidence is not Apple-tool verified and is not Xcode provenance.")
        lines.append("")
        lines.append("| Check area | Tool source |")
        lines.append("|---|---|")
        lines.append("| IPA zip structure, payload layout, metadata and unsafe paths | python (standard library) |")
        lines.append("| Info.plist checks | python (plistlib) |")
        for family, source in self.tool_usage:
            lines.append(f"| {family} | {source} |")
        lines.append("| Dylib dependency resolution and framework presence | python (from the dependency names above) |")
        lines.append("| Source entitlement files | python (plistlib) |")
        lines.append("")
        lines.append("## Main app")
        lines.append("")
        lines.append(f"- Bundle id: `{getattr(self, 'main_bundle_id', EXPECTED_MAIN_BUNDLE_ID)}`")
        lines.append(f"- Main architectures: `{','.join(getattr(self, 'main_archs', []))}`")
        lines.append(f"- Minimum OS: `{getattr(self, 'main_min_os_text', '')}`")
        lines.append("")
        lines.append("## Extensions")
        lines.append("")
        lines.append("| Extension | Bundle id | Executable | Archs | Min OS | Version |")
        lines.append("|---|---|---|---|---|---|")
        for e in self.ext_inventory:
            lines.append(
                f"| {e['name']} | {e['bundle_id']} | {e['executable']} | {e['archs']} | {e['min_os']} | {e['version']} |"
            )
        if not self.ext_inventory:
            lines.append("| (none found) | | | | | |")
        lines.append("")
        lines.append("## Frameworks")
        lines.append("")
        lines.append("| Framework | Bundle id | Executable | Archs |")
        lines.append("|---|---|---|---|")
        for fw in self.fw_inventory:
            lines.append(f"| {fw['name']} | {fw['bundle_id']} | {fw['executable']} | {fw['archs']} |")
        if not self.fw_inventory:
            lines.append("| (none found) | | | |")
        lines.append("")
        lines.append("## Entitlements and unsigned state")
        lines.append("")
        lines.append("Source entitlement files (not embedded in this unsigned IPA):")
        lines.append("")
        if self.source_entitlements:
            for rel, keys in self.source_entitlements:
                lines.append(f"- `{rel}` ({len(keys)} keys): " + ", ".join(f"`{k}`" for k in keys))
        else:
            lines.append("- (none readable)")
        lines.append("")
        embedded = self.embedded_entitlement_files
        lines.append(
            "- Entitlement files inside the app bundle: "
            + (", ".join(f"`{x}`" for x in embedded) if embedded else "none")
        )
        lines.append(
            "- Signature artifacts (_CodeSignature, embedded.mobileprovision): "
            + (", ".join(f"`{x}`" for x in self.signature_artifacts) if self.signature_artifacts else "none")
        )
        lines.append("")
        lines.append("code-sign check results:")
        lines.append("")
        for name, status, first in self.signing:
            lines.append(f"- `{name}`: {status} ({first})")
        lines.append("")
        lines.append("Unsigned state: the app and extensions have no code signature, no")
        lines.append("provisioning profile and no embedded entitlements. They were built with")
        lines.append("`CODE_SIGNING_ALLOWED=NO`. The owner signs the IPA before install.")
        lines.append("")
        lines.append("## Validation results")
        lines.append("")
        lines.append(f"Total checks: {len(self.checks)}; passed: {len(self.checks) - len(failed)}; failed: {len(failed)}")
        lines.append("")
        lines.append("| Result | Check | Detail |")
        lines.append("|---|---|---|")
        for name, ok, detail in self.checks:
            d = str(detail).replace("|", "\\|").replace("\n", " ")[:300]
            lines.append(f"| {'PASS' if ok else 'FAIL'} | {name.replace('|', '\\|')} | {d} |")
        lines.append("")
        lines.append("## Known limitations")
        lines.append("")
        lines.append("- This is a structural validation only. It does not launch the app, sign it, provision it or install it.")
        lines.append("- The IPA is unsigned by design and carries no entitlements; capabilities such as iCloud, HealthKit, NFC, HomeKit, WeatherKit and app groups depend on the owner's signing profile at sideload time.")
        lines.append("- On-device inference (llama.cpp and Apple Foundation Models) is not exercised in CI.")
        lines.append("- Small 1B-4B models may be weak at agent tool-call steps.")
        if any(source == "python-fallback" for _, source in self.tool_usage):
            lines.append("- Mach-O checks in this report used the built-in Python fallback parser, not Apple tools. See `## Validation tool sources`.")
            lines.append("- Dylib checks use the dependency names from the Mach-O load commands and the bundled Frameworks folder; they do not run `dyld`.")
        else:
            lines.append("- Dylib checks rely on `otool -L` names and the bundled Frameworks folder; they do not run `dyld`.")
        lines.append("")
        lines.append("## Release step")
        lines.append("")
        lines.append("The workflow runs `softprops/action-gh-release@v2` after validation only when")
        lines.append("the ref is `refs/heads/main` or a `refs/tags/*` tag. It uses `secrets.GITHUB_TOKEN`")
        lines.append("with `permissions: contents: write`, tag and name `v0.1-ondevice-YYYYMMDD` (UTC),")
        lines.append("and attaches `OpenMinisOD-unsigned.ipa` and its `.sha256` file to the fork release.")
        lines.append("Feature branch and manual runs upload the same files as workflow artifacts only.")
        lines.append("")
        lines.append("## Artifact files")
        lines.append("")
        lines.append("- `OpenMinisOD-unsigned.ipa`")
        lines.append("- `OpenMinisOD-unsigned.ipa.sha256`")
        lines.append("- `IPA-VALIDATION-REPORT.md` (this file)")
        lines.append("- `IPA-FILE-LISTING.txt`")
        lines.append("- `xcodebuild.log`")
        lines.append("- `toolchain-report.md`")
        lines.append("- `native-artifacts.txt`")
        lines.append("- `build-settings-summary.txt` and `build-settings-Minis-Release.txt`")
        lines.append("")
        with open(args.report, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

        print("")
        print(f"Validation: {len(self.checks) - len(failed)}/{len(self.checks)} checks passed")
        if failed:
            print(f"VALIDATION FAILED ({len(failed)} failed checks)")
            for name, _, detail in failed:
                print(f"  FAILED: {name} {detail}")
        else:
            print("VALIDATION PASSED")
        return 0 if not failed else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ipa", required=True)
    ap.add_argument("--sha-file", required=True)
    ap.add_argument("--report", required=True)
    ap.add_argument("--listing", required=True)
    ap.add_argument("--commit", default="unknown")
    ap.add_argument("--trigger", default="unknown")
    ap.add_argument("--xcode", default="unknown")
    ap.add_argument("--sdk", default="unknown")
    ap.add_argument("--config", default="Release")
    ap.add_argument("--expected-deployment-target", default="16.4")
    ap.add_argument("--repo-root", default=".")
    ap.add_argument("--evidence-json", default=None)
    args = ap.parse_args()
    v = Validator(args)
    try:
        v.run()
    except Exception as e:  # noqa: BLE001 - always write a report and fail clearly
        v.check("Validator completed without an exception", False, repr(e))
    rc = v.write_outputs()
    if args.evidence_json:
        with open(args.evidence_json, "w", encoding="utf-8") as f:
            json.dump(v.build_evidence(), f, indent=2, sort_keys=True)
            f.write("\n")
    sys.exit(rc)


if __name__ == "__main__":
    main()
