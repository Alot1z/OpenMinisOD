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
