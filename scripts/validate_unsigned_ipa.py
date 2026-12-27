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
import os
import plistlib
import re
import shutil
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

    def check(self, name, ok, detail=""):
        self.checks.append((name, bool(ok), detail))
        print(("PASS " if ok else "FAIL ") + name + ((" - " + detail) if detail else ""))

    def validate_binary(self, label, binary_path, require_arm64=True):
        exists = os.path.isfile(binary_path)
        self.check(label + ": executable exists", exists, binary_path if not exists else "")
        if not exists:
            return []
        archs = lipo_archs(binary_path)
        self.check(
            label + ": architecture",
            bool(archs) and ("arm64" in archs if require_arm64 else True),
            "archs=" + (",".join(archs) if archs else "unknown"),
        )
        platform, minos = macho_platform(binary_path)
        self.check(
            label + ": iOS device platform",
            platform == IOS_PLATFORM,
            "platform=" + str(platform) + " minos=" + str(minos),
        )
        deps = otool_deps(binary_path)
        if deps is None:
            self.check(label + ": dylib dependencies readable", False, "otool -L failed")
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

        self.check(
            "No code signature directories or provisioning profiles in app",
            not self.signature_artifacts,
            "found=" + ",".join(self.signature_artifacts[:5]) if self.signature_artifacts else "none",
        )

        # codesign state
        status, text = codesign_class(app)
        first = text.splitlines()[0] if text else ""
        self.check(
            "Main app is unsigned (codesign)",
            status == "unsigned",
            f"status={status} {first}",
        )
        self.signing.append(("Minis.app", status, first))
        plugins = os.path.join(app, "PlugIns")
        if os.path.isdir(plugins):
            for name in sorted(d for d in os.listdir(plugins) if d.endswith(".appex")):
                bundle = os.path.join(plugins, name)
                status, text = codesign_class(bundle)
                first = text.splitlines()[0] if text else ""
                self.check(
                    name + " is unsigned (codesign)",
                    status == "unsigned",
                    f"status={status} {first}",
                )
                self.signing.append((name, status, first))
        fw_dir = os.path.join(app, "Frameworks")
        signed_fw = []
        if os.path.isdir(fw_dir):
            for name in sorted(d for d in os.listdir(fw_dir) if d.endswith(".framework")):
                bundle = os.path.join(fw_dir, name)
                status, text = codesign_class(bundle)
                first = text.splitlines()[0] if text else ""
                self.signing.append((name, status, first))
                if status == "signed":
                    signed_fw.append(name)
        self.check(
            "No framework has an unintended signing identity",
            not signed_fw,
            "signed with identity=" + ",".join(signed_fw) if signed_fw else "none signed with an identity",
        )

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
    args = ap.parse_args()
    v = Validator(args)
    try:
        v.run()
    except Exception as e:  # noqa: BLE001 - always write a report and fail clearly
        v.check("Validator completed without an exception", False, repr(e))
    rc = v.write_outputs()
    sys.exit(rc)


if __name__ == "__main__":
    main()
