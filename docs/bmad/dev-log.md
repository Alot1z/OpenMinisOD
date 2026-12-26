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
