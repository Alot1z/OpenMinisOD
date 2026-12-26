# G1 Configuration and Dependency Audit

Date: 2026-12-26. Branch `feat/on-device-unsigned-ipa`.

This report records the G1 audit before the G2/G3 changes. Facts below come
from the real `project.pbxproj` (parsed with an OpenStep plist parser), both
shared schemes, the pinned `llama.swift` 3.2.0 source and XCFramework, and the
GitHub runner image readme.

## 1. Verified settings (parsed from project.pbxproj)

Project level, all three configurations (Debug, Release, Release-AppStore):
`IPHONEOS_DEPLOYMENT_TARGET = 16.0`, `SDKROOT = iphoneos`,
`ENABLE_USER_SCRIPT_SANDBOXING = NO`, base xcconfig
`Configs/ProviderCustomization.xcconfig`. No project-level `SWIFT_VERSION`.

| Target | Type | Configs | iOS target | Swift | Bundle id | Info.plist | Entitlements |
|---|---|---|---|---|---|---|---|
| Minis | app | Debug / Release / Release-AppStore | 16.0 -> **16.4** | 5.0 | com.openminis.app | `$(SRCROOT)/Info.plist` + generated keys | `Minis.entitlements` |
| MinisShare | app-extension | Debug / Release / Release-AppStore | 16.0 | 5.0 | com.openminis.app.ShareExtension | `ShareExtension/Info.plist` + generated keys | `ShareExtension/ShareExtension.entitlements` |
| AgentWidgetExtension | app-extension | Debug / Release / Release-AppStore | 16.2 | 5.0 | com.openminis.app.AgentWidget | `AgentWidget/Info.plist` + generated keys | `AgentWidget/AgentWidget.entitlements` |
| MinisFileProvider | app-extension | Debug / Release / Release-AppStore | 16.0 | 5.0 | com.openminis.app.FileProvider | `FileProvider/Info.plist` + generated keys | `FileProvider/FileProvider.entitlements` |
| MinisTests | unit test | Debug / Release / Release-AppStore | 26.2 | 5.0 | com.openminis.MinisTests | generated | none |
| MinisUITests | ui test | Debug / Release / Release-AppStore | 26.2 | 6.0 | com.openminis.MinisUITests | generated | none |
| MinisTestHost | app host | Debug / Release / Release-AppStore | 16.0 | 5.0 | com.openminis.MinisTestHost | generated | none |

All app and extension configs: `CODE_SIGN_STYLE = Automatic`, empty
`DEVELOPMENT_TEAM`, `TARGETED_DEVICE_FAMILY = 1,2`,
`GENERATE_INFOPLIST_FILE = YES`. Minis app only:
`ALWAYS_EMBED_SWIFT_STANDARD_LIBRARIES = YES`,
`EXCLUDED_ARCHS[sdk=iphonesimulator*] = x86_64`, bridging header
`MinisApp-Bridging-Header.h`.

The earlier note that "other configs use iOS 26.2 and Swift 6.0" is true only
for the test targets. The app and all three extensions are on Swift 5.0, and
their iOS targets are 16.0/16.2. The `Minis` scheme Release build action builds
only `Minis` (with its three extension dependencies); tests are not in that
scheme's BuildAction.

## 2. LlamaSwift 3.2.0 dependency audit

- Package reference `E5LL00003`: `https://github.com/mattt/llama.swift.git`,
  `exactVersion = 3.2.0`. Product `LlamaSwift` (`E5LL00002`) is in the Minis
  target only (Frameworks build phase `E51000020`).
- Tag `3.2.0` commit `9861a4eff0d3f492f878139312c1fbc2fc68678b`.
  `Package.swift` is `swift-tools-version: 6.0`, platforms
  `.iOS("16.4")`, `.macOS("13.3")`, plus tvOS/watchOS/visionOS (not buildable).
  Its only Swift source is `Sources/LlamaSwift/Llama.swift`:
  `@_exported @preconcurrency import llama`. The binary target is
  `https://github.com/ggml-org/llama.cpp/releases/download/b13368/llama-b13368-xcframework.zip`
  with checksum `00ecc2c07b9f3c8fbbc428015e11757b431eec126ef8761b5f67dc18fa40fef6`.
- Downloaded XCFramework (80,475,881 bytes): SHA-256 matches the Package.swift
  checksum exactly (`00ecc2c0...40fef6`, data verified).
- XCFramework `Info.plist`: slices `ios-arm64` (arm64, platform ios) and
  `macos-arm64_x86_64`; no simulator slice. Device framework `Info.plist`:
  `CFBundleIdentifier = org.ggml.llama`, `MinimumOSVersion = 16.4`,
  `DTSDKName = iphoneos16.4`, `CFBundleSupportedPlatforms = [iPhoneOS]`.
- Device binary `llama.framework/llama` (15,269,776 bytes) is a Mach-O 64-bit
  arm64 **dynamic** library: `LC_BUILD_VERSION platform 2 (iOS), minos 16.4,
  sdk 16.4`. Load commands: `@rpath/llama.framework/llama`, Foundation, Metal,
  Accelerate, CoreFoundation, `/usr/lib/libc++.1.dylib`,
  `/usr/lib/libSystem.B.dylib`, `/usr/lib/libobjc.A.dylib`. Module map links
  `c++`, Accelerate, Metal, Foundation.
- Package README states: Swift 6.0+, iOS 16.4+ (devices only), no iOS
  Simulator slice. Xcode 26.2 has Swift 6.2, so the tools-version 6.0 package
  builds. The app target language mode stays Swift 5.0.
- No `Package.resolved` is committed anywhere outside `deps/`. SwiftPM
  resolves the other packages at build time; LlamaSwift is pinned exactly in
  the project file. This is recorded as a residual risk, not changed.

## 3. Target membership audit (On-device files)

- `src/ios/Providers/Local/` contains `LocalLLMEngine.swift`,
  `LocalModelCatalog.swift`, `LocalModelManager.swift`, `LocalModelsView.swift`,
  `LocalProvider.swift`.
- The folder is `PBXFileSystemSynchronizedRootGroup`
  `E5LOCALSYNC000000000000A1` under the `Providers` group, and it is listed in
  the Minis target `fileSystemSynchronizedGroups` only.
- The extension targets have explicit source lists and no synchronized
  groups: MinisShare (4 files), AgentWidgetExtension (5 files),
  MinisFileProvider (6 files). No `Local/` file is in any extension.
- LlamaSwift product is linked only by Minis; extensions have no package
  products.
- Existing groups, build phases and resources are intact; the Minis Resources
  phase still has the 22 existing entries, Embed Frameworks has the 7 FFmpeg
  frameworks, Embed Foundation Extensions has the 3 `.appex`.

## 4. Build phases and scripts

- Minis has 9 phases in order: Generate Provider Customization, Generate Debug
  Skill, Sources (583 files), Frameworks (18 entries), Resources (22), Copy
  Alpine Rootfs (0 files, no-op), Embed Frameworks (7), Embed Foundation
  Extensions (3), Strip Third-Party VAD Framework Symbols.
- Generate Provider Customization writes
  `src/ios/Generated/ProviderCustomizationGenerated.swift` from
  `ANTHROPIC_OAUTH_IDENTIFIER_PROMPT` (copied template, empty by default).
- Generate Debug Skill writes `DebugSkillGenerated.swift` (empty stub in
  Release).
- The strip phase runs in Release only when
  `RealTimeCutVADCXXLibrary.framework` exists in the built app. It strips
  local symbols and re-signs only when `EXPANDED_CODE_SIGN_IDENTITY` is set
  and `CODE_SIGNING_REQUIRED != NO`; with `CODE_SIGNING_ALLOWED=NO` it skips
  the re-sign. It does not add a signature.
- RealTimeCutVADCXXLibrary and llama.framework come from SwiftPM binary
  targets and are embedded into `Minis.app/Frameworks` by Xcode; the explicit
  Embed Frameworks phase lists only the 7 FFmpeg frameworks.

## 5. Runner and Xcode facts (actions/runner-images)

- `macos-15` image version 20261215: macOS 15.8.3, Xcode `26.2.app` (17C52)
  present at `/Applications/Xcode_26.2.app`, iOS 26.2 SDK available
  (`iphoneos26.2`). Default Xcode on the image is 16.4, so the workflow must
  select Xcode 26.2 explicitly.
- `macos-26` image also has Xcode 26.2/26.3/26.4.1/26.5/26.6, but the
  existing workflow uses `macos-15`; it stays on `macos-15` and pins
  `/Applications/Xcode_26.2.app`, which supplies the iOS 26.2 SDK.

## 6. Discrepancies and corrections

1. **Minis app deployment target 16.0 vs LlamaSwift minimum iOS 16.4
   (blocking).** SwiftPM fails a build when a package product needs a higher
   iOS platform than the target. Correction: set
   `IPHONEOS_DEPLOYMENT_TARGET = 16.4` in the Minis app target Debug, Release
   and Release-AppStore configurations (3 lines in `project.pbxproj`). No
   other target, extension or project-level value changed.
2. **Workflow picked the newest installed Xcode.** Correction: pin
   `Xcode_26.2.app`, fail if it or the iOS 26.2 SDK is missing, and record
   macOS version, arch, Xcode, SDK and Swift versions in a toolchain report.
3. **Workflow hid failures with `|| true`.** Correction: Metal Toolchain is
   now required and verified; no step hides a failure.
4. **Feature branch could not be dispatched automatically without a token.**
   Correction: keep `workflow_dispatch` and add a `push` trigger for
   `feat/on-device-unsigned-ipa` (release step remains gated to `main`/tags).
5. **G1.4 `xcodebuild -showBuildSettings` cannot run in the Linux workspace.**
   Correction: the workflow now runs `-showBuildSettings` for scheme `Minis`,
   configuration `Release`, destination `generic/platform=iOS`,
   `CODE_SIGNING_ALLOWED=NO`, saves the full output, prints and checks the
   required keys, and uploads it in the artifact.

## 7. Files changed by G1/G2/G3

- `src/ios/Minis.xcodeproj/project.pbxproj` (three deployment target lines).
- `.github/workflows/main.yml` (Xcode pin, trigger print, toolchain report,
  cache key, native artifact report, build settings check, unsigned Release
  build, packaging, validation, artifacts, release).
- `scripts/validate_unsigned_ipa.py` (mandatory structural validation).
- `docs/bmad/g1-config-audit.md`, `docs/bmad/dev-log.md`,
  `docs/bmad/code-review.md`, `docs/bmad/architecture.md`,
  `docs/bmad/epics-and-stories.md` (this pass).

## 7.1 CI evidence from run 51936412365 (Xcode 26.2, iOS 26.2 SDK)
- `deps/build_lame.sh` and `deps/build_ffmpeg.sh` completed successfully on
  Xcode 26.2 / iOS 26.2 SDK. The earlier concern about `-fembed-bitcode` in
  `build_lame.sh` was not an issue in this toolchain.
- `deps/build_ish.sh` failed: the arm64 VDSO build uses `-fuse-ld=lld` with
  Homebrew LLVM clang, and `ld.lld` was not on `PATH` (keg-only `llvm`).
  Fixed in the workflow by exposing `ld.lld` via a symlink dir on
  `GITHUB_PATH`; see `dev-log.md` (run 51936412365).

## 8. Unresolved / not tested here

- No macOS/Xcode in this workspace: `xcodebuild -showBuildSettings` and the
  Release build run only on GitHub Actions. Their real output is the CI log
  and the uploaded `build-settings-Minis-Release.txt`.
- No compile check of the On-device Swift files on iOS yet; the Linux parse
  and harness results from the previous pass still stand, but the first real
  iOS compile happens in CI and may reveal errors to fix.
- SwiftPM resolution of non-pinned packages (SwiftAnthropic 2.2.0 is exact;
  cmark-gfm, SwiftMath, RealTimeCutVADLibrary are ranges) happens at build
  time because no `Package.resolved` is committed.
