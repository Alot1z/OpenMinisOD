# Code review — On-device provider + unsigned IPA workflow

Reviewer: self-review pass (no separate reviewer available in this session).
Scope: all changed files in the working branch.

## Summary

The change is additive and keeps cloud providers untouched. All `ProviderType`
switches found in the app target have an `.onDevice` case. The Xcode project
gets one new synchronized group and one SwiftPM dependency. The workflow follows
`BUILDING.md` order and the user's required steps.

## Findings and fixes applied during review

1. **`strdup` optionality in chat template renderer** — changed to
   `guard let` bindings so `UnsafePointer(role)` receives a non-optional pointer.
   If any `strdup` fails, rendering falls back to the plain template.
2. **Unused variable in sampler loop** — removed a leftover buffer length.
3. **Tool output duplication risk** — llama path streams deltas only before a
   `{` is seen; Apple path yields its single answer once. Tool-call envelopes
   are held back and replaced by `toolCallComplete` events.
4. **Stale native cache risk** — cache key includes submodule SHAs and script
   hashes and omits `restore-keys` to avoid mixing old artifacts with changed
   inputs.
5. **Workflow exit status** — build step uses `set -euo pipefail` and keeps
   `tee` status so an `xcodebuild` failure fails the job (earlier draft risk).
6. **HTTP error bodies** — download delegate rejects non-2xx responses before
   moving the file into `LocalModels`.

## Residual risks / gaps (open)

1. **Not compiled.** Highest risk is a Swift compile error in the new files
   (C API import details, Foundation Models initializer labels, SwiftUI view
   builder types). CI on a macOS runner is the first real check.
2. **`LlamaSwift` binary and Xcode version.** The package requires iOS 16.4+;
   the `Minis` target is 26.2, so compatible. The workflow assumes `macos-15`
   has an iOS 26 SDK; the "select newest Xcode" step picks the newest installed
   one. If the runner image lacks Xcode 26, the job fails at `xcodebuild` and
   the runner label should move to a newer image.
3. **`llama_chat_apply_template` behavior.** Template names differ per model;
   fallback is a ChatML-like string. Some models may need a different fallback;
   the template shipped in the GGUF is used first.
4. **Tool-call quality.** Small models may not follow the JSON envelope.
   Documented in UI and PRD. Not a runtime crash risk (parser returns nil and
   text is shown).
5. **Memory.** A 4B model at 8K context on 8 GB RAM may be tight; llama.cpp
   returns a decode error, which is surfaced as a provider error. No automatic
   model eviction under memory pressure yet.
6. **Streaming UX for Apple path.** Apple Foundation Models responds in one
   call (no token streaming) to keep the integration small and compile-safe.
   Users see the answer appear at once.
7. **`ModelUseOffloadBridge` balance-check warning** — the crude static script
   flagged an existing paren mismatch; the change in that file added no
   parentheses. Should be confirmed by the compiler.

## Checks run

- grep for exhaustive `ProviderType` switches and `.onDevice` coverage.
- brace/paren/bracket balance script on changed Swift files.
- Hugging Face API verification of repo/file names and sizes.
- `llama.h` at b13368 signature review.
- Not run: Swift compile, `xcodebuild`, workflow execution, on-device tests.

## Second review pass

Scope: this pass's edits (local engine, manager, provider, model list,
provider detail/list views, config store seed, workflow, docs).

### Fixed
1. **Sampler pointer type** — `UnsafeMutablePointer<llama_sampler>` (was
   `OpaquePointer`); found by type-checking against the real b13368 headers.
2. **`import Combine`** added to `LocalModelManager.swift`.
3. **Text block start** — `contentBlockStart(.text)` now precedes the first
   `textDelta`; without it the agent loop drops streamed text.
4. **Tool vs text decision** — first non-space character decides; `{` output
   is held and parsed strictly (whole trimmed output, optional code fence).
   Prose with braces stays text; held JSON that is not a tool call is shown.
5. **Trim keeps the system prompt** — oldest non-system messages are dropped
   instead of cutting the prompt tail; output capped at 2048 tokens and at
   most half the context.
6. **Busy guard and memory** — one generation at a time per engine; unload
   on delete, unload button, memory-warning unload; plain low-memory errors.
7. **On-device screen** — cloud credential/base URL/route/quota/thinking/model
   sections hidden; row badge says On-device, not API Key.
8. **Immediate model seed** — on-device instance seeds its models at add time.

### Checks run
- Swift 6.0.3 Linux toolchain: type-check of `LocalLLMEngine` against the real
  b13368 headers passed; type-check of the four local files with app-type
  stand-ins passed; `-parse` of all changed files passed.
- 26-check Linux harness against the real provider code with stub llama C
  functions: all passed.
- Read `llama-batch.cpp` and `llama-context.cpp` at b13368 for batch/logits
  behavior and deprecation attributes.
- Read `softprops/action-gh-release@v2` `action.yml`: `token`, `tag_name`,
  `name`, `body`, `files`, `fail_on_unmatched_files` inputs exist.

### Residual risks (open)
1. **Not compiled for iOS.** SwiftUI views (`LocalModelsView`,
   `ProviderInstanceDetailView`, `ProviderInstancesView`, `AddProviderView`)
   were only parsed, not type-checked. Apple Foundation Models API labels
   (`LanguageModelSession(instructions:)`, `respond(to:options:)`,
   `GenerationOptions`, availability cases) are taken from Apple docs and
   were not compiled here.
2. **Deprecated C functions.** `llama_decode` and `llama_batch_get_one` build
   with warnings on b13368. If a future llama.cpp removes them, switch to the
   `llama_process` / `llama_batch_ext_*` API.
3. **Real inference untested.** Speed, memory use and Metal offload on an
   iPhone 15 Pro are unknown until the app runs.
4. **Small models** (1B–4B) may ignore the JSON tool protocol or loop. The
   warning stays in the model list footer and docs.
5. **Apple path** answers in one call (no token streaming) and has no tool
   API; it uses the same JSON text protocol as GGUF.
6. **Model downloads** use a foreground URLSession with no background or
   resume support. Large files need a stable connection.

## Third review pass (G1-G3)

Scope: configuration audit, workflow rewrite, validator script, and the small
Swift fix in `LocalModelsView`.

### Findings and fixes
1. **Blocking app/package mismatch.** The Minis app target was iOS 16.0 while
   LlamaSwift 3.2.0 requires iOS 16.4+ (verified in its `Package.swift`, the
   XCFramework checksum, framework `MinimumOSVersion 16.4` and Mach-O
   `minos 16.4`). Fixed the three Minis app configs to 16.4; no extension or
   project-level value changed.
2. **Tuple key path in SwiftUI.** `LocalModelsView` used
   `ForEach(groupedFamilies, id: \.family)` on a labeled tuple array. Replaced
   with `LocalModelFamilyGroup: Identifiable`.
3. **Workflow hid failures with `|| true`** on Xcode selection and Metal
   Toolchain, and picked the newest Xcode. Now pins `Xcode_26.2.app`, checks
   the iOS 26.2 SDK and fails, and requires the Metal Toolchain and Go 1.25+.
4. **Weak cache key.** Native cache key now covers recursive submodule SHAs,
   Xcode/SDK versions, toolchain versions, dependency scripts, FFmpeg patch
   and rclone-mobile sources.
5. **No structural IPA gate.** Added `scripts/validate_unsigned_ipa.py` and a
   workflow step that runs it and fails the run on any failed check.
6. **Local signature checks against real project types.** The local local files
   were re-read against the real `LLMProvider`, `AgentProvider`, `LLMTypes`,
   `AgentContentPart` (4-value `toolUse`, 9-value `toolResult`), `LLMModel`
   init, `LLMResponse`, `LLMUsage`, `LLMError` and `ModelEntry` signatures.

### Checks run
- OpenStep parser on `project.pbxproj`; config dump before and after the fix.
- Downloaded the pinned llama XCFramework (80,475,881 bytes); SHA-256 matches
  the Package.swift checksum.
- YAML parse of the workflow (19 steps); all `run` blocks pass `bash -n`.
- Validator script: `py_compile` ok; mocked positive IPA 112/112 checks PASS;
  six bad IPAs (bad bundle id, missing extension plist, extra top level,
  missing @rpath binary, _CodeSignature present, wrong extension id) all exit 1.

### Residual risks
1. **No successful iOS compile yet.** Run 51928916235 was cancelled before any
   step (GitHub hosted macOS runner capacity). A later run reached a runner;
   its result decides whether Swift/SwiftUI issues remain.
2. **No `Package.resolved`.** Non-exact SwiftPM packages resolve at build time.
3. **Entitlement files are not embedded** in an unsigned build; the validator
   reports the source entitlement inventory and checks that no signature or
   provisioning profile is present. Capabilities depend on the owner's signing.
4. **Validation is structural**; it does not launch the app or run inference.
5. **Small 1B-4B models** may ignore the tool-call JSON protocol.
