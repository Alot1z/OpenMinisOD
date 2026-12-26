# Development log

## Session summary

Date: 2026-12-26. Branch: `feat/on-device-unsigned-ipa`.
Author on commits: `Alot1z`.

## What was built

### BMad v7
- Ran `npx bmad-method@7.3.0 install -d . -m method -t cursor -y --no-telemetry --copy`.
  The official installer created `.agents/skills/` (25 BMad skills) and
  `skills-lock.json` (source `bmad-code-org/BMAD-METHOD`, commit
  `2047f07bc848a1f92fa28790237092cf3d260427`). BMad v7 does not create a
  `_bmad/` folder itself, so `_bmad/manifest.yaml`, `_bmad/agents.md` and
  `_bmad/workflows.md` were added by hand as the repo manifest and indexes.
- Wrote the planning set under `docs/bmad/`.

### Goal 1 — On-device provider
New files under `src/ios/Providers/Local/`:
- `LocalModelCatalog.swift` — catalog (Apple model + 11 GGUF entries across all
  requested families), sizes from the Hugging Face tree API.
- `LocalModelManager.swift` — download manager.
- `LocalLLMEngine.swift` — llama.cpp engine wrapper + cache.
- `LocalProvider.swift` — Foundation Models runner, prompt flattening, JSON
  tool protocol, `LocalProvider`, `LocalAgentProvider`.
- `LocalModelsView.swift` — SwiftUI model list/download UI.

Modified:
- `ProviderTypes.swift`, `LLMTypes.swift`, `LLMProviderFactory.swift`,
  `AIChatViewModel+ProviderFactory.swift`, `ProviderInstance.swift`,
  `ProviderConfigStore.swift`, `ProviderMigration.swift`, `BackupSecrets.swift`,
  `QuotaAdapters.swift`, `AIChatViewModel+ContextUsage.swift`,
  `DebugRPCProviderChat.swift`, `ModelUseOffloadBridge.swift`,
  `VoiceProviderFactory.swift`, `AddProviderView.swift`,
  `ProviderInstanceDetailView.swift`, `ProviderInstancesView.swift`.
- `src/ios/Minis.xcodeproj/project.pbxproj`: added a synchronized group for
  `Providers/Local` and the `llama.swift` 3.2.0 SwiftPM package (binary
  XCFramework product `LlamaSwift`).

### Goal 2 — CI workflow
- Replaced `.github/workflows/main.yml` with the unsigned IPA build.

## Decisions and deviations
- **llama.cpp over MLX Swift** — GGUF is the requested format and the
  download source; `LlamaSwift` gives an iOS device XCFramework without adding
  C++ sources to the Xcode project. See `architecture.md`.
- **Bonsai Q2_0 only** — upstream llama.cpp b13368 has no `PTQ1_0` tensor type;
  only `Q2_0` runs upstream (b11556+). The catalog uses `Q2_0` and says so.
- **JSON tool protocol** — avoids per-family native tool parsers; uniform for
  Apple and GGUF models. Small models can still get it wrong.
- **Keyless instance uses `credentialType: .apiKey` with no stored key** —
  avoids adding a third `ProviderCredential` case and its many switch sites;
  `hasAnyCredential` and UI show on-device as keyless.
- **BMad v7 layout** — installer puts skills in `.agents/skills`, not `_bmad`;
  `_bmad/` holds the manifest/index requested by the user.

## Verification done in this workspace
- Git: cloned with submodules; `git submodule update --init --recursive`
  succeeded (`deps/ish`, `deps/proot`, nested submodules).
- Network: could reach GitHub, Hugging Face API and npm.
- Model data: catalog file names and sizes fetched from the Hugging Face API
  (`/api/models/<repo>/tree/main`).
- llama.cpp API: function names and signatures checked against
  `ggml-org/llama.cpp` tag `b13368` `include/llama.h` (e.g.
  `llama_chat_apply_template` takes 6 arguments, `llama_tokenize`,
  `llama_sampler_init_top_p(p, min_keep)`, `llama_memory_clear`).
- Foundation Models API: signatures checked against Apple documentation
  (`LanguageModelSession`, `respond(to:options:)`, `GenerationOptions`,
  `SystemLanguageModel.availability`).
- Static checks on changed Swift files: brace/paren/bracket balance script
  (one pre-existing-looking paren mismatch in `ModelUseOffloadBridge.swift`
  from crude comment stripping; the edit there added no parentheses).
- YAML: workflow written; `pyyaml` not installed in the workspace, so no
  parser check was run.

## What was NOT verified
- **No Swift compile**: the workspace is Linux with no `swiftc`, no Xcode and
  no iOS SDK. None of the new or changed Swift was compiled or run.
- **No CI run**: the GitHub Actions workflow was not dispatched from here and
  no macOS runner was available.
- **No on-device run**: no iPhone was available. Apple Foundation Models,
  llama.cpp inference, download manager and tool parsing are untested at
  runtime.
- **No `xcodebuild` / pbxproj parser**: the project file edits were written by
  a script and checked by grep, not opened in Xcode.

## PC tools / skills status
- agent-tools MCP (10 tools), mcp-gateway, session-start, pre-machine-write,
  stop-proof hooks, context-mode, and the `.agent-tools` skills
  (bmad-*, hill-climb, rea, 100x-engineer-skill, pstack, thepillars, sources,
  mcpskills-cli-rust, trueline, verification-before-completion,
  technical-writing) were **not reachable** — the PC is offline.
- MCP tool search returned only two reachable servers: hardground-botkeep and
  wolfram. Neither was needed, so no tool was called on them.
- Reachable MCP servers in this session: `hardground-botkeep` (2 tools) and
  `wolfram` (3 tools); neither was needed for this task, so no tool was called
  on them. Tool search for agent-tools returned no matches.
- BMad skills were installed into the repo by the official installer; the
  active agent surface in this chat did not load them as callable skills.

## Second pass — provider fixes, release workflow, verification

Date: 2026-12-26. Same branch `feat/on-device-unsigned-ipa`.

### Code fixes (found by reading the real files and by a Linux Swift 6.0.3 check)
- **Sampler pointer type (real compile error).** The pinned llama.cpp header
  imports `llama_sampler_chain_init` and the sampler init functions as
  `UnsafeMutablePointer<llama_sampler>`, not `OpaquePointer`. `LocalLLMEngine`
  now uses that type. Verified by type-checking `LocalLLMEngine.swift` against
  the real b13368 `llama.h` / `ggml*.h` headers on Linux: 0 errors, only the
  expected deprecation warnings for `llama_decode` and `llama_batch_get_one`
  (b13368 marks both deprecated but keeps them; the replacements are the new
  `llama_process` / `llama_batch_ext_*` API, which needs more code).
- **Missing `import Combine`** in `LocalModelManager.swift` (uses
  `ObservableObject` / `@Published`) — added.
- **Streaming text block start.** The agent loop creates a text block only on
  `contentBlockStart(.text)`; `textDelta` without it is dropped. The local
  provider now emits `contentBlockStart(.text)` before the first delta, for
  both llama.cpp and Apple paths.
- **Stream vs tool-call hold-back.** The stream now waits for the first
  non-space character: plain text streams live; output that starts with `{`
  is held and shown as text if it is not a tool call. Prose with braces can
  no longer be mistaken for a tool call; the parser requires the whole trimmed
  output to be one JSON object (optional code fence allowed).
- **Context trimming.** The old code kept only the newest tokens of the whole
  prompt, which could drop the system prompt and tool list. The engine now
  drops the oldest non-system messages and re-renders until it fits, keeps
  at least half the window for input, and caps output at 2048 tokens.
- **Plain low-memory messages.** Load, context and decode errors now say the
  iPhone may be low on memory and suggest closing apps or picking a smaller
  model. A second request on the same loaded model while it is busy returns a
  plain "still answering" message instead of sharing one KV cache.
- **Unload to free memory.** `LocalEngineCache.unload`, `unloadAll` and
  `loadedModelID`; deleting a model unloads it first; the model list shows
  "Loaded in memory" with an Unload button; a memory warning unloads the
  cached model (an answer in progress is stopped first).
- **On-device provider screen.** The cloud-only sections (Credential, Custom
  Base URL, Network route, Quota, Thinking Rules, cloud model list, Add Custom
  Model) are hidden for On-device. The list shows the catalog with install,
  size, progress, cancel, delete, unload and Apple availability. The provider
  row shows "On-device · No key needed" instead of "API Key".
- **Models seeded at add time.** `ProviderConfigStore.addInstance` now seeds
  the 12 local models synchronously for `.onDevice` (no async fetch, works
  offline), so the chat picker shows them right away.

### Workflow
- Added `permissions: contents: write`.
- Added `release-tag` step: `v0.1-ondevice-$(date -u +%Y%m%d)`.
- Added `softprops/action-gh-release@v2` step after `upload-artifact`, gated
  to `refs/heads/main` or `refs/tags/*`, attaching `OpenMinisOD-unsigned.ipa`
  with `secrets.GITHUB_TOKEN`. A manual run on a feature branch still
  uploads the artifact and publishes no release.

### Verification in this pass (captured)
- Installed the Swift 6.0.3 Linux toolchain in the workspace for checking.
- `swiftc -typecheck -swift-version 5` on `LocalLLMEngine.swift` against the
  real llama.cpp b13368 headers: 0 errors.
- `swiftc -typecheck` on `LocalModelCatalog.swift`, `LocalLLMEngine.swift`,
  `LocalModelManager.swift`, `LocalProvider.swift` with small stand-ins for
  the app types: 0 errors.
- `swiftc -parse` on all changed Swift files: 0 errors. `ProviderConfigStore`
  has one pre-existing upstream Swift 6.1 trailing-comma parameter that the
  Swift 6.0.3 parser rejects; with that comma removed in a temp copy the whole
  file parses cleanly.
- A Linux test binary linked the real local provider code and `LocalLLMEngine`
  against the real b13368 C structs with stub C functions (fake token output,
  no real inference): 26 of 26 checks passed (catalog, tool parser, prompt
  flattening, plain stream, leading whitespace, tool-call stream, prose with
  braces, non-tool JSON, loaded state, unload, non-agent sendMessage, missing
  model message).
- Workflow YAML: `yaml.safe_load` failed to run because PyYAML is not
  installed in the workspace; the file was read line by line instead.
- llama.cpp source at b13368 read to confirm `llama_batch_get_one` with a
  null logits array outputs only the last token, and `DEPRECATED` is
  `__attribute__((deprecated))` (warning, not unavailable).

### Still not verified
- No iOS compile (`xcodebuild`), no SwiftUI type-check (no SwiftUI on Linux),
  no Apple Foundation Models compile (no iOS SDK), no workflow run, no
  on-device run. The first GitHub Actions run remains the real compile check.
- Apple Foundation Models and real llama.cpp inference are untested at runtime.

## Third pass - G1 config audit, G2 build workflow, G3 IPA validation

Date: 2026-12-26. Branch `feat/on-device-unsigned-ipa`.

### G1
- Parsed `project.pbxproj` with an OpenStep parser and read both shared schemes.
  Minis app and the three extensions are Swift 5.0; only the test targets are
  Swift 6.0 / iOS 26.2. Project-level iOS target is 16.0; Minis app configs were
  16.0/16.0/16.0 (Debug/Release/Release-AppStore).
- LlamaSwift 3.2.0 (`exactVersion`) needs iOS 16.4+ (device only), Swift 6.0+
  tools. Downloaded its XCFramework: sha256 matches the Package.swift checksum
  `00ecc2c07b9f3c8fbbc428015e11757b431eec126ef8761b5f67dc18fa40fef6`; slice
  `ios-arm64` only; framework plist `MinimumOSVersion 16.4`; binary is a Mach-O
  arm64 dynamic library with `LC_BUILD_VERSION platform 2 minos 16.4 sdk 16.4`.
- Correction: set Minis app target `IPHONEOS_DEPLOYMENT_TARGET = 16.4` in all
  three configs (3 lines). No other target changed.
- Target membership: `Providers/Local` sync group is in the Minis target only;
  extensions have explicit source lists with no Local files; LlamaSwift is
  linked only by Minis.
- Runner facts: `macos-15` image 20261215 has `Xcode_26.2.app` (17C52) with
  iOS 26.2 SDK; default image Xcode is 16.4, so the workflow pins 26.2.
- G1.4 `-showBuildSettings` runs in CI (not possible in the Linux workspace);
  the workflow saves full output and checks the key settings.
- Full report: `docs/bmad/g1-config-audit.md`.

### G2/G3 workflow changes
- Workflow trigger: `workflow_dispatch` plus a `push` trigger for `main` and
  `feat/on-device-unsigned-ipa` (no dispatch token in the cloud workspace).
  Release step still runs only on `main` or tags.
- Pinned Xcode 26.2 and required iOS 26.2 SDK; printed macOS, arch, Xcode, SDK,
  Swift and trigger. Removed `|| true` from Metal Toolchain (now required and
  verified). Required Go 1.25+.
- Native cache key covers recursive submodule SHAs, Xcode/SDK versions, toolchain
  version hash, dependency scripts, FFmpeg patch and rclone-mobile sources.
  Native artifacts are listed with `lipo -archs` and byte sizes.
- Build: Release, generic iOS device, `CODE_SIGNING_ALLOWED=NO`, full log saved.
- Package: `Payload/Minis.app` copied whole; `OpenMinisOD-unsigned.ipa`.
- Validation: `scripts/validate_unsigned_ipa.py` (112 checks in a Linux mock
  run) checks zip, layout, plists, arm64 device binaries, extensions, expected
  frameworks (7 FFmpeg + llama + VAD), dylib dependencies, entitlement files and
  unsigned state; exits non-zero on failure and the workflow fails.
- Artifacts: IPA, sha256, `IPA-VALIDATION-REPORT.md`, `IPA-FILE-LISTING.txt`,
  `xcodebuild.log`, `toolchain-report.md`, native artifacts, build settings.
- Local checks: YAML parsed (19 steps), every run block passes `bash -n`,
  validator positive test 112/112 pass and 6 negative IPAs all exit 1.
- Also fixed a tuple-keypath risk in `LocalModelsView` (family groups now use
  an Identifiable struct) and checked the local files against the real
  `AgentProvider`, `LLMTypes` and `LLMProvider` signatures.

### CI runs
- Push `b1c8841` -> run 51928916235: job 160553204152 cancelled without any
  step. Job page: "Internal server error", "The job was not acquired by Runner
  of type hosted even after multiple attempts", macOS arm64 capacity notice.
  This is the same infrastructure failure as run 51924660139 (15 min queue).
- Push `3686db8` -> run 51930841138 got a runner at 10:03:44 UTC and ran
  steps until 10:08:27, then failed at "Build native dependencies (order from
  BUILDING.md)" with exit code 1 (annotation only says exit code 1; logs need
  sign-in). Per-script log capture plus error annotations were added in
  `c16e4df` so the next run reports which script failed and its last lines.
- Push `c16e4df` -> run 51932832646 cancelled at 10:26:55 without a step:
  same "job was not acquired by Runner of type hosted" capacity error.
- Push `7788291` -> run 51934688516 cancelled at 10:43:34 without a step:
  same capacity error, third queue cancellation in a row on macos-15.
- Switched the runner label to `macos-26` (still GitHub-hosted macOS arm64,
  same pinned Xcode 26.2 and iOS 26.2 SDK) as a capacity workaround.

- Push `5a5f6dc` (`macos-26`) -> run 51936412365 acquired a runner at 10:49:56
  UTC and failed at 10:55:18 in "Build native dependencies". The new error
  annotations named the failing script: `./deps/build_ish.sh`, with
  `clang: error: invalid linker name in argument '-fuse-ld=lld'`.
  `build_lame.sh` and `build_ffmpeg.sh` passed before it.
- Root cause: `libish.a` depends on the arm64 VDSO custom target
  (`deps/ish/meson.build` includes `vdso` in `libish` sources).
  `vdso/arm64/meson.build` picks Homebrew LLVM clang
  (`/opt/homebrew/opt/llvm/bin/clang`) and compiles the VDSO with
  `-fuse-ld=lld`, but `llvm` is keg-only and its `ld.lld` is not on `PATH`,
  so clang rejects the linker name and the main ninja build fails. The
  artifact `build-logs` exists (35,434 bytes, sha256
  `7120e15c3a40896dcce244f33831bcfde637ff16d5eb9f918d503b68c68c9816`) but
  artifact download returns 401 without authentication.
- Fix: workflow step "Expose Homebrew LLVM linker for iSH VDSO" creates a
  symlink dir `$RUNNER_TEMP/llvm-linker-bin/ld.lld` -> LLVM `ld.lld`
  (installs the `lld` formula only if the llvm keg lacks it), adds that dir to
  `GITHUB_PATH`, checks it is executable and records its version in the
  toolchain report. Native failure annotations now also print the last 5
  error-matching log lines plus the last 4 log lines, because buffered stdout
  can push the fatal line out of a plain `tail -n 10`.

- Push `edbc373` (ld.lld fix) -> run 51937961026 stayed queued on `macos-26`
  from 10:58:54 and was cancelled at 11:14:29 UTC without a runner (capacity).
  The ld.lld fix has not executed yet.

- Push `ec73fa8` -> run 51939726319 acquired a runner at 11:20:46 UTC and ran
  to 11:25:58 in "Build native dependencies". The new ld.lld step passed.
  `build_lame.sh`, `build_ffmpeg.sh`, `build_ish.sh` and
  `prepare_alpine_rootfs.sh` all passed; the failure is now
  `./deps/build_rclone_ios.sh`.
- The improved annotation block did not print its grep/tail lines because
  `set -o pipefail` made an empty `grep` match abort the failure block before
  the tail lines. Fixed by capturing `grep`/`tail` output with `|| true`
  first. Note `build_rclone_ios.sh` builds a device and a simulator slice
  (`GOOS=ios GOARCH=arm64`, `go 1.25.5` in go.mod, rclone v1.75.0).

- Push `3fc8684` (annotation fix) -> run 51941151822 queued from 11:28:04 and
  was cancelled at 11:43:46 UTC without a runner (capacity). No step ran; the
  rclone error diagnostics are still pending.

- Push `5e9533c` -> run 51942881327 queued from 11:44:05 and cancelled at
  11:59:44 UTC without a runner (capacity). Second queue cancellation in a
  row on `macos-26`; runner label switched back to `macos-15` (same Xcode 26.2
  and iOS 26.2 SDK). Neither `3fc8684` nor `5e9533c` has executed yet.

- Push `84fc037` (`macos-15`) -> run 51944584005 queued from 12:00:13 and
  cancelled at 12:15:49 UTC without a runner (capacity). Third queue
  cancellation in a row; the rclone diagnostics and Xcode build have still
  not run.

- Push `0355785` -> run 51946382998 got a runner at 12:16:19 UTC and failed
  at 12:22:14 in "Build native dependencies" at `./deps/build_rclone_ios.sh`
  with (annotations now showing the error lines):
  `# github.com/go-json-experiment/json`,
  `alias.go:618:21: undefined: json.SkipFunc`,
  `alias.go:957:14: undefined: json.DiscardUnknownMembers`.
- Root cause: `deps/rclone-mobile/go.mod` pins `go 1.25.5`, but the workflow
  installed the latest Homebrew Go (newer than 1.25), whose standard library
  does not provide the json symbols this pinned `go-json-experiment/json`
  snapshot aliases. Fix: removed `go` from the Homebrew install and added
  `actions/setup-go@v5` with `go-version: '1.25.5'` (`cache: false`); the
  workflow now requires exactly `go1.25.5` for the native build. Native
  cache key includes `go version` and no longer lists brew `go`.

- Push `63c00c0` (Go 1.25.5 pin) -> run 51947305321 queued from 12:24:30 and
  cancelled at 12:40:06 UTC without a runner (capacity). No step ran.

- Push `61ffc28` -> run 51949078179 queued from 12:40:24 and cancelled at
  12:56:02 UTC without a runner (capacity). No step ran.

- Push `f960dc3` -> run 51950820407 queued from 12:56:21 and cancelled at
  13:12:01 UTC without a runner (capacity). No step ran; the Go 1.25.5 pin
  (`63c00c0`) is still unexecuted.

- Push `a6a6159` -> run 51952639655 queued from 13:12:26 and cancelled at
  13:28:02 UTC without a runner (capacity). No step ran. This was the last
  retry; G2 build and G3 IPA remain blocked on GitHub-hosted macOS arm64
  runner capacity.

### Current state (blocked on runner capacity)
- G1: complete. `IPHONEOS_DEPLOYMENT_TARGET = 16.4` for the Minis app target;
  audit and CI evidence in `g1-config-audit.md`.
- G2: partial evidence only. In run 51939726319 (commit `ec73fa8`), the
  native steps `build_lame.sh`, `build_ffmpeg.sh`, `build_ish.sh` and
  `prepare_alpine_rootfs.sh` passed on Xcode 26.2 / iOS 26.2 SDK after the
  `ld.lld` fix. Run 51946382998 (commit `0355785`) failed in
  `build_rclone_ios.sh` with a Go toolchain mismatch
  (`go-json-experiment/json`: undefined `json.SkipFunc` and
  `json.DiscardUnknownMembers`). Commit `63c00c0` pins Go 1.25.5 via
  `actions/setup-go@v5`, but that commit has not executed because every run
  after it (51947305321, 51949078179, 51950820407, 51952639655) was cancelled
  in the queue with the GitHub capacity error.
- G2 not reached: `-showBuildSettings`, the Release device `xcodebuild`, the
  Swift compile/link and the real first compile errors.
- G3 not reached: no `OpenMinisOD-unsigned.ipa`, no sha256, no validation
  report, no release asset.
- Latest commit `a6a6159` on `feat/on-device-unsigned-ipa` contains the Go
  1.25.5 pin (workflow) plus this log. To continue, re-run run 51952639655 or
  dispatch the workflow on the branch when a runner is available.

- Manual `workflow_dispatch` run 51954905144 (attempt 1, event
  `workflow_dispatch`, ref `feat/on-device-unsigned-ipa`, commit `4b80fb7`)
  queued from 13:32:35 and its job was cancelled at 13:47:39 UTC without a
  runner (capacity). No step ran. Classified as BLOCKED infrastructure, not a
  build failure.

### Runner fallback to `macos-15-intel`
- Compatibility checked before the switch: docs.github.com maps the
  `macos-15-intel` label to the Intel image readme
  `images/macos/macos-15-Readme.md`; that readme (image version
  `20261215.0925.1`, macOS 15.8.3) lists `/Applications/Xcode_26.2.app`
  (build 17C52) and `iphoneos26.2` (Xcode 26.2, 26.3).
  `images/macos/toolsets/toolset-15.json` `x64` lists `Xcode_26.2_Universal`
  with the iOS 26.2 runtime. The pinned Xcode/SDK assertions are unchanged
  and the build target stays arm64 iOS device.
- Cache fingerprint: `Compute native dependency cache key` now also records
  `brew list --versions lld`, `command -v ld.lld` and
  `ld.lld --version | head -1` inside the toolchain hash, so a linker change
  cannot reuse native outputs built with a different linker.

- Run 51956734135 (job 160640652257) on `macos-15-intel`, commit `0ab1e17`,
  started at 13:50:05 UTC. Steps 1-5 passed (runner acquired, Go 1.25.5,
  Xcode 26.2 and iOS SDK 26.2 assertions). Step 6 "Install Homebrew packages"
  stayed on `brew install ninja llvm libarchive pkg-config` from 13:51:16 to
  15:51:34 UTC (2 h 00 m) and was cancelled. Cause: Homebrew has no macOS
  x86_64 bottles for these formulas (formula API lists only arm64 macOS and
  x86_64 Linux bottles), so Homebrew compiled LLVM from source on Intel.

### Source-build fix on the Intel runner
- Homebrew step now runs bottle-only on arm64 (`--force-bottle`,
  `HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_FROM_API=1`, 600 s timeout
  per install, fails if output shows a source build) and has a 20 minute step
  timeout. On Intel it installs nothing through Homebrew: it verifies the
  preinstalled ninja, pkgconf and Homebrew LLVM 18.1.8 at
  `/usr/local/opt/llvm@18` (readme lists clang; the Homebrew llvm@18 formula
  builds `lld` and tests `-fuse-ld=lld`), and links `/usr/local/opt/llvm` to
  it so `deps/build_ish.sh` finds the LLVM clang.
- `ld.lld` is found from the existing LLVM prefix (no `brew install lld`) and
  exposed on `GITHUB_PATH` through `$RUNNER_TEMP/llvm-linker-bin`; its path and
  version stay in the native cache key.
- libarchive has no Intel bottle either, so when it is absent the workflow
  builds the pinned libarchive 3.8.12 tarball with a SHA-256 check
  (`eee4c0cd...`), shared library only, into `/usr/local/opt/libarchive`, in a
  15 minute step. All optional codecs/crypto are off except zlib.

### Not yet done
- No successful compile or IPA yet; no real artifact sha256 or validation
  report from the runner. Pending a runner and then fixing any first real
  compile/link error from the log.

## IPA-SAFE-001: arm64 runner and integrity pins (commit 02e5089)
- Commit 02e5089 on feat/on-device-unsigned-ipa moves build-ios to
  runs-on: macos-15 (arm64) and adapts tools to /opt/homebrew: preinstalled
  ninja, pkgconf, Homebrew LLVM; links the default llvm prefix to the
  installed LLVM; exposes ld.lld at $RUNNER_TEMP/llvm-linker-bin on
  GITHUB_PATH; the native cache key keeps the lld path and version.
- Install step keeps the 20-minute timeout, --force-bottle, 600 s per install,
  HOMEBREW_NO_AUTO_UPDATE=1 and the fail-fast source-build guard. libarchive
  keeps the 15-minute timeout and the pinned 3.8.12 tarball
  (SHA-256 eee4c0cd98fd69ca77fa1d8aaca8fc5ecbb93551f3f577ab4fa81cee86faa950)
  and tries an arm64 bottle first.
- Pins: meson==1.13.1 (version check after install). LAME 3.100 tarball
  SHA-256 ddfe36cab873794038ae2c1210557ad34857a4b6bdc515785d1da9e175b1da1e;
  FFmpeg 6.1.2 tar.xz SHA-256
  3b624649725ecdc565c903ca6643d41f33bd49239922e45c9b1442c63dca4e38;
  Alpine 3.21.0 aarch64 minirootfs SHA-256
  f31202c4070c4ef7de9e157e1bd01cb4da3a2150035d74ea5372c5e86f1efac1.
  Each build script verifies the hash and fails with expected and got values;
  the downloaded release files matched these hashes in this session.
- Actions pinned to commit SHAs: checkout 11d5960a326750d5838078e36cf38b85af677262;
  setup-go 40f1582b2485089dde7abd97c1529aa768e1baff;
  cache 0057852bfaa89a56745cba8c7296529d2fc39830;
  upload-artifact ea165f8d65b6e75b540449e92b4886f43607fa02;
  download-artifact d3f86a106a0bac45b974a628896c90dbdf5c8093;
  action-gh-release 3bb12739c298aeb8a4eeaf626c5b8d85266b0e65.
  Top-level permissions are contents: read. Only the separate release job
  (needs build-ios, main/tags only, ubuntu-latest) has contents: write, so a
  feature-branch run creates no Release.
- On-device models: LocalModelDescriptor now requires sha256. All 11 GGUF
  entries carry the SHA-256 of their Hugging Face LFS object; the Apple
  system model stays nil and is never downloaded. LocalModelManager verifies
  the chunked SHA-256 after download and before moving the file, deletes the
  temp file and sets an error with expected and got hash on mismatch.
  verifiedInstalledURL checks the installed file before the engine loads,
  deletes it and throws modelChecksumMismatch(displayName, expected, got).
  Offered models and providers are unchanged.
- Verification done locally: YAML parses; all workflow run blocks pass
  bash -n; the three shell scripts pass bash -n; Swift files were not compiled
  (no Swift toolchain in the cloud workspace).
- Push run 51982129753 (event push, commit 02e5089) queued from 17:24:07 and
  its job was cancelled at 17:39:48 UTC without a runner (runner_id 0, zero
  steps). Manual workflow_dispatch run 51984122241 (run 24) queued and was
  cancelled after about 15 minutes, again without a runner. Both job pages
  showed: The job was not acquired by Runner of type hosted even after
  multiple attempts; and: Due to capacity constraints, jobs targeting macOS
  arm64 runners may experience longer queue times.
- No runner was assigned, no step ran, no artifact exists and no Release was
  created. Part 4 (completed run, IPA artifact and SHA-256) is BLOCKED on
  GitHub-hosted macOS arm64 capacity; code and pins are pushed in 02e5089.

## IPA-SAFE-002: local pins, provenance and permission review (no runner)
- Swift package pins in src/ios/Minis.xcodeproj/project.pbxproj:
  RealTimeCutVADLibrary upToNextMajorVersion 1.0.0 -> exactVersion 1.0.14;
  swift-cmark upToNextMajorVersion 0.4.0 -> exactVersion 0.9.0;
  SwiftMath upToNextMajorVersion 1.7.3 -> exactVersion 1.8.1. SwiftAnthropic
  (exactVersion 2.2.0) and llama.swift (exactVersion 3.2.0) are unchanged.
  The tags exist upstream; all five references are now exactVersion.
- Package.resolved was not added: the cloud workspace has no Xcode, Swift or
  SwiftPM toolchain, so a trustworthy resolved file cannot be produced here.
  The pbxproj pins are the committed pin; a real Mac build can generate and
  commit Package.resolved after resolving.
- Workflow step Write build provenance (after IPA validation) writes the
  source commit, resolved Swift package list (Package.resolved when present,
  else the declared pbxproj pins), runner OS and architecture, Xcode version,
  iOS SDK version, workflow run id and artifact SHA-256 into
  build/reports/BUILD-PROVENANCE.md, dist/BUILD-PROVENANCE.md and
  GITHUB_STEP_SUMMARY. It checks the artifact hash against the .sha256 sidecar.
  dist/BUILD-PROVENANCE.md is in the OpenMinisOD-unsigned-ipa upload artifact.
  The step reads no secrets or tokens.
- docs/bmad/permission-review.md reviews all 21 usage descriptions in
  src/ios/Info.plist, plus background modes, ATS, Bonjour, NFC identifiers and
  entitlements. No keys were removed; upstream owns Info.plist.
- Local checks passed: YAML parse, bash -n for every workflow run block, plist
  parse for the four Info.plist files and four entitlements files, pin grep
  (5 exactVersion, 0 upToNextMajorVersion), tag proof with git ls-remote, and
  a local dry run of the provenance step for both the Package.resolved and
  fallback pin paths. No workflow was dispatched and no build was run.
