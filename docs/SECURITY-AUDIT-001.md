# SECURITY-AUDIT-001 — OpenMinisOD unsigned IPA

**NO STEALER OR BACKDOOR INDICATOR FOUND in the reviewed source and build files at commit `4df0699`.**
**No IPA exists to test:** the last three workflow runs (51973155341, 51975162549, 51978054859) were cancelled before a macOS runner started, so the app was not built, installed or run for this audit.

- Target: `Alot1z/OpenMinisOD`, branch `feat/on-device-unsigned-ipa`, commit `4df06998cbf6313992012a59a8bd8e751862fb8b` (verified: local HEAD = remote branch = `4df0699`).
- Upstream: `OpenMinis/OpenMinis` `main` at `91901db77349579890c2449d607a19e93caf5274` (verified with `git fetch`; it is the merge-base of this branch). Upstream was not modified, pushed to, or contacted except a read-only fetch.
- Scope: read-only source, workflow, script and dependency review plus this one written file. No commits or pushes were made for this audit.
- Audience: the device owner who will sign and sideload the IPA on his own iPhone 15 Pro (iOS 27.0.1). The name used in the brief is left out of this repo file because `AGENTS.md` RULE-C01/C02 forbids personal and platform names in repo files.
- Evidence labels used below: **inspected** = file read; **captured** = command output kept in this session; **data verified** = compared two concrete values; **behaviour verified** = none (nothing was executed or built).

## Verdict summary

| # | Area | Verdict | Short reason |
|---|---|---|---|
| 1 | Workflow and build/patch scripts | **FAIL** (integrity), no malicious pattern | No stealer/backdoor behaviour, but three downloaded build tarballs have no SHA-256, Meson and all GitHub Actions are unpinned, and the workflow holds `contents: write`. |
| 2 | Network destinations | **RISK** | Very large upstream provider surface plus a fork-added Hugging Face download with no checksum. No analytics SDK, no raw-IP command server, no unknown exfiltration host found in source. |
| 3 | App source and dependencies | **RISK** | Fork Swift code is clean on inspection. Dependency pinning is incomplete (no `Package.resolved`, three floating Swift packages, `llama.swift` pulls a prebuilt binary XCFramework). |
| 4 | Stealer / backdoor pattern search | **PASS** (source) / **NOT TESTED** (binary) | No keychain theft, wallet/cookie access, keylogger, screen capture, hidden C2, obfuscated code or private keys found. Compiled IPA does not exist yet. |
| 5 | Fork diff against upstream | **PASS** | 391 files changed; every change is workflow, validator, dev docs/skills, or the `onDevice` provider. Upstream Info.plist, entitlements, dependencies' submodule commits and build scripts are untouched. |

---

## 1. Workflow and scripts audit

Files read in full or in the relevant sections:

- `.github/workflows/main.yml` (548 lines, **added on this fork**)
- `scripts/validate_unsigned_ipa.py` (693 lines, **added on this fork**)
- `deps/build_lame.sh` (136), `deps/build_ffmpeg.sh` (710), `deps/build_ish.sh` (517), `deps/prepare_alpine_rootfs.sh` (388), `deps/build_rclone_ios.sh` (67), `deps/build_aot.sh` (83) — all unchanged from upstream, all called by the workflow.
- `deps/ffmpeg-patch/0001-ffmpeg-reset-statics.patch`, `fftools_stdio_redirect.c`, `fftools_stdio_redirect.h` — read; no network, no shell, no obfuscation.

### What the workflow does

| Step | Evidence | Observation |
|---|---|---|
| Trigger | `.github/workflows/main.yml:3-7` | `workflow_dispatch` and `push` to `main` or `feat/on-device-unsigned-ipa`. |
| Token permissions | `.github/workflows/main.yml:9-10` | Job gets `contents: write` for **every** run on the feature branch, not only the release step. |
| Runner | `.github/workflows/main.yml:24` | `macos-15-intel` (GitHub-hosted, ephemeral). |
| Checkout | `.github/workflows/main.yml:34-36` | `actions/checkout@v4` with `submodules: recursive`; the two submodules are pinned by gitlink, not by `.gitmodules` branch. |
| Go | `.github/workflows/main.yml:38-42,147-151` | `actions/setup-go@v5`, Go `1.25.5` pinned and checked. |
| Xcode | `.github/workflows/main.yml:55-92` | Pinned `/Applications/Xcode_26.2.app`; fails if iOS SDK is not `26.2`. |
| Tools on Intel | `.github/workflows/main.yml:97-159` | Uses preinstalled `ninja`, `pkgconf`, LLVM 18 (`clang` + `ld.lld`); fails clearly if missing; no `brew install` on Intel. Adds `ld.lld` to `PATH` at `:216-248`. |
| Tools on arm64 | `.github/workflows/main.yml:106-123` | `brew install --force-bottle` with a 600 s timeout and a guard that fails if a source build starts. Bottle versions are whatever Homebrew serves at run time. |
| libarchive | `.github/workflows/main.yml:163-214` | Downloads upstream release tarball v3.8.12 over HTTPS and checks SHA-256 `eee4c0cd…faa950` at `:174,182-185` before `tar`/`cmake`. **Good.** |
| Meson | `.github/workflows/main.yml:251-265` | `python3 -m pip install --user meson` — **unpinned**, installs the latest release from PyPI at run time. |
| Metal toolchain | `.github/workflows/main.yml:267-276` | `xcodebuild -downloadComponent MetalToolchain` downloads an Apple component during the run. |
| Native build loop | `.github/workflows/main.yml:319-354` | Runs the five `deps/*.sh` scripts in order, logs each one, prints `::error::` annotations on failure. |
| Settings build | `.github/workflows/main.yml:380-430` | `xcodebuild -showBuildSettings` and checks `IPHONEOS_DEPLOYMENT_TARGET=16.4`, `ARCHS=arm64`, `PLATFORM_NAME=iphoneos`, `PRODUCT_BUNDLE_IDENTIFIER=com.openminis.app`. |
| Release build | `.github/workflows/main.yml:432-445` | `xcodebuild ... -configuration Release -destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO build` with log to `build/xcodebuild.log`. |
| Package | `.github/workflows/main.yml:447-462` | Copies `Minis.app` into `Payload/` and zips it. No signing, no profiles. |
| Validate | `.github/workflows/main.yml:464-476` | Runs `scripts/validate_unsigned_ipa.py`, which only calls local tools (`lipo`, `otool`, `codesign -dv`, `zipfile`); no network calls in the script (`scripts/validate_unsigned_ipa.py:19-58,60-151`). |
| Artifacts | `.github/workflows/main.yml:504-530` | `actions/upload-artifact@v4` for logs and for the IPA bundle. |
| Release | `.github/workflows/main.yml:532-548` | `softprops/action-gh-release@v2` with `secrets.GITHUB_TOKEN`; guarded to `refs/heads/main` or tags only (`:534`). |

### Required checks

| Check | Result | Evidence |
|---|---|---|
| Third-party downloads in workflow | Present but deliberate: libarchive tarball, Meson from PyPI, Metal component, Go setup, GitHub Actions, Homebrew bottles on arm64 | `.github/workflows/main.yml:34,39,106,122,180-181,253,268,311,505,515,535` |
| Downloads in called build scripts | LAME from SourceForge, FFmpeg from ffmpeg.org, Alpine minirootfs from `dl-cdn.alpinelinux.org`; Go modules via `go build`; iSH submodule update if missing | `deps/build_lame.sh:74-77`, `deps/build_ffmpeg.sh:150-162`, `deps/prepare_alpine_rootfs.sh:100-108`, `deps/build_ish.sh:135-140`, `deps/build_rclone_ios.sh:45-46` |
| `curl` or `wget` piped to a shell | **None found** | grep over workflow and all called scripts; no `curl ... | sh`, no `wget ... | bash` |
| Tarballs without a SHA-256 | **Found, 3** | LAME: `deps/build_lame.sh:75-77` (no checksum); FFmpeg: `deps/build_ffmpeg.sh:153-163` (no checksum); Alpine rootfs: `deps/prepare_alpine_rootfs.sh:103-107` (no checksum). The Android-only `deps/build_proot.sh:65-66` also has no checksum and is not called by this workflow. |
| Unpinned versions | **Found** | Meson latest from PyPI (`.github/workflows/main.yml:253`); actions pinned to mutable major tags `@v4`/`@v5`/`@v2` (`:34,39,311,505,515,535`); Homebrew bottle versions unrecorded on arm64 (`:106,122`); Swift packages with `upToNextMajorVersion` and no `Package.resolved` (see area 3). |
| Base64 blobs / obfuscated code | **None found** | No long base64 runs in any fork-added file (scanned fork-added `.swift/.py/.yml/.md/.json/.sh/.toml` for ≥160-char base64 runs: zero hits); workflow and scripts are plain shell/Python. |
| Writes to `launchd` / `LaunchAgents` | **None found** | grep over workflow, all called scripts, `src/ios/**` and fork-added files: no `launchctl`, `LaunchAgents`, `LaunchDaemons`, plist installs. |
| SSH keys | **None read, written or used** | No `~/.ssh`, `id_rsa`, `id_ed25519`, `ssh`, `scp`, `SSH_AUTH_SOCK` in workflow/scripts/fork code. `HandoffExclusion.swift:16` only excludes such paths from app backups. |
| Credential or keychain reads | **None in workflow/scripts** | No `security find-*`, no `SecItem*` outside the app's own keychain helpers (area 4). |
| Exfiltration to a host not needed for the build | **None found** | Build network destinations are only: GitHub, PyPI, Homebrew/ghcr, Apple, SourceForge, ffmpeg.org, Alpine CDN, Go module proxy/checksum DB, libarchive GitHub release. |
| `sudo` use | Narrow and expected | `sudo xcode-select` (`:71`), `sudo ln -sfn` for `/usr/local/opt/llvm` (`:144`), `sudo mkdir/chown` into `/usr/local/opt/libarchive` (`:189-190`). |
| Validator safety | Local-only | Only `subprocess.run` of `lipo`, `otool`, `codesign -dv`; reads the zip; writes report/sha/listing. No network, no `eval`/`exec`. |

**Verdict area 1: FAIL on supply-chain integrity**, not on malware: three source tarballs that become part of the shipped app are fetched over HTTPS with no recorded hash, Meson is installed unversioned from PyPI, and every action is referenced by a mutable tag while the job holds `contents: write`. No obfuscated code, no shell piping, no launchd/ssh/keychain access, no unexpected host.

---

## 2. Network destination inventory

### 2.1 Build and CI destinations

| Host / URL | File:line | Reason | Trust |
|---|---|---|---|
| `github.com` (repo, submodules, actions, libarchive release) | `.github/workflows/main.yml:34,39,180-181,311,505,515,535`; `.gitmodules:1-4` | Source checkout, actions, libarchive tarball, artifacts, release | Submodules pinned by gitlink (`8a61cd5`, `67c0c4b`); actions unpinned; libarchive pinned by SHA-256 |
| `sourceforge.net` (LAME 3.100) | `deps/build_lame.sh:75-77` | MP3 encoder source for FFmpeg | Version pinned, **no SHA-256** |
| `ffmpeg.org` (FFmpeg 6.1.2) | `deps/build_ffmpeg.sh:152-159` | Media framework source | Version pinned, **no SHA-256** |
| `dl-cdn.alpinelinux.org` (Alpine 3.21.0 aarch64 minirootfs) | `deps/prepare_alpine_rootfs.sh:33,100-107` | Guest Linux rootfs shipped in the app | Version pinned, **no SHA-256** |
| `pypi.org` | `.github/workflows/main.yml:253` | Install Meson | **Unpinned** |
| `go.dev` / Go toolchain and `proxy.golang.org` / `sum.golang.org` | `.github/workflows/main.yml:38-42`; `deps/build_rclone_ios.sh:45-46`; `deps/rclone-mobile/go.sum` | Go 1.25.5 and rclone/tailscale modules | Go pinned; modules pinned with `go.sum` entries |
| Homebrew bottle host (arm64 path only) / preinstalled on Intel | `.github/workflows/main.yml:106,122` vs `:126-146` | ninja, llvm, libarchive, pkg-config | Bottles unsigned by version pin |
| Apple (`xcodebuild -downloadComponent MetalToolchain`) | `.github/workflows/main.yml:268` | Metal compiler | Apple service |
| GitHub release asset for `llama.cpp` b13368 XCFramework (via SwiftPM) | `llama.swift` 3.2.0 `Package.swift` (read at tag) | Prebuilt llama.cpp binary used by on-device provider | URL and SHA-256 checksum pinned in that manifest |

### 2.2 App runtime destinations

A host extraction over `src/ios` found **541 unique host names** in Swift, plist, JSON, xcconfig and strings files. Most are (a) user-selectable AI, voice and quota provider endpoints in upstream code, or (b) the bundled offline registry `src/ios/Resources/models-dev-api.json` (single-line JSON with hundreds of provider URLs; updated only by the manual script `scripts/update_models_dev.sh:11`, not during the build and not at app start). They are not hidden: each is either compiled provider configuration or the bundled registry. Main groups and key lines:

| Destination class | Examples and evidence | Notes |
|---|---|---|
| Fork-added model download | `https://huggingface.co/<repo>/resolve/main/<file>` — `src/ios/Providers/Local/LocalModelCatalog.swift:44-50`; `URLSessionDownloadTask` in `src/ios/Providers/Local/LocalModelManager.swift:33-44,93-103,157-180` | **Only fork-added runtime host.** Hardcoded catalog of 11 GGUF repos (`LocalModelCatalog.swift:112-243`). HTTP status checked (`LocalModelManager.swift:167`) but **no SHA-256 and no signature check** before the file is saved and later loaded (`LocalLLMEngine.swift:66`). |
| Configured LLM providers | `api.openai.com`, `api.anthropic.com`, `generativelanguage.googleapis.com` (`src/ios/Providers/ProviderConfigStore.swift:3508-3513`); `openrouter.ai` (`src/ios/Providers/LLMProviderFactory.swift:323`); `api.x.ai` (`:479`); `api.kimi.com` (`:430`); plus DeepSeek, MiniMax, Z.ai, Moonshot, Groq, Mistral, StepFun, etc. in `LLMProviderFactory.swift`, `VoiceProviderTemplate.swift`, `MinisManualPayload.swift` | User picks provider and enters key/base URL. Base URLs can also be custom (user-controlled). |
| OAuth / device login | `claude.ai` and `localhost` callback (`src/ios/Providers/Anthropic/OAuth/ClaudeOAuthManager.swift:14,23`); `www.googleapis.com` (`src/ios/Providers/Gemini/OAuth/GeminiOAuthManager.swift:16`); `chatgpt.com` (`src/ios/Providers/Quota/QuotaAdapters.swift:936`) | Upstream sign-in flows for the user's own accounts. |
| Voice / ASR / TTS providers | `api.elevenlabs.io`, `api.deepgram.com`, `api.fish.audio`, `openspeech.bytedance.com`, `dashscope.aliyuncs.com`, `api.minimax.io`, etc. in `src/ios/Providers/Voice/VoiceProviderTemplate.swift` and `VoiceProvider+Vendors.swift` | Only when the user configures that voice provider. |
| Apple services | CloudKit `CKContainer` (`src/ios/Agent/Sync/V2/ICloudSharedZoneTransport.swift:2,90`); container `iCloud.com.openminis.app` (`src/ios/Minis.entitlements:15-20`) | Sync/backup to the user's own iCloud when enabled. |
| Tailscale / Headscale | `controlplane.tailscale.com`, `login.tailscale.com` (`deps/rclone-mobile/tsnet/controlurl.go:27-28`); user-set Headscale URL | Only when the user enables Tailscale; `ts_omit_logtail` avoids log upload (`deps/build_rclone_ios.sh:28`). |
| rclone remotes | User-configured SMB / WebDAV / SFTP / S3 / FTP (`src/ios/Agent/Backup/Remote/RcloneBackendCatalog.swift`, `deps/rclone-mobile/backends/backends.go`) | Backup destinations entered by the user; passwords stored in the app's keychain (`src/ios/Views/Settings/NetworkMountStore.swift:358,603-664`). |
| Network probe / package check | `api.anthropic.com` probe (`src/ios/Shared/NetworkMonitor.swift:248`); `dl-cdn.alpinelinux.org` connectivity probe (`src/ios/Agent/Shell/OnDemandBash.swift:34`) | Upstream diagnostics. |
| Skill install from GitHub | `raw.githubusercontent.com` built from user/repo/branch/path (`src/ios/Agent/Session/SkillStore.swift:1973-1974,2225,2251`) | User or agent installs a skill; not automatic on launch. |
| External links | `openminis.github.io`, `t.me`, `github.com/OpenMinis/...` (`src/ios/Views/Settings/SettingsSheet.swift:375,405`; `AboutView.swift:128,142`; `SkillsManagementView.swift:1294`) | Opened only by a tap. |
| Local debug RPC | `http://127.0.0.1:8200/rpc` (`src/ios/Debug/DebugJSONRPC.swift:2850`); debug auth doc `DebugAuth.swift:12` | Loopback only. Not reachable from the network by design; depends on app configuration (not runtime-tested). |
| Guest container DNS | `nameserver 8.8.8.8` / `8.8.4.4` written into the Alpine rootfs (`deps/prepare_alpine_rootfs.sh:261-264`) | Raw IPs, default DNS for the iSH Linux guest; user-configurable in the app (`MinisManualPayload.swift:4491`). |

### Flags

- **Unknown host added by fork:** none other than `huggingface.co` for model downloads. It is expected for an on-device model picker, but **model integrity is unverified** (no checksum; relies on TLS and Hugging Face repo ownership, including community repos such as `bartowski/...` and `prism-ml/...`).
- **Analytics or tracking SDK:** none found. No Firebase, Crashlytics, Sentry, Mixpanel, Amplitude, PostHog, AppsFlyer, Adjust, Segment or similar string or package in `src/ios` or the package list. `CrashReporter.swift` is local diagnostics; no upload host found.
- **Raw IP addresses:** only loopback (`127.0.0.1:8200` debug RPC), documentation placeholders/test fixtures (`192.168.1.5`, `10.0.0.2`, `1.1.1.1`, etc. in manual/tests), and the guest DNS IPs `8.8.8.8`/`8.8.4.4`. No raw-IP C2 or upload endpoint found in fork code or workflow.
- **Contacts, photos, location, device identifiers, clipboard, keystrokes:** the app declares broad permissions in `src/ios/Info.plist:197-287` (NFC, alarms, media, Bluetooth, calendars, camera, Face ID, Health, HomeKit, local network, location, microphone, photos, reminders, speech recognition) and `UIBackgroundModes` audio/fetch/location/remote-notification at `src/ios/Info.plist:289-296`. These are **upstream** declarations (not changed by this fork) and gate user-approved agent tools implemented in `src/ios/NativeOffloads/` (`HealthKitOffload.m`, `CalendarOffload.m`, `RemindersOffload.m`, `HomeKitOffload.m`, `LocationOffload.m`, `PhotosOffload.m`, `ClipboardOffload.m`, `NFCOffload.m`, `SpeechOffload.m`). I found **no upload path to an unknown host** for this data; in code it flows through the user-selected AI provider, iCloud or the local on-device model. **Not exercised at runtime**, so this is a source-level conclusion only.
- **Clipboard:** found reads only in user-driven paste actions (`src/ios/Shared/Platform/Pasteboard.swift:32-85`, `TerminalCanvasView.swift:328`, `ISHTerminalView.swift:107`, `ChatInputBar.swift:1600,1644`); writes are copy actions. No background clipboard polling found.
- **Keystrokes:** no keylogger API or global event tap found (iOS does not permit one); `ChatInputBar`/`KeyboardTracker` only adjusts UI.

**Verdict area 2: RISK.** The app is a broad-purpose AI agent client with many optional network features and declared permissions; that is inherited from upstream. The fork adds one new destination (`huggingface.co`) for GGUF downloads with **no hash verification**, and the workflow downloads three unverified source tarballs. No secret-collection or hidden-destination code found.

---

## 3. App source and dependency audit

### 3.1 Swift Package Manager (project-level packages, `src/ios/Minis.xcodeproj/project.pbxproj`)

| Package | URL | Pin | Added on fork? | Evidence |
|---|---|---|---|---|
| RealTimeCutVADLibrary | `github.com/helloooideeeeea/RealTimeCutVADLibrary.git` | `upToNextMajorVersion` from `1.0.0` | No (upstream) | `project.pbxproj:4950-4956` |
| SwiftAnthropic | `github.com/jamesrochabrun/SwiftAnthropic` | exact `2.2.0` | No | `:4958-4965` |
| swift-cmark | `github.com/swiftlang/swift-cmark` | `upToNextMajorVersion` from `0.4.0` | No | `:4966-4973` |
| SwiftMath | `github.com/mgriebling/SwiftMath` | `upToNextMajorVersion` from `1.7.3` | No | `:4974-4981` |
| **llama.swift** (`LlamaSwift`) | `github.com/mattt/llama.swift.git` | exact `3.2.0` | **Yes — added on this fork** | `:4982-4989,5018-5022`; `PBXBuildFile` `:67` |

- **No `Package.resolved` is tracked** (`git ls-files` check: only workspace metadata files exist). Three packages can float within their major range at build time; only two are exact.
- I read `Package.swift` at tag `3.2.0` of `mattt/llama.swift`. It declares a **binaryTarget** named `llama-cpp` that downloads `https://github.com/ggml-org/llama.cpp/releases/download/b13368/llama-b13368-xcframework.zip` with SHA-256 checksum `00ecc2c07b9f3c8fbbc428015e11757b431eec126ef8761b5f67dc18fa40fef6`. That binary is pinned by checksum, but it is still **prebuilt third-party binary code** shipped inside the app; its source was not audited here.
- Other package source was not downloaded or line-audited; they are upstream dependencies (upstream build also downloads them).

### 3.2 Go modules (`deps/rclone-mobile`, unchanged since upstream; shipped via `Rclone.xcframework`)

- `deps/rclone-mobile/go.mod:1-10`: module `github.com/OpenMinis/minis-rclone`; `go 1.25.5`; direct requires `github.com/rclone/rclone v1.75.0`, `golang.org/x/net v0.58.0`, `tailscale.com v1.94.2`.
- `deps/rclone-mobile/go.sum` exists (tracked); entries for `rclone/rclone v1.75.0` and `tailscale.com v1.94.2` are present (4 matching lines). No `replace` or `exclude` directives in `go.mod`.
- Build is pinned to Go `1.25.5` in the workflow (`.github/workflows/main.yml:38-42,147-151`).
- `deps/build_rclone_ios.sh` uses `-trimpath` and `-ldflags="-s -w"`; default tags omit Tailscale log upload and port mapping (`:28`).

### 3.3 Native libraries and submodules

| Component | Version / pin | Changed on fork? | Integrity |
|---|---|---|---|
| iSH (`deps/ish`) | gitlink `8a61cd5d3a6e226d6a56cfd556123b8658225f69` | No (same as upstream) | Pinned commit; submodule source not re-audited line by line |
| PRoot (`deps/proot`) | gitlink `67c0c4bc861fe1286b4d7f300bae7dc5f5da690d` | No | Pinned commit; Android-only, not used by iOS build |
| LAME | `3.100` | No | Source tarball, **no SHA-256** (`deps/build_lame.sh:24,75-77`) |
| FFmpeg | `6.1.2` + local patches | No | Source tarball, **no SHA-256** (`deps/build_ffmpeg.sh:39,152-159`); patches read, benign |
| libarchive | `3.8.12` | Built by new workflow step | **SHA-256 pinned** (`.github/workflows/main.yml:173-186`) |
| Alpine minirootfs | `3.21.0` aarch64 | No | Source tarball, **no SHA-256** (`deps/prepare_alpine_rootfs.sh:29-31,100-107`) |
| llama.cpp runtime | `b13368` via `llama.swift` 3.2.0 binary target | **Yes (fork)** | XCFramework checksum pinned in package manifest; source not audited |

### 3.4 Fork-added app code (read in full)

Five new files under `src/ios/Providers/Local/`:

- `LocalModelCatalog.swift` (249 lines): static list of Apple Foundation Models plus 11 GGUF descriptors; builds the `huggingface.co` URL at `:49`.
- `LocalModelManager.swift` (195 lines): `URLSession` download to `Application Support/LocalModels/<id>.gguf` (`:59-64,157-180`); checks HTTP 2xx; **does not hash or sign-check the file**; handles cancel/delete/unload.
- `LocalLLMEngine.swift` (354 lines): thin wrapper over `LlamaSwift`; calls `llama_model_load_from_file` (`:66`), generates tokens with Metal offload (`:65`), one generation at a time. No dynamic symbol lookup, no shell, no network.
- `LocalProvider.swift` (485 lines): `LocalProvider` / `LocalAgentProvider`; calls Apple Foundation Models when available (`:55-90`) or the local llama engine; converts model text to tool calls via a JSON text protocol (`:164-259,457-464`). This means an on-device model can request the same agent tools as a cloud provider, subject to whatever tool-permission flow the app applies. No extra network.
- `LocalModelsView.swift` (171 lines): SwiftUI list/download buttons only.

Fork modifications to existing files: 17 files (`src/ios/**` plus `project.pbxproj`). They add `.onDevice` enum cases and UI routing for the keyless provider, seed built-in models without a network fetch (`ProviderConfigStore.swift:1052-1063,3286-3288`), return `nil` endpoint (`:3516`), and return `true` for `hasAnyCredential` without a keychain read (`ProviderInstance.swift:313-314`). `project.pbxproj` adds the `Local` synchronized group (`:1579`), links `LlamaSwift` (`:67,1618,2967`), adds the package reference (`:3106,4982-4989`) and raises the app deployment target from 16.0 to 16.4 in three configs (`:4119,4566,4625`) — required by `llama.swift` iOS 16.4. No changes to `Info.plist`, entitlements, build phases, or existing provider network code.

**Verdict area 3: RISK.** Fork code itself passes inspection; the risk is dependency and artifact integrity: floating Swift package ranges with no lockfile, a prebuilt binary XCFramework dependency from a third-party package, unverified LAME/FFmpeg/Alpine tarballs fetched during the build, and unverified model downloads in the app.

---

## 4. Stealer and backdoor pattern search

| Pattern | Result | Evidence |
|---|---|---|
| Password / keychain theft | **No indicator.** Security framework imports are limited to the app's own keychain helpers; service names are app-owned: `com.openminis.app.provider.<instanceId>` (`src/ios/Providers/ProviderConfigStore.swift:3650,3678,3718,3736,3773,3797,3815,3837,3865,3887,3993,4013`), `com.openminis.app.rclone` (`src/ios/Views/Settings/NetworkMountStore.swift:358,603-664`), `com.openminis.app` device ID (`src/ios/Shared/DeviceIdentity.swift`). No `kSecAttrAccessGroup`; iOS sandbox prevents reading other apps' keychains. | inspected |
| Browser cookies / local storage | **No indicator.** Only the app's own `WKWebView` for chat preview / browser-use (`src/ios/Views/Chat/WebPreviewSheet.swift:59-89`), not Safari data. | inspected |
| Crypto wallet paths | **No indicator.** Grep found only a documentation comment in `src/ios/NativeOffloads/NFCOffload.m:46` that references a hardware-wallet SDK as an NFC passport reading example; no wallet files, paths or keys are read. | inspected |
| Keylogging | **No indicator.** No `CGEventTap`, `IOHIDManager`, keylogger code; iOS does not allow global key capture. | inspected |
| Screen capture | **No indicator.** No `ScreenCaptureKit`/`CGWindowListCreateImage`; `ChatTurnScreenshot` renders app chat content for sharing. | inspected |
| Microphone / camera | Present and user-triggered: `AVCaptureDevice` in `src/ios/Views/Chat/ChatInputBar.swift:698` (camera picker), speech via `SpeechRecognitionManager` / `VoiceInputPanel`. Usage strings at `src/ios/Info.plist:257,273,283`. Upstream, not changed by fork. | inspected |
| SMS / contacts | No `MessageUI`/`MFMessageComposeViewController`; contact, calendar, reminders, health, home, NFC, location tools live in `src/ios/NativeOffloads/*.m` (upstream) and require iOS permission. | inspected |
| Hidden background networking | No hidden host found. Background modes audio/fetch/location/remote-notification at `src/ios/Info.plist:289-296` keep scheduled agent tasks running (upstream design); all network code found is provider, iCloud, Tailscale, rclone or explicit diagnostics. | inspected |
| Hardcoded domains | 541 unique host strings in `src/ios`; fork adds only `huggingface.co` (see area 2). No suspicious domain added. | inspected |
| Dynamic code loading / eval | No `dlopen`/`dlsym`/`NSClassFromString` use for loading code. `evaluateJavaScript` is used by the in-app browser feature (`src/ios/Agent/BrowserUse/BrowserUseManager.swift:884+`), upstream. No base64-decoded payloads in workflow, scripts or fork code. | inspected |
| Jailbreak-like payloads / entitlements | No jailbreak tools or suspicious entitlements added. App entitlements are upstream: `src/ios/Minis.entitlements:5-41` (push development, HealthKit, HomeKit, iCloud/CloudKit, extended virtual addressing, NFC, WeatherKit, app group). `extended-virtual-addressing` is needed by the iSH emulator, not a jailbreak. An unsigned IPA has no valid signature; these entitlements only take effect if the signer's provisioning profile allows them. | inspected |
| Committed secrets / private keys | **None found.** No `.p12`, `.mobileprovision`, `.pem`, `.key`, `.env`, SSH key files tracked. Token-like grep hits are placeholders/tests: `AddProviderView.swift:1421` (`sk-ant-...`), tests (`CrashDiagnosticsExportTests.swift:51`, `LogRedactionTests.swift:38`). | inspected |

**Verdict area 4: PASS for source patterns; NOT TESTED for the compiled binary** (no build artifact exists).

---

## 5. Fork diff against upstream

Compared `OpenMinis/OpenMinis@91901db` → `Alot1z/OpenMinisOD@4df0699`: **391 files changed, 49,710 insertions(+), 36 deletions(-)**. Every fork commit is authored by `Alot1z <16801672+Alot1z@users.noreply.github.com>` (23 commits checked).

| Change group | Count | Review |
|---|---|---|
| `.agents/skills/**` | 354 added | Local agent workflow skill docs/scripts (BMad-style method). Not referenced by the Xcode project or workflow; not shipped in `Minis.app`. Not line-audited for this app audit; no secrets found by scan. |
| `skills-lock.json`, `_bmad/*`, `AGENTS.md` | 6 added | Development metadata; not shipped in the app. |
| `docs/bmad/**` | 8 added | Build/dev documentation. |
| `.github/workflows/main.yml` | 1 added | New CI + release workflow; audited in area 1. |
| `scripts/validate_unsigned_ipa.py` | 1 added | Local-only IPA structure validator; audited in area 1. |
| `src/ios/Providers/Local/*.swift` | 5 added | On-device provider; audited in area 3. |
| `src/ios/Minis.xcodeproj/project.pbxproj` | modified | Adds Local group, LlamaSwift package/product/link, deployment target 16.0→16.4 in three app configs. No new shell build phase. |
| Other `src/ios/**` files | 16 modified | `.onDevice` enum handling and UI routing only; no network, permission, keychain or file-system changes. |
| `Info.plist`, entitlements, `.gitmodules`, `deps/*.sh`, submodule gitlinks | 0 changed | Unchanged from upstream. |

Fork commits 23 total; early commits add the on-device provider and workflow, later commits only harden CI (runner label, Go pin, LLD, libarchive, annotations, dev-log updates).

**Verdict area 5: PASS.** The fork diff is limited to the unsigned-IPA workflow, validator, dev docs/skills and the on-device model provider. Nothing was added to collect or exfiltrate user data. The workflow and the provider are the two changes that affect the shipped app and its build, and both carry the supply-chain risks listed above.

---

## 6. What could not be checked from the cloud, and the shortest complete check

### Not checkable here

1. **Compiled binary and final IPA** — none exists. Latest workflow runs `51973155341` (push, 16:10–16:25Z), `51975162549` (dispatch, 16:26–16:41Z) and `51978054859` (dispatch, 16:50–17:05Z) all ended `completed failure` with the job `cancelled` before any runner step or artifact (GitHub API: 0 artifacts; each job was cancelled after 15 minutes of queueing). So no `Minis.app`, no Mach-O, no `llama.framework` and no IPA could be inspected.
2. **Resolved Swift package versions / checksums** — no `Package.resolved`; the 3 floating ranges resolve only during a build.
3. **Dynamic behaviour** — no network capture, no first-run test, no permission prompt check, no on-device test. All data-flow statements are source-level only.
4. **Third-party source line audit** — `llama.cpp`/`LlamaSwift`, `rclone`/`tailscale` Go module sources, iSH/PRoot submodule sources and the prebuilt `llama-cpp` XCFramework were not audited line by line; only pins, manifests and the app's own call sites were checked.
5. **Full 541-host list** — only grouped; the bulk is the upstream provider catalogue and bundled models.dev registry. The complete extraction can be reproduced with the grep in this report's method (URL regex over `src/ios`).
6. **PC tools** — `agent-tools MCP`, `mcp-gateway`, `hooks live`, `context-mode`, on-disk `.agent-tools` skills and PC-local integrations were unreachable from this cloud workspace (no `.agent-tools` directory exists here). A cloud tool search did list the remote `wolfram` and `hardground-botkeep` connectors; neither was used because this audit needed only local git/file inspection.

### Shortest path for the device owner before installing

1. Wait for one workflow run on commit `4df0699` that reaches the end (`completed success`); download the `OpenMinisOD-unsigned-ipa` artifact and `build-logs`.
2. Check `OpenMinisOD-unsigned.ipa.sha256` against the downloaded IPA (`shasum -a 256 OpenMinisOD-unsigned.ipa`), and read `IPA-VALIDATION-REPORT.md`: every check must say PASS; confirm the report names `4df0699`, Xcode 26.2, SDK 26.2 and `IPHONEOS_DEPLOYMENT_TARGET=16.4`.
3. Before signing, run on a Mac (or ask for these in the artifact report): `unzip -l OpenMinisOD-unsigned.ipa`, `plutil -p Payload/Minis.app/Info.plist`, `codesign -d --entitlements :- Payload/Minis.app` (should be unsigned), `otool -L` on `Minis.app/Minis` and embedded frameworks for unexpected libraries, and `strings` for unknown host names.
4. On the iPhone, install with your own signing tool and keep the first session on a network monitor/DNS log. Confirm that the app only contacts hosts you expect (your chosen AI provider, Hugging Face when you download a model, Apple services) and that no contacts/photos/location/health prompts appear until you use the tool that needs them.
5. If you use the On-device provider, download one model only from a repo you trust, and verify its SHA-256 against the Hugging Face file page before loading it. Do not use community GGUF files you have not verified.
6. Do not grant Health, HomeKit, NFC, Contacts, Location or local-network access unless you need the matching agent tool; the app cannot use them without iOS permission, and an unsigned/re-signed build may simply fail features whose entitlements your profile lacks.

---

## Tool and skill record

- **hill-climb**: read the skill instructions. It defines a scored loop over one numeric check. This audit is a one-shot read-only review with no test harness and no editable target, so no climb was started; its rule of one verifiable claim per finding and keeping unverified items (binary/runtime) in a separate holdout was applied.
- **trueline**: read the skill instructions (six fields: objective, evidence, constraints, format, scope, failure rule). Applied to this brief as a spec: objective = one audit report; evidence = file:line for every verdict; constraints = read-only plus one file, no inventions; scope = `Alot1z/OpenMinisOD@4df0699`, no upstream changes; failure rule = items not observable from the cloud are marked NOT TESTED. Its local CLI path is a Windows checkout that is not present here, so no `trueline` command was run.
- **Cloud tools used:** read-only git (`status`, `log`, `diff`, `fetch` into `FETCH_HEAD` without touching working tree), file reads, grep/code search, Python host extraction, GitHub public API (runs/jobs/artifacts), `read_url` for the `llama.swift` 3.2.0 manifest, and one cloud tool search for MCP connectors.
- **No write to any remote; upstream untouched; no signing, building, or installing was attempted.**
