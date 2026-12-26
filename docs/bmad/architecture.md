# Architecture — On-device models + unsigned IPA

## 1. Context

The app wants one model call path for cloud and local. Cloud providers live in
`src/ios/Providers/**` and implement:

- `LLMProvider` — simple chat (`sendMessage`, `streamMessage`), used by titles,
  quick tests and sub-tasks.
- `AgentProvider` — streaming with tools (`streamAgentMessage`), used by the agent loop.

Provider instances are `ProviderInstance` rows (type + credential); models are
`ModelEntry` rows rebuilt from `LLMModel`. `ProviderConfigStore` seeds
`ProviderType.builtInModels` when an instance is added. `LLMProviderFactory`
and `AIChatViewModel.makeAgentProvider` map a `ProviderType` to a concrete
provider.

## 2. On-device provider integration

```
ProviderType.onDevice ("On-device")
  ├─ builtInModels  -> LocalModelCatalog.allLLMModels
  ├─ hasAnyCredential -> true (no key)
  ├─ LLMProviderFactory -> LocalProvider
  ├─ AIChatViewModel    -> LocalAgentProvider
  └─ ProviderConfigStore.fetchModels -> compiled-in catalog (no network)
```

New code lives under `src/ios/Providers/Local/`, registered in the Xcode
project as a `PBXFileSystemSynchronizedRootGroup` named `Local` (path `Local`)
under the `Providers` group, and listed in the `Minis` target's
`fileSystemSynchronizedGroups`. New files in that folder are compiled
automatically; no per-file pbxproj entries are needed.

| File | Role |
|---|---|
| `LocalModelCatalog.swift` | Descriptor model, engine kind, catalog of Apple + 11 GGUF models, download URLs, sizes, licenses, notes |
| `LocalModelManager.swift` | `URLSessionDownloadDelegate` download manager; progress, cancel, delete, installed set, errors; files in `Application Support/LocalModels` |
| `LocalLLMEngine.swift` | `LlamaEngine` over llama.cpp C API; `LocalEngineCache` keeps one loaded engine |
| `LocalProvider.swift` | Errors, Apple Foundation Models runner, prompt flattening, JSON tool-call protocol, `LocalProvider`, `LocalAgentProvider` |
| `LocalModelsView.swift` | SwiftUI model list with sizes and download/delete controls, embedded in the provider detail screen |

### 2.1 Engine choice: llama.cpp

We chose **llama.cpp** over MLX Swift:

1. The requested model families are distributed as **GGUF**. llama.cpp
   consumes GGUF directly. MLX Swift needs MLX-format converted weights, which
   are not the requested files.
2. Ternary Bonsai 2 is a GGUF release. llama.cpp upstream (b11556+) reads its
   `Q2_0` pack. MLX has separate 2-bit conversions.
3. `mattt/llama.swift` ships a prebuilt XCFramework for iOS device arm64,
   which is exactly the destination the unsigned IPA workflow builds. No
   compiler integration for C/C++ sources is needed in the Xcode project.
4. One SwiftPM product (`LlamaSwift`, exact 3.2.0 = llama.cpp b13368) is wired
   into `Minis.xcodeproj` (`XCRemoteSwiftPackageReference`,
   `XCSwiftPackageProductDependency`, `PBXBuildFile`, Frameworks phase and
   `packageProductDependencies`).

Ternary Bonsai note: the repository offers `PTQ1_0`, `PQ2_0` and `Q2_0`
packs. The model card states that upstream llama.cpp runs `Q2_0` from b11556
and does **not** read `PTQ1_0` / `PQ2_0` (those need the PrismML fork). The
pinned b13368 header has the `TQ1_0` / `TQ2_0` / `Q2_0` tensor types but no
`PTQ1_0` tensor type, so the catalog offers only `Q2_0`.

### 2.2 Apple Foundation Models

`AppleFoundationRunner` is compiled under `#if canImport(FoundationModels)`
and marked `@available(iOS 26.0, *)`. `AppleFoundationSupport` wraps it with
runtime availability checks so the app still builds for older OS targets.

- Availability: `SystemLanguageModel.default.availability`.
- Session: `LanguageModelSession(instructions:)` (or no instructions).
- Call: `respond(to:options:)` with `GenerationOptions(temperature:maximumResponseTokens:)`.
- Text only. No tools are passed to the system model; the agent path uses the
  same JSON tool protocol as GGUF.

### 2.3 Agent loop and tools

`LocalAgentProvider.streamAgentMessageClamped`:

1. Flattens `AgentMessage` history (text, `toolUse`, `toolResult`, images as a
   short notice) into role/content pairs.
2. Appends `LocalPrompt.toolInstructions` (JSON Schema list plus the
   `{"tool_calls":[...]}` envelope rule) to the system prompt.
3. llama.cpp path: renders the model chat template
   (`llama_chat_apply_template`), tokenizes with special tokens, clears the KV
   cache, prefills in 256-token chunks, samples with top-k 40 / top-p 0.95 /
   temperature 0.7 (greedy when temperature ≤ 0.01), and streams token pieces.
   Output that starts with `{` is held back until it is parsed.
4. Apple path: one `respond(to:)` call.
5. `LocalToolCallParser` turns a tool envelope into `toolCallComplete` events
   and `done(stopReason: .toolUse)`; plain text becomes `textDelta` +
   `done(.endTurn)`.

Known limitation (documented for users): 1B to 4B models often fail to format
the envelope, invent tool names, or loop. The agent runtime still guards with
its own tool checks. This is a model-quality issue, not a missing feature.

### 2.4 Memory and lifecycle

- One engine at a time (`LocalEngineCache`). Loading another model frees the
  previous one first.
- One generation at a time per engine; a second request while busy gets a
  plain "still answering" error instead of sharing one KV cache.
- Context is clamped to 8 192 tokens (Apple: 4 096). Output is capped at
  2 048 tokens and at half the context; when a prompt is too long, the oldest
  non-system messages are dropped and the prompt is re-rendered, so the
  system prompt and tool list stay.
- Unload: deleting a model unloads it first; the model list has an Unload
  button for the loaded model; a UIKit memory warning stops any answer and
  frees the loaded model.
- Plain errors for low memory, missing download, busy engine and decode
  failure.
- Cancellation: stream termination calls `LocalEngineCache.cancelCurrent()`
  and cancels the Swift task; the sampling loop checks a lock-guarded flag and
  `Task.isCancelled`.

## 3. UI integration

- **Add Provider**: the "On-device" row creates the instance immediately with
  no key and no credential step (`saveOnDeviceInstance`); the config store
  seeds the 12 local models at once.
- **Provider detail**: for `.onDevice`, the credential, custom base URL,
  network route, quota, thinking rules, cloud model list and Add Custom Model
  sections are hidden. `LocalModelsSection` shows the catalog (sizes, download
  progress, cancel, delete, unload, Apple availability, honest warning about
  small models).
- **Provider row**: shows "On-device" and "On-device · No key needed" with a
  green dot.
- Other provider-type switches (`BackupSecrets`, `QuotaAdapters`,
  `ProviderMigration`, `VoiceProviderFactory`, `DebugRPCProviderChat`,
  `ContextUsage`, `ModelUseOffloadBridge`, `AddProviderView`,
  `ProviderInstanceDetailView`, `ProviderInstancesView`) handle `.onDevice`
  explicitly.

## 4. CI workflow

`.github/workflows/main.yml`:

```
checkout (submodules: recursive)
 -> select newest Xcode, print version/SDKs
 -> brew install ninja llvm libarchive pkg-config go
 -> pip install meson (+ PATH)
 -> xcodebuild -downloadComponent MetalToolchain (non-fatal)
 -> copy ProviderCustomization.xcconfig(.example) + android properties
 -> cache key = runner OS + submodule SHAs + hash(scripts)
 -> actions/cache@v4 of lame/ffmpeg/frameworks/libs/include/resources/cache/ish build/rclone build
 -> build_lame -> build_ffmpeg -> build_ish -> prepare_alpine_rootfs -> build_rclone_ios
 -> xcodebuild -project src/ios/Minis.xcodeproj -scheme Minis -configuration Release
    -destination 'generic/platform=iOS' -derivedDataPath build/DerivedData
    CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY="" build | tee log
 -> cp Minis.app Payload/ ; zip -qry OpenMinisOD-unsigned.ipa Payload
 -> release tag: v0.1-ondevice-$(date -u +%Y%m%d)
 -> actions/upload-artifact@v4 name OpenMinisOD-unsigned-ipa
 -> scripts/validate_unsigned_ipa.py (fails run on any failure)
 -> softprops/action-gh-release@v2 (main or tag only) attaches the IPA + sha256
```

The release step needs `permissions: contents: write` and uses
`secrets.GITHUB_TOKEN`. A manual run on a branch skips it.

### Release and validation pipeline details (G1-G3 pass)

- Runner: GitHub-hosted `macos-15` arm64, pinned `/Applications/Xcode_26.2.app`
  with the iOS 26.2 SDK (fail if missing or wrong SDK).
- App deployment target is iOS 16.4 because LlamaSwift 3.2.0 needs iOS 16.4+.
- Native cache key includes recursive submodule SHAs, Xcode and SDK versions,
  a hash of installed toolchain versions, the dependency scripts, the FFmpeg
  patch and `deps/rclone-mobile`.
- The workflow records `xcodebuild -showBuildSettings` for scheme `Minis`,
  configuration `Release`, generic iOS device, `CODE_SIGNING_ALLOWED=NO`, and
  checks deployment target, arm64, `iphoneos`, SDK root and bundle id.
- After the build, `Payload/Minis.app` is copied whole and zipped into
  `OpenMinisOD-unsigned.ipa`. `scripts/validate_unsigned_ipa.py` checks the zip,
  bundle layout, Info.plists, arm64 device binaries, extensions, expected
  frameworks, dylib dependencies, entitlement inventory and unsigned state.
  Any failed check fails the run.
- Artifacts: `OpenMinisOD-unsigned-ipa` (IPA, `.sha256`, validation report,
  file listing, xcodebuild log, toolchain report, native artifacts, build
  settings) and `build-logs`.

- `timeout-minutes: 350` keeps the job under the 6-hour limit.
- `set -euo pipefail` + `tee` keeps `xcodebuild`'s failure status.
- Cache key uses exact match (no `restore-keys`) so partial/stale native
  artifacts are never mixed with a changed script or submodule pin.

## 5. Security and privacy

- No keychain entries for On-device.
- No cloud calls from local inference or download management beyond the
  explicit Hugging Face HTTPS download.
- No telemetry added.
- Model downloads go to the app sandbox; users can delete files at any time.
