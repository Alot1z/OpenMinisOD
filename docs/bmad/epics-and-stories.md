# Epics and stories

Status key: `[x]` written and committed, `[ ]` open.
"Written" does not mean "compiled" — see `dev-log.md` for verification limits.

## Epic 0 — BMad v7 setup for the whole repo

### Story 0.1 Install BMad Method v7
- [x] Official installer run in the repo: `npx bmad-method@7.3.0 install -d . -m method -t cursor -y --no-telemetry --copy`.
- [x] `.agents/skills/` (25 BMad skills) and `skills-lock.json` present.
- [x] `_bmad/manifest.yaml`, `_bmad/agents.md`, `_bmad/workflows.md` added as the
  project manifest and agent/workflow index (v7 stores skills under `.agents`).
- Acceptance: `_bmad/manifest.yaml` names version 7.3.0, modules, commit and
  every installed skill.

### Story 0.2 Planning docs
- [x] `docs/bmad/product-brief.md`
- [x] `docs/bmad/prd.md`
- [x] `docs/bmad/architecture.md`
- [x] `docs/bmad/epics-and-stories.md`
- [x] `docs/bmad/dev-log.md`
- [x] `docs/bmad/code-review.md`

## Epic 1 — On-device provider

### Story 1.1 Add the On-device provider type
- [x] `ProviderType.onDevice` ("On-device"), text-only default modality,
  built-in model list from the local catalog.
- [x] `"On-device"` capability row in `LLMTypes`.
- [x] `hasAnyCredential` true; no keychain writes; model refresh returns the
  compiled-in list without network.
- Acceptance: instance can exist with no credential and resolves through the
  model group router.

### Story 1.2 Apple Foundation Models
- [x] Availability check and reason text (`AppleFoundationSupport`).
- [x] Text-only `respond(to:options:)` runner behind `@available(iOS 26.0, *)`
  and `#if canImport(FoundationModels)`.
- [x] Errors name the reason when unavailable.
- Acceptance: on an eligible iPhone 15 Pro with Apple Intelligence on, chat
  returns a text answer with no key; on older iOS or ineligible devices a
  clear error appears.

### Story 1.3 In-app GGUF engine
- [x] `LlamaSwift` 3.2.0 SwiftPM package wired into `Minis.xcodeproj`.
- [x] `LlamaEngine`: load, chat template, tokenize, prefill, sample, stream
  pieces, cancel, free.
- [x] `LocalEngineCache` loads one model at a time; one request at a time;
  unload on delete, on demand and on memory warning.
- [x] Plain low-memory and busy messages.
- [x] Trimming drops the oldest non-system messages so the system prompt and
  tool list stay.
- Acceptance: a downloaded GGUF model produces tokens on device.

### Story 1.4 Model catalog and download manager
- [x] Catalog of Apple model + 11 GGUF models covering Gemma, Qwen 3, LFM 2.5,
  LFM 3, MiniCPM, SmolLM, Granite, Ministral, Dolphin Llama, Ternary Bonsai 2,
  with Hugging Face repo, file name, exact size, context, license and notes.
- [x] Download manager with progress, cancel, delete, install detection, error
  reporting, and `Application Support/LocalModels` storage.
- Acceptance: download finishes and the file appears in the manager's installed
  set; delete removes it.

### Story 1.5 Provider + agent integration
- [x] `LocalProvider: LLMProvider` and `LocalAgentProvider: AgentProvider`.
- [x] Factories return them for `.onDevice`.
- [x] JSON tool-call protocol with strict parser; tool results flattened into
  prompts; stream emits `contentBlockStart(.text)` before text.
- [x] Provider UI: instant keyless add, model list section in detail view,
  no credential/custom URL/network route/quota/thinking/model-list sections
  for `.onDevice`, row says "On-device · No key needed".
- [x] Models seeded at add time so the chat picker shows them at once.
- Acceptance: agent loop can run tool calls with a local model and receive tool
  results on the next turn.

## Epic 2 — Unsigned IPA through GitHub Actions

### Story 2.1 Replace the test workflow
- [x] `.github/workflows/main.yml` now builds the unsigned IPA on
  `workflow_dispatch` and push to `main`.
- [x] Runner `macos-15`, `timeout-minutes: 350`.
- [x] Homebrew packages, Meson, Metal Toolchain steps.
- [x] Template copies for iOS xcconfig and Android properties.
- [x] Native deps in the required order.
- [x] `xcodebuild` for `Minis`, generic iOS device, `CODE_SIGNING_ALLOWED=NO`,
  `-derivedDataPath build/DerivedData`.
- [x] `Payload/Minis.app` zipped to `OpenMinisOD-unsigned.ipa` and uploaded as
  `OpenMinisOD-unsigned-ipa`.
- [x] Native outputs cached with a key built from submodule SHAs and script hashes.
- Acceptance: a run on `main` (or manual dispatch) produces the IPA artifact
  in under 6 hours.

### Story 2.3 IPA validation and build diagnostics (G1-G3)
- [x] Minis app deployment target set to iOS 16.4 for LlamaSwift 3.2.0.
- [x] Workflow pins Xcode 26.2, requires iOS 26.2 SDK, prints host/Xcode/SDK/Swift
  and trigger versions, saves `-showBuildSettings`.
- [x] Cache key covers submodules, scripts, patch, sources, toolchain and SDK.
- [x] `scripts/validate_unsigned_ipa.py` validates the IPA and fails the run on
  any failed check; artifacts include IPA, sha256, report, listing, log,
  toolchain report.
- [ ] Real successful cloud build and validated IPA (blocked by GitHub macOS
  runner capacity so far).

### Story 2.2 Publish a GitHub Release with the IPA
- [x] `permissions: contents: write`.
- [x] Release tag and name: `v0.1-ondevice-YYYYMMDD` (UTC).
- [x] `softprops/action-gh-release@v2` with `GITHUB_TOKEN`, attached
  `OpenMinisOD-unsigned.ipa`, runs only on `main` or a tag.
- [x] Artifact upload kept for every run.
- Acceptance: a push to `main` or a tag creates or updates the release with
  the IPA attached; a branch run leaves only the artifact.

## Open items (wait on the repo owner / CI)

- [ ] First CI run on GitHub to get the real compile result and the IPA.
- [ ] On-device test on the iPhone 15 Pro: Apple Foundation Models availability,
  GGUF download, generation speed, tool-call reliability.
- [ ] Sideload the unsigned IPA and check the app launches.
