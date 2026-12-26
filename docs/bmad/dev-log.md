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
