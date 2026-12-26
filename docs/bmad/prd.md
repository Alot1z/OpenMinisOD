# PRD — On-device models + unsigned IPA

## 1. Goals

| # | Goal |
|---|---|
| G1 | Keyless "On-device" provider in the existing provider system |
| G2 | Apple Foundation Models text generation on iOS 26+ |
| G3 | In-app GGUF engine with in-app Hugging Face download manager |
| G4 | Model catalog covering the requested families, with sizes |
| G5 | Chat, tools and the agent loop work through the same interfaces as cloud providers |
| G6 | Unsigned IPA built and uploaded by GitHub Actions |

## 2. Functional requirements

### FR-1 Provider type
- Add `ProviderType.onDevice` ("On-device").
- Adding the provider needs no API key and no sign-in.
- It counts as configured/available with no credential (`hasAnyCredential == true`).
- Its model list is the compiled-in local catalog; no `/models` network call.

### FR-2 Apple Foundation Models
- Uses `SystemLanguageModel.default.availability` before any request.
- `LanguageModelSession` with the system prompt as instructions; `respond(to:options:)`.
- Text generation only. Temperature clamped to 0...1, max response tokens clamped to 1...2048.
- When unavailable, the error names the reason (device not eligible, Apple
  Intelligence off, model not ready, OS too old).
- Behind `@available(iOS 26.0, *)` and `#if canImport(FoundationModels)` so the
  app still builds for older deployment targets and SDKs.

### FR-3 llama.cpp engine and model list
- Engine: llama.cpp through `mattt/llama.swift` 3.2.0 (SwiftPM binary
  XCFramework of llama.cpp b13368, iOS device arm64).
- Expected families and files (all public Hugging Face repos):

| Family | Model id | File | Size |
|---|---|---|---|
| Apple | `apple-foundation-models` | system model | — |
| Gemma | `gemma-3-1b-it-q4_k_m` | `ggml-org/gemma-3-1b-it-GGUF` / `gemma-3-1b-it-Q4_K_M.gguf` | 806 MB |
| Gemma | `gemma-3-4b-it-q4_k_m` | `ggml-org/gemma-3-4b-it-GGUF` / `gemma-3-4b-it-Q4_K_M.gguf` | 2.49 GB |
| Qwen 3 | `qwen3-1.7b-q4_k_m` | `unsloth/Qwen3-1.7B-GGUF` / `Qwen3-1.7B-Q4_K_M.gguf` | 1.11 GB |
| LFM 2.5 | `lfm2.5-1.2b-instruct-q4_k_m` | `LiquidAI/LFM2.5-1.2B-Instruct-GGUF` / `LFM2.5-1.2B-Instruct-Q4_K_M.gguf` | 731 MB |
| LFM 3 | `lfm3-1.7b-q4_k_m` | `LiquidAI/LFM3-1.7B-GGUF` / `LFM3-1.7B-Q4_K_M.gguf` | 1.10 GB |
| MiniCPM | `minicpm5-2b-q4_k_m` | `openbmb/MiniCPM5-2B-GGUF` / `MiniCPM5-2B-Q4_K_M.gguf` | 1.56 GB |
| SmolLM | `smollm3-3b-q4_k_m` | `ggml-org/SmolLM3-3B-GGUF` / `SmolLM3-Q4_K_M.gguf` | 1.92 GB |
| Granite | `granite-4.0-micro-q4_k_m` | `ibm-granite/granite-4.0-micro-GGUF` / `granite-4.0-micro-Q4_K_M.gguf` | 2.10 GB |
| Ministral | `ministral-3-3b-instruct-q4_k_m` | `mistralai/Ministral-3-3B-Instruct-2512-GGUF` / `Ministral-3-3B-Instruct-2512-Q4_K_M.gguf` | 2.15 GB |
| Dolphin Llama | `dolphin3.0-llama3.2-3b-q4_k_m` | `bartowski/Dolphin3.0-Llama3.2-3B-GGUF` / `Dolphin3.0-Llama3.2-3B-Q4_K_M.gguf` | 2.02 GB |
| Ternary Bonsai 2 | `ternary-bonsai-2-2b-q2_0` | `prism-ml/Ternary-Bonsai-2-2B-gguf` / `Ternary-Bonsai-2-2B-Q2_0.gguf` | 547 MB |

- Sizes are the byte counts from the Hugging Face tree API at build time.
- Runtime context is clamped to 8 192 tokens (less for Apple's 4 096) to keep
  KV cache memory reasonable on 8 GB devices.

### FR-4 Download manager
- Downloads the GGUF file from `https://huggingface.co/<repo>/resolve/main/<file>`.
- Shows progress per model, allows cancel, delete, and detects already-installed files.
- Stores files in `Application Support/LocalModels/<model-id>.gguf`.
- HTTP errors are surfaced as errors (not saved as models).

### FR-5 Chat / tools / agent loop
- `LocalProvider: LLMProvider` for titles, quick test, model-use bridge and sub-tasks.
- `LocalAgentProvider: AgentProvider` for the agent loop.
- Tools are described in the system prompt as JSON Schema. The model calls tools
  by replying with `{"tool_calls":[{"name":"...","arguments":{...}}]}`. The
  parser accepts `tool_calls`, `tool_call`, `name` and OpenAI-style
  `function: {name, arguments}` shapes, with arguments as object or JSON string.
- Tool results are flattened back into the transcript as `tool_result` blocks.
- On-device models are text only; images are replaced with a short notice.

### FR-6 Unsigned IPA workflow
- Trigger: `workflow_dispatch` and push to `main`.
- Runner: `macos-15`, `timeout-minutes: 350`.
- Steps and order exactly as listed in the user request.
- Artifact name: `OpenMinisOD-unsigned-ipa`, file `OpenMinisOD-unsigned.ipa`.

## 3. Non-functional requirements

- No new cloud calls for the on-device paths. The only network access is the
  user-initiated model download from Hugging Face.
- No API key is stored or required for the On-device provider.
- Existing providers are unchanged in behavior.
- Project stays GPLv3-compatible: llama.cpp is MIT; LlamaSwift is MIT;
  Llama 3.2 / Gemma / LFM / MiniCPM models keep their own licenses, shown in
  the model list.

## 4. Out of scope

- Vision or audio on-device models (multimodal packs are not downloaded).
- Background downloads / resumable downloads.
- Fine-tuning, LoRA, embeddings.
- Signing the IPA or publishing a release.
- Android changes.
- Any change to the upstream repository.

## 5. Risks

| Risk | Mitigation |
|---|---|
| Swift code not compiled in this workspace (Linux, no Xcode) | Full CI workflow added; compile errors surface on the first run. Documented as unverified. |
| llama.cpp C API drift in the pinned XCFramework | Calls checked against `include/llama.h` at tag b13368 (function names, struct fields, `llama_chat_apply_template` 6-argument form). |
| `LlamaSwift` binary needs network at build time | CI runner has network; `xcodebuild` resolves SwiftPM automatically. |
| Small models weak at agent steps | Stated in UI footer and docs; users can pick larger models or cloud providers. |
| Ternary Bonsai PTQ1_0/PQ2_0 unsupported upstream | Only the Q2_0 pack is offered; documented in the model notes and architecture. |
| 8 GB RAM pressure with 3–4B models | Context clamped to 8 192; user can delete models; one engine is loaded at a time. |
